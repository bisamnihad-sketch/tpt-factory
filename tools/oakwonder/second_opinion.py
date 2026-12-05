"""When two reviewers disagree on a page, count three votes instead of trusting the loudest.

The page reviewer (deepseek-v4.1-flash through the gateway) is the strict judge: it catches real
defects but has also failed clean pages, and every false fail costs a rebuild. A cheap second and
third opinion on the page's own image settles the argument: the strict judge's fail stands only if
one of the other two agrees with it. A 1-1-1 split counts as fail, so a lenient model can never wave
a defect through on its own.

Measured on 5 pages with known-correct verdicts: gemini-3.5-flash-lite and gemini-3.1-pro-preview
disagree with each other on exactly the pages where a single judge is unreliable - which is why
they are the two ballots.
"""
from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SA_PATH = os.environ.get("VERTEX_SA", "/root/.hermes/vertex-service-account.json")
PROJECT = os.environ.get("VERTEX_PROJECT", "")
LOCATION = os.environ.get("VERTEX_LOCATION", "global")
# The two arbiters are the LENIENT judges on purpose: the strict pair (deepseek, gemini-3.1-pro)
# false-failed clean pages on the calibration set, so a strict arbiter would just re-vote the fail.
MODELS = (os.environ.get("OAK_ARBITER_A", "gemini-3.5-flash-lite"),
          os.environ.get("OAK_ARBITER_B", "xai:grok-4-fast"))

_PROMPT = (
    "You are the QA reviewer for a printable worksheet packet. Judge ONLY this single page image, "
    "which fills the frame - there are no contact-sheet gutters here. Page: {kind} '{title}'. "
    "What this page must show: {look_for}. "
    "Measure, do not admire: the printable area runs from just under the title to above the footer. "
    "If more than a third of that area is empty paper, fail it (\"blank lower half\"). Also fail on "
    "text outside its box, overlapping text, or a picture the title names that is not drawn. "
    'Answer only with JSON: {{"verdict": "pass"|"fail", "reason": "<one sentence>"}}'
)

_MKT_PROMPT = (
    "You are a QA reviewer for a Teachers Pay Teachers marketing thumbnail ('{asset}').\n"
    "Check: {look_for}.\n"
    "Pass if the header title and subtitle pill are readable and every worksheet page lies flat on the bare desk "
    "with no page sitting on top of another sheet, pad, or notebook and no two pages overlapping.\n"
    "NEVER fail for: soft paper drop shadows under flat sheets, wood/linen/stone desk texture, a thin outer frame, "
    "a missing child's hand, or a child's arm/sleeve running off the photo edge.\n"
    'Answer only with JSON: {{"verdict": "pass"|"fail", "reason": "<one sentence>"}}'
)

_COVER_PROMPT = (
    "You are a print QA reviewer for the FRONT COVER of a classroom printable packet, shown at print size.\n"
    "Fail ONLY for a real print defect: clipped/cropped text running off an edge, doubled/repeated words "
    "(like 'ACTIVITIES ACTIVITIES'), unreadable or overlapping title/subtitle, or missing artwork.\n"
    "Soft paper drop shadows or desk texture are normal and must PASS.\n"
    'Answer only with JSON: {{"verdict": "pass"|"fail", "reason": "<one sentence>"}}'
)

_creds = None


def _tok() -> str | None:
    """An access token for the Vertex project, refreshed when expired."""
    global _creds
    try:
        from google.oauth2 import service_account
        from google.auth.transport.requests import Request
        if _creds is None:
            _creds = service_account.Credentials.from_service_account_file(
                SA_PATH, scopes=["https://www.googleapis.com/auth/cloud-platform"])
        if not _creds.valid or _creds.expired or not _creds.token:
            _creds.refresh(Request())
        return _creds.token
    except Exception:
        return None


def _project() -> str:
    if PROJECT:
        return PROJECT
    try:
        return json.loads(Path(SA_PATH).read_text())["project_id"]
    except Exception:
        return ""


def _xai_token() -> str | None:
    """The xAI OAuth bearer, refreshed by the gateway when its helper is importable."""
    try:
        import sys
        for root in ("/opt/tpt/TPT/tools", "/root/.hermes"):
            if root not in sys.path:
                sys.path.insert(0, root)
        from lib.generate import _xai_bearer          # type: ignore
        return _xai_bearer()
    except Exception:
        pass
    try:
        d = json.loads(Path("/root/.hermes/auth.json").read_text())
        return d["providers"]["xai-oauth"]["tokens"]["access_token"]
    except Exception:
        return None


def _ask_xai(model: str, png: Path, prompt: str, timeout: int = 120) -> str | None:
    tok = _xai_token()
    if not tok:
        return None
    mime = "image/png" if png.suffix.lower() == ".png" else "image/jpeg"
    body = {"model": model, "temperature": 0,
            "messages": [{"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {
                    "url": f"data:{mime};base64,{base64.b64encode(png.read_bytes()).decode()}"}}]}]}
    req = urllib.request.Request("https://api.x.ai/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read())
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError):
        return None
    return (d.get("choices") or [{}])[0].get("message", {}).get("content") or None


def ask(model: str, png: Path, prompt: str, timeout: int = 120) -> str | None:
    """One verdict from one judge, or None when that lane is unavailable."""
    if model.startswith("xai:"):
        return _ask_xai(model.split(":", 1)[1], png, prompt, timeout)
    tok, proj = _tok(), _project()
    if not tok or not proj:
        return None
    url = (f"https://{'' if LOCATION == 'global' else LOCATION + '-'}aiplatform.googleapis.com/v1/projects/"
           f"{proj}/locations/{LOCATION}/publishers/google/models/{model}:generateContent")
    mime = "image/png" if png.suffix.lower() == ".png" else "image/jpeg"
    body = {"contents": [{"role": "user", "parts": [
        {"inline_data": {"mime_type": mime, "data": base64.b64encode(png.read_bytes()).decode()}},
        {"text": prompt}]}],
        "generationConfig": {"temperature": 0, "maxOutputTokens": 900}}
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read())
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError):
        return None
    parts = (d.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
    return "".join(p.get("text", "") for p in parts).strip() or None


def parse(reply: str | None) -> tuple[str, str]:
    """(verdict, reason) from a model reply; anything unreadable counts as an abstention."""
    if not reply:
        return "abstain", ""
    import re
    s, e = reply.find("{"), reply.rfind("}")
    if s >= 0 and e > s:
        try:
            d = json.loads(reply[s:e + 1])
            if isinstance(d, dict):
                raw_v = str(d.get("verdict") or "").strip().lower()
                v = raw_v if raw_v in ("pass", "fail") else "abstain"
                reason = str(d.get("reason") or "").strip()[:160]
                return v, reason or reply[:120].replace("\n", " ")
        except Exception:
            pass
    low = reply.lower()
    m = re.search(r'"verdict"\s*:\s*"(pass|fail)"', low)
    v = m.group(1) if m else "abstain"
    reason = ""
    for key in ('"reason"', "'reason'"):
        if key in low:
            tail = reply[low.index(key) + len(key):]
            reason = tail.strip(' :="\'{}')[:160].split('"')[0].strip()
            break
    return v, reason or reply[:120].replace("\n", " ")


def _run_arbitration(png: Path, prompt: str, strict_reason: str) -> tuple[str, str, list[tuple[str, str, str]]]:
    """Run arbiter models in parallel and apply strict majority-for-pass voting."""
    if os.environ.get("OAK_ARBITRATION", "1") == "0" or not Path(png).is_file():
        return "fail", strict_reason, []
    p = Path(png)

    def _vote(m: str) -> tuple[str, str, str]:
        v, r = parse(ask(m, p, prompt, timeout=60))
        return (m, v, r)

    ballots: list[tuple[str, str, str]] = []
    with ThreadPoolExecutor(max_workers=max(1, len(MODELS))) as ex:
        for m, v, r in ex.map(_vote, MODELS):
            if v != "abstain":
                ballots.append((m, v, r))
    votes = [v for _, v, _ in ballots] + ["fail"]      # the strict reviewer's own vote
    passes = votes.count("pass")
    note = "; ".join(f"{m.split('-')[1] if '-' in m else m}:{v}" for m, v, _ in ballots) or "no arbiter answered"
    if passes >= 2 and passes > len(votes) - passes:
        why = " | ".join(r for _, v, r in ballots if v == "pass")[:200]
        return "pass", f"arbitrated 2/{len(votes)}: {why} ({note})", ballots
    return "fail", f"{strict_reason} (arbitration {note})", ballots


def arbitrate(png: Path, entry: dict, strict_reason: str) -> tuple[str, str, list[tuple[str, str, str]]]:
    """Vote on a page the strict reviewer failed.

    Returns (verdict, note, ballots). `fail` when the arbiters cannot produce a clear majority
    for pass - the strict judge's fail stands unless both arbiters back the page.
    """
    prompt = _PROMPT.format(kind=entry.get("kind") or "page", title=entry.get("title") or "",
                            look_for=entry.get("look_for") or "the worksheet content, fully drawn")
    return _run_arbitration(png, prompt, strict_reason)


def arbitrate_marketing(png: Path, asset_entry: dict, strict_reason: str) -> tuple[str, str, list[tuple[str, str, str]]]:
    """Vote on a marketing thumbnail the strict reviewer failed."""
    prompt = _MKT_PROMPT.format(
        asset=asset_entry.get("asset") or "thumbnail",
        look_for=asset_entry.get("look_for") or "title, subtitle pill, and flat worksheet pages on bare desk",
    )
    return _run_arbitration(png, prompt, strict_reason)


def arbitrate_cover(png: Path, strict_reason: str) -> tuple[str, str, list[tuple[str, str, str]]]:
    """Vote on a spliced front cover the strict reviewer failed."""
    return _run_arbitration(png, _COVER_PROMPT, strict_reason)
