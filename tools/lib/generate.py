"""Image generation, with a provenance log and three supported backends.

Backends
--------
xai
    xAI Grok Imagine (`grok-imagine-image-2.0`) via `POST /v1/images/generations`.
    Auth is the Hermes-managed xAI OAuth token in `~/.hermes/auth.json`, refreshed
    here under the same auth lock Hermes uses, so it survives the 6h token expiry.
    Set `image_generation.backend` to "xai". Flat $0.04 per image at any resolution.

gemini_api
    A Gemini API key, sent to generativelanguage.googleapis.com. Keys look like
    `AIza...`. A key that starts with `AQ.` is a Vertex AI Express key and will NOT work
    here; see `tools/README.md` for that failure mode.

vertex
    A Google service account JSON, sent to the Vertex AI endpoint. Leave
    `image_generation.backend` on "auto" and the service account is used whenever one is
    configured. Vertex avoids the per-key API restriction problems that the Gemini API
    keys hit, which is why auto prefers it.

magnific
    Magnific's MCP lane (GPT-2.5 = slug `gpt-2-mini`, variants flare/sunburst). Auth is the
    Hermes-stored Magnific OAuth token (`~/.hermes/mcp-tokens/magnific.json`), refreshed in
    `lib/magnific.py`. Queued creations polled to completion, then the PNG is downloaded.
    `image_generation.magnific` pins variant/quality; resolution follows the caller.

Which backend and model to use is decided in `tools/config/brand.json`, never here.

Cost: Grok Imagine is a flat $0.04 per image; Google's published pricing is about $0.034
per 1K image, $0.050 per 2K, $0.076 per 4K. `GenerationLog.cost_estimate` totals a run.
"""

from __future__ import annotations

import base64
import datetime as _dt
import json
import os
import re
import random
import time
import uuid
from pathlib import Path

DEFAULT_GEMINI_MODEL = "gemini-nano-banana-2.1"
DEFAULT_VERTEX_MODEL = "gemini-3.1-flash-image"
DEFAULT_XAI_MODEL = "grok-imagine-image-2.0"
DEFAULT_KIE_MODEL = "z-image"
DEFAULT_MAGNIFIC_MODEL = "gpt-2-mini"

KIE_BASE = os.environ.get("KIE_BASE_URL", "https://api.kie.ai").rstrip("/")
KIE_POLL_SECONDS = 3.0
KIE_TIMEOUT_SECONDS = float(os.environ.get("KIE_TIMEOUT_SECONDS", "300"))
# z-image only accepts these five ratios.
KIE_RATIOS = ("1:1", "4:3", "3:4", "16:9", "9:16")

VERTEX_SCOPES = ["https://www.googleapis.com/auth/cloud-platform"]

# Generate a whole clipart set and the API will rate limit you. These markers mean the
# request was refused for capacity reasons rather than because it was wrong, so waiting
# and retrying is the right response.
RETRYABLE_MARKERS = (
    "429", "RESOURCE_EXHAUSTED", "quota",
    "503", "UNAVAILABLE", "500", "INTERNAL", "DEADLINE_EXCEEDED",
)

DEFAULT_MAX_RETRIES = 5
RETRY_BASE_SECONDS = 20.0

# Appended to a prompt to get a copier-friendly variant that matches the color version.
LINE_ART_SUFFIX = (
    "black and white line art, clean consistent black outlines only, no fill, "
    "no shading, no gray, plain white background, coloring book style"
)


class GenerationError(RuntimeError):
    """Raised when an image could not be generated or returned nothing usable."""


# ---------------------------------------------------------------------------
# Backend resolution
# ---------------------------------------------------------------------------


def _generation_config(brand: dict) -> dict:
    return brand.get("image_generation", {}) or {}


def _vertex_settings(brand: dict) -> dict:
    """Vertex settings from brand.json, with the credentials path resolved."""
    from .config import WORKSPACE_ROOT

    gen = _generation_config(brand)
    settings = dict(gen.get("vertex", {}) or {})
    settings["model"] = (gen.get("models", {}) or {}).get("vertex") or DEFAULT_VERTEX_MODEL

    path = settings.get("credentials_path") or os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
    if path:
        candidate = Path(path).expanduser()
        if not candidate.is_absolute():
            candidate = WORKSPACE_ROOT / candidate
        settings["credentials_path"] = str(candidate)
    else:
        settings["credentials_path"] = None
    return settings


def _gemini_model(brand: dict) -> str:
    gen = _generation_config(brand)
    return (gen.get("models", {}) or {}).get("gemini_api") or DEFAULT_GEMINI_MODEL


def _vertex_available(settings: dict) -> bool:
    path = settings.get("credentials_path")
    return bool(path and Path(path).is_file())


def resolve_backend(brand: dict, requested: str | None = None) -> str:
    """Return 'kie', 'xai', 'magnific', 'vertex', 'vertex_express', 'flow', or 'gemini_api'."""
    chosen = requested or _generation_config(brand).get("backend") or "auto"
    if chosen in {"kie", "xai", "magnific", "vertex", "vertex_express", "flow", "gemini_api"}:
        return chosen
    if _vertex_available(_vertex_settings(brand)):
        return "vertex"
    return "gemini_api"


def read_service_account(settings: dict) -> tuple[str, str, dict]:
    """Load and validate the service account JSON. Returns (path, project, info)."""
    path = settings.get("credentials_path")
    if not path or not Path(path).is_file():
        raise GenerationError(
            "No service account file found. Either set "
            "image_generation.vertex.credentials_path in tools/config/brand.json, or set "
            "the GOOGLE_APPLICATION_CREDENTIALS environment variable. A service account key "
            "is the JSON file whose \"type\" field is \"service_account\"."
        )

    try:
        info = json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise GenerationError(f"{path} is not valid JSON: {exc}") from exc

    kind = info.get("type")
    if kind != "service_account":
        hint = ""
        if kind == "authorized_user":
            hint = (
                " That file is an OAuth user credential, produced by `gcloud auth "
                "application-default login`. This tool needs a service account key. Create "
                "one in Cloud Console under IAM and Admin, Service Accounts, Keys."
            )
        elif kind:
            hint = f" That file is of type {kind!r}. A service account key is needed."
        raise GenerationError(
            f"{path} is not a service account key, so it cannot be used here.{hint}"
        )

    project = info.get("project_id") or settings.get("project")
    if not project:
        raise GenerationError(
            f"{path} has no project_id, and image_generation.vertex.project is not set. "
            "Set the project explicitly in tools/config/brand.json."
        )
    return path, project, info


def _xai_model(brand: dict) -> str:
    gen = _generation_config(brand)
    return (gen.get("models", {}) or {}).get("xai") or DEFAULT_XAI_MODEL


def _kie_model(brand: dict) -> str:
    gen = _generation_config(brand)
    return (gen.get("models", {}) or {}).get("kie") or DEFAULT_KIE_MODEL


def _magnific_settings(brand: dict) -> dict:
    """Magnific lane settings: model slug, variant, quality, timeout."""
    gen = _generation_config(brand)
    settings = dict(gen.get("magnific", {}) or {})
    settings["model"] = (gen.get("models", {}) or {}).get("magnific") or DEFAULT_MAGNIFIC_MODEL
    settings.setdefault("variant", "flare")
    settings.setdefault("quality", "low")
    return settings


def kie_api_key() -> str:
    """Kie.ai bearer key. Environment first, then the env files builds already read."""
    name = "KIE_API_KEY"
    key = os.environ.get(name, "").strip()
    if key:
        return key
    for path in _CC_ENV_FILES + ("/opt/tpt/TPT/.env",):
        try:
            for line in open(path, encoding="utf-8"):
                if line.startswith(name + "="):
                    value = line.split("=", 1)[1].strip().strip('"').strip("'")
                    if value:
                        return value
        except OSError:
            continue
    raise GenerationError(
        "KIE_API_KEY is not set. Put KIE_API_KEY=<key> in ~/.hermes/.env "
        "(or export it) to use the Kie.ai image backend."
    )


def _kie_ratio(aspect_ratio: str) -> str:
    text = (aspect_ratio or "1:1").strip()
    if text in KIE_RATIOS:
        return text
    w, _, h = text.partition(":")
    try:
        wf, hf = float(w), float(h)
    except ValueError:
        return "1:1"
    if not wf or not hf:
        return "1:1"
    # Nearest supported ratio by log-distance, so 3:2 and 2:3 land on 4:3 and 3:4.
    import math

    target = math.log(wf / hf)
    return min(KIE_RATIOS, key=lambda r: abs(math.log(
        float(r.split(":")[0]) / float(r.split(":")[1])) - target))


def _kie_request(path: str, payload: dict | None = None, timeout: int = 60) -> dict:
    import urllib.error
    import urllib.request

    url = KIE_BASE + path
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        url, data=data,
        headers={"Authorization": "Bearer " + kie_api_key(),
                 "Content-Type": "application/json", "Accept": "application/json"},
        method="POST" if payload is not None else "GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode()[:400]
        raise GenerationError(f"Kie.ai {path} failed: HTTP {exc.code}: {detail}") from exc
    except Exception as exc:  # noqa: BLE001
        raise GenerationError(f"Kie.ai {path} failed: {exc}") from exc

    # Kie returns HTTP 200 with a code field that carries the real status.
    code = body.get("code")
    if code not in (200, "200", None):
        msg = body.get("msg") or "no message"
        raise GenerationError(f"Kie.ai {path} returned code {code}: {msg}")
    return body


def _kie_generate(prompt: str, model: str, aspect_ratio: str, image_size: str) -> bytes:
    """One image from Kie.ai's async jobs API, returned as raw bytes.

    z-image is a queued task: createTask returns a taskId and the result has to be
    polled (or delivered by callback). No callBackUrl is sent, so this process polls
    recordInfo until the task reports success, then downloads the PNG. The model has
    no resolution parameter — output is 1K — so image_size is accepted but unused.
    """
    import urllib.request

    ratio = _kie_ratio(aspect_ratio)
    create = _kie_request("/api/v1/jobs/createTask", {
        "model": model,
        "input": {
            "prompt": prompt[:1000],
            "aspect_ratio": ratio,
            "nsfw_checker": False,
        },
    })
    task_id = ((create.get("data") or {}).get("taskId") or "").strip()
    if not task_id:
        raise GenerationError(f"Kie.ai createTask returned no taskId: {create}")

    deadline = time.time() + KIE_TIMEOUT_SECONDS
    state = ""
    while time.time() < deadline:
        time.sleep(KIE_POLL_SECONDS)
        info = _kie_request(f"/api/v1/jobs/recordInfo?taskId={task_id}")
        data = info.get("data") or {}
        state = str(data.get("state") or "").lower()
        if state == "success":
            raw = data.get("resultJson") or "{}"
            try:
                urls = json.loads(raw).get("resultUrls") or []
            except json.JSONDecodeError:
                urls = []
            if not urls:
                raise GenerationError(f"Kie.ai task {task_id} succeeded with no result URL")
            req = urllib.request.Request(urls[0], headers={"User-Agent": "hermes-agent"})
            try:
                with urllib.request.urlopen(req, timeout=120) as resp:
                    return resp.read()
            except Exception as exc:  # noqa: BLE001
                raise GenerationError(f"Kie.ai result download failed: {exc}") from exc
        if state in ("fail", "failed", "error"):
            raise GenerationError(
                f"Kie.ai task {task_id} failed ({data.get('failCode')}): {data.get('failMsg')}")
    raise GenerationError(
        f"Kie.ai task {task_id} still '{state or 'unknown'}' after "
        f"{KIE_TIMEOUT_SECONDS:.0f}s")



# ---------------------------------------------------------------------------
# xAI OAuth token (shared with Hermes)
# ---------------------------------------------------------------------------

# xAI access tokens last 6h. Refresh this long before expiry so a token that dies
# mid-batch never reaches the API.
_XAI_REFRESH_SKEW_S = 300
_XAI_CLIENT_ID = "b1a00492-073a-47ea-816f-4c329264a828"
_XAI_AUTH_FILE = Path(os.environ.get("HERMES_HOME", str(Path.home() / ".hermes"))) / "auth.json"


def _xai_token_fresh(tokens: dict, now: float) -> bool:
    access = str(tokens.get("access_token") or "")
    if not access:
        return False
    try:
        payload = access.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload))
        return float(claims["exp"]) - _XAI_REFRESH_SKEW_S > now
    except Exception:  # noqa: BLE001 - an unreadable token is simply not fresh
        return False


def _xai_refresh(refresh_token: str, endpoint: str) -> dict:
    import urllib.request
    import urllib.parse

    body = urllib.parse.urlencode({
        "grant_type": "refresh_token",
        "client_id": _XAI_CLIENT_ID,
        "refresh_token": refresh_token,
    }).encode()
    req = urllib.request.Request(
        endpoint, data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.loads(resp.read().decode())
    except Exception as exc:  # noqa: BLE001
        raise GenerationError(
            f"xAI OAuth refresh failed: {exc}. Run `hermes auth add xai-oauth` to log in again."
        ) from exc
    if not payload.get("access_token"):
        raise GenerationError("xAI OAuth refresh returned no access_token.")
    return payload


def _xai_bearer() -> str:
    """A valid xAI access token, refreshed and persisted under Hermes's auth lock.

    The refresh token is single-use, so the read-refresh-write must be atomic against
    Hermes itself refreshing in parallel. `fcntl.flock` on `auth.lock` is exactly the
    lock Hermes takes (`hermes_cli.auth._auth_store_lock`).
    """
    import fcntl

    auth_file = _XAI_AUTH_FILE
    if not auth_file.is_file():
        raise GenerationError(
            f"No Hermes auth store at {auth_file}. Run `hermes auth add xai-oauth` first."
        )
    lock_path = auth_file.with_suffix(".lock")
    with open(lock_path, "a+") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            store = json.loads(auth_file.read_text(encoding="utf-8-sig"))
            state = (store.get("providers") or {}).get("xai-oauth") or {}
            tokens = dict(state.get("tokens") or {})
            if _xai_token_fresh(tokens, time.time()):
                return tokens["access_token"]

            refresh_token = str(tokens.get("refresh_token") or "")
            if not refresh_token:
                raise GenerationError(
                    "xAI OAuth has no refresh token. Run `hermes auth add xai-oauth`."
                )
            endpoint = ((state.get("discovery") or {}).get("token_endpoint")
                        or "https://auth.x.ai/oauth2/token")
            payload = _xai_refresh(refresh_token, endpoint)

            tokens["access_token"] = payload["access_token"]
            tokens["refresh_token"] = str(payload.get("refresh_token") or refresh_token)
            if payload.get("id_token"):
                tokens["id_token"] = payload["id_token"]
            if payload.get("expires_in") is not None:
                tokens["expires_in"] = payload["expires_in"]
            state["tokens"] = tokens
            state["last_refresh"] = _dt.datetime.now(_dt.timezone.utc).isoformat().replace("+00:00", "Z")
            store.setdefault("providers", {})["xai-oauth"] = state
            store["updated_at"] = state["last_refresh"]
            tmp = auth_file.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(store, indent=2), encoding="utf-8")
            os.chmod(tmp, 0o600)
            os.replace(tmp, auth_file)
            return tokens["access_token"]
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def _xai_ask(prompt: str, images: list[tuple[bytes, str]] | None = None, model: str = "grok-4.3") -> str:
    """One text answer from a Grok chat model, optionally with images attached.

    The vision and text calls used to share this token. Vision and QA now go
    through OpenCode Go. This function is only the optional listing/content draft.
    """
    import urllib.error
    import urllib.request

    content: list[dict] = []
    for data, mime in images or []:
        content.append({
            "type": "input_image",
            "image_url": f"data:{mime};base64,{base64.b64encode(data).decode()}",
        })
    content.append({"type": "input_text", "text": prompt})
    body = json.dumps({
        "model": model,
        "input": [{"role": "user", "content": content}],
        "store": False,
    }).encode()
    req = urllib.request.Request(
        "https://api.x.ai/v1/responses", data=body,
        headers={"Authorization": "Bearer " + _xai_bearer(), "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            payload = json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode()[:300]
        raise GenerationError(f"xAI text call failed: HTTP {exc.code}: {detail}") from exc
    except Exception as exc:  # noqa: BLE001
        raise GenerationError(f"xAI text call failed: {exc}") from exc
    return " ".join(
        c.get("text", "") for o in payload.get("output", [])
        for c in o.get("content", []) if c.get("type") == "output_text"
    ).strip()


_CC_URL = os.environ.get("TPT_QA_URL", "").strip() or "https://opencode.ai/zen/go/v1/chat/completions"
_CC_MODEL = "gpt-6.2-sol"
_CC_PROVIDER = "openai-codex"
_CC_REASONING = "low"
_CC_HERMES_BIN = os.environ.get("TPT_HERMES_BIN", "").strip() or "/usr/local/lib/hermes-agent/.hermes/bin/hermes"
_CC_TIMEOUT_S = 240
_CC_ENV_FILES = ("/etc/tpt-cc-opencode.env", os.path.expanduser("~/.hermes/.env"))
# OpenCode Go first (current lane), CommandCode second so an old key still works.
_CC_KEY_NAMES = ("OPENCODE_GO_API_KEY", "COMMANDCODE_API_KEY")


def _normalize_model(model: str) -> str:
    """OpenCode Go names models without the vendor prefix: deepseek-v4.1-flash, not
    deepseek/deepseek-v4.1-flash. Older call sites and brand.json still carry the
    prefixed form, so strip it here instead of chasing every string."""
    name = (model or "").strip()
    if name.lower().startswith("deepseek/"):
        return name.split("/", 1)[1]
    return name


def google_cloud_api_key() -> str:
    """Vertex Express API key (the Studio 'get code' lane). Environment first, then the
    env files the QA key loader already reads, so a build process does not need it exported."""
    env_name = "GOOGLE_CLOUD_API_KEY"
    key = os.environ.get(env_name, "").strip()
    if key:
        return key
    for path in _CC_ENV_FILES + ("/opt/tpt/TPT/.env",):
        try:
            for line in open(path, encoding="utf-8"):
                if line.startswith(env_name + "="):
                    value = line.split("=", 1)[1].strip().strip('"').strip("'")
                    if value:
                        return value
        except OSError:
            continue
    return ""


def _cc_key() -> str:
    """Vision/QA API key. Builds do not inherit the control-center env, so read the env file.

    Names are checked in priority order across ALL files before moving to the next name,
    so an OPENCODE_GO_API_KEY appended at the end of a file still wins over a stale
    COMMANDCODE_API_KEY near the top of it.
    """
    for name in _CC_KEY_NAMES:
        key = os.environ.get(name, "").strip()
        if key:
            return key
        for path in _CC_ENV_FILES:
            try:
                for line in open(path, encoding="utf-8"):
                    if line.startswith(name + "="):
                        key = line.split("=", 1)[1].strip().strip('"').strip("'")
                        if key:
                            return key
            except OSError:
                continue
    raise GenerationError("OPENCODE_GO_API_KEY is not set. Vision and QA cannot run.")


def _cc_suffix(mime: str) -> str:
    m = (mime or "").lower()
    if "jpeg" in m or "jpg" in m:
        return ".jpg"
    if "webp" in m:
        return ".webp"
    if "gif" in m:
        return ".gif"
    return ".png"


def _cc_contact_sheet(paths: list[str], out_path: str) -> str:
    """Hermes attaches only ONE --image per call (a repeated --image keeps the last one),
    so several QA images are tiled into one labelled contact sheet."""
    from PIL import Image, ImageDraw

    tiles = []
    for p in paths:
        im = Image.open(p).convert("RGB")
        im.thumbnail((1000, 1300))
        tiles.append(im)
    cols = 2 if len(tiles) <= 4 else 3
    rows = (len(tiles) + cols - 1) // cols
    label_h = 36
    cw = max(t.width for t in tiles)
    ch = max(t.height for t in tiles) + label_h
    sheet = Image.new("RGB", (cols * cw, rows * ch), (255, 255, 255))
    draw = ImageDraw.Draw(sheet)
    for i, t in enumerate(tiles):
        x = (i % cols) * cw
        y = (i // cols) * ch
        draw.rectangle((x, y, x + cw - 1, y + label_h - 1), fill=(20, 20, 20))
        draw.text((x + 10, y + 10), f"IMAGE {i + 1} of {len(tiles)}", fill=(255, 255, 255))
        sheet.paste(t, (x, y + label_h))
    sheet.save(out_path, "PNG")
    return out_path


def _cc_clean(text: str) -> str:
    t = re.sub(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*(?:\x07|\x1b\\)|\x1b[@-Z\\-_]", "", text or "")
    t = t.replace("\r", "")
    return "\n".join(ln for ln in t.split("\n") if not re.match(r"^\s*session_id:\s*\S+\s*$", ln)).strip()


_CC_REFUSAL_RE = re.compile(
    r"rejected the request|HTTP 4\d\d|HTTP 5\d\d|unauthorized|invalid credential|"
    r"couldn't start the model connection|could not start the model connection|"
    r"not supported when using|refresh token|not logged in|no credentials",
    re.IGNORECASE,
)


def _cc_hermes(prompt: str, image_paths: list[str] | None = None, reasoning: str = _CC_REASONING,
               timeout: int = _CC_TIMEOUT_S) -> str:
    """One Hermes oneshot turn on openai-codex / gpt-6.2-sol. Returns the reply text only."""
    import subprocess
    import tempfile

    fd, qpath = tempfile.mkstemp(prefix="hermes-qa-", suffix=".txt")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(prompt)
        cmd = [_CC_HERMES_BIN, "chat", "-m", _CC_MODEL, "--provider", _CC_PROVIDER,
               "--reasoning", reasoning or _CC_REASONING, "--oneshot", "-Q", "-t", "",
               "--source", "tool"]
        for img in image_paths or []:
            cmd += ["--image", img]
        cmd += ["--query-file", qpath]
        try:
            proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True,
                                  timeout=timeout, cwd=tempfile.gettempdir())
        except subprocess.TimeoutExpired as exc:
            raise GenerationError(f"QA lane timed out after {timeout}s ({_CC_PROVIDER}/{_CC_MODEL})") from exc
        except OSError as exc:
            raise GenerationError(f"QA lane could not start Hermes CLI: {exc}") from exc
        out = _cc_clean(proc.stdout.decode("utf-8", "replace"))
        err = _cc_clean(proc.stderr.decode("utf-8", "replace"))
        if proc.returncode != 0:
            raise GenerationError(f"QA lane Hermes exited {proc.returncode}: {(out or err or 'no output')[:400]}")
        if out and len(out) < 1200 and _CC_REFUSAL_RE.search(out) and not out.lstrip().startswith(("{", "[", "```")):
            raise GenerationError(f"QA lane refused: {out[:400]}")
        return out
    finally:
        try:
            os.unlink(qpath)
        except OSError:
            pass


def _cc_ask(prompt: str, images: list[tuple[bytes, str]] | None = None, model: str = _CC_MODEL,
            fallback_model: str = "grok-4.3") -> str:
    """Vision and QA through the Hermes CLI on the ChatGPT/Codex subscription.

    Since 2026-12-27 this lane is openai-codex / gpt-6.2-sol at low reasoning (the
    OpenCode Go credential is rejected with HTTP 401). The model argument is kept
    for caller compatibility (call sites still pass legacy names such as
    deepseek-v4.1-flash) but the lane is pinned, so it is not forwarded.

    Images arrive as (bytes, mime) and are written to temporary files passed with
    --image; several images become one labelled contact sheet because Hermes keeps
    only the last --image. Temp files are removed in finally. If the Codex lane
    errors or answers empty, the previous second lane (xAI Grok) is tried once.
    """
    import shutil
    import tempfile

    tmpdir = None
    last = ""
    try:
        image_paths: list[str] = []
        if images:
            tmpdir = tempfile.mkdtemp(prefix="hermes-qa-img-")
            for i, (data, mime) in enumerate(images):
                p = os.path.join(tmpdir, f"img{i + 1}{_cc_suffix(mime)}")
                with open(p, "wb") as fh:
                    fh.write(data)
                image_paths.append(p)
            if len(image_paths) > 1:
                sheet = _cc_contact_sheet(image_paths, os.path.join(tmpdir, "contact_sheet.png"))
                image_paths = [sheet]
                prompt = (f"The attached image is a contact sheet of {len(images)} images, labelled "
                          f"IMAGE 1 of {len(images)} ... in order.\n\n" + prompt)
        full_prompt = "Do not use tools. Answer the request directly.\n\n" + prompt
        for attempt in range(2):
            try:
                text = _cc_hermes(full_prompt, image_paths).strip()
                if text:
                    return text
                last = f"QA lane ({_CC_PROVIDER}/{_CC_MODEL}) returned an empty answer"
            except GenerationError as exc:
                last = str(exc)
                break
    finally:
        if tmpdir:
            shutil.rmtree(tmpdir, ignore_errors=True)

    # Second lane: same prompt, the previous xAI fallback.
    try:
        text = _xai_ask(prompt, images, model=fallback_model).strip()
        if text:
            return text
        last += "; fallback %s also returned empty" % fallback_model
    except Exception as exc:  # noqa: BLE001
        last += "; fallback %s failed: %s" % (fallback_model, exc)
    raise GenerationError(last or "QA lane returned an empty answer")


def _xai_generate(prompt: str, model: str, aspect_ratio: str, image_size: str) -> bytes:
    """One image from the xAI Imagine API, returned as raw bytes."""
    import urllib.error
    import urllib.request

    body = json.dumps({
        "model": model,
        "prompt": prompt,
        "n": 1,
        "aspect_ratio": aspect_ratio,
        "resolution": image_size.lower(),
        "response_format": "b64_json",
    }).encode()
    req = urllib.request.Request(
        "https://api.x.ai/v1/images/generations", data=body,
        headers={"Authorization": "Bearer " + _xai_bearer(), "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=240) as resp:
            payload = json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode()[:300]
        raise GenerationError(f"xAI image generation failed: HTTP {exc.code}: {detail}") from exc
    except Exception as exc:  # noqa: BLE001
        raise GenerationError(f"xAI image generation failed: {exc}") from exc

    try:
        encoded = payload["data"][0]["b64_json"]
    except (KeyError, IndexError, TypeError) as exc:
        raise GenerationError("xAI image generation returned no image data.") from exc
    return base64.b64decode(encoded)


def _build_client(brand: dict, api_key_value: str | None, backend: str):
    """Return (client, model_id, backend_used)."""
    try:
        from google import genai
    except ImportError as exc:
        raise GenerationError(
            "The google-genai package is not installed. Run: bash tools/setup.sh"
        ) from exc

    if backend == "vertex_express":
        # Vertex Express Mode: a plain API key, no service account, no project
        # credentials. This is the exact lane Google Cloud Studio's "get code"
        # snippet emits (api_key + the vertex-agent-studio client header), so a key
        # that works in Studio works here. location must be global for nano-banana.
        from google.genai import types as _types
        key = google_cloud_api_key()
        if not key:
            raise GenerationError(
                "GOOGLE_CLOUD_API_KEY is not set. Vertex Express needs an API key from a "
                "project with the Vertex AI API enabled and billing attached; put it in "
                "/root/.hermes/.env as GOOGLE_CLOUD_API_KEY=..."
            )
        settings = _vertex_settings(brand)
        location = os.environ.get("GOOGLE_CLOUD_LOCATION", "global")
        timeout_ms = int(os.environ.get("TPT_IMAGE_TIMEOUT_MS", "120000"))
        kwargs = dict(
            vertexai=True,
            api_key=key,
            location=location,
            http_options=_types.HttpOptions(
                timeout=timeout_ms,
                headers={"x-goog-api-client": "vertex-agent-studio-getcode/1"},
            ),
        )
        project = os.environ.get("GOOGLE_CLOUD_PROJECT", "").strip()
        if project:
            kwargs["project"] = project
        client = genai.Client(**kwargs)
        return client, settings["model"], "vertex_express"

    if backend == "vertex":
        settings = _vertex_settings(brand)
        path, project, _info = read_service_account(settings)
        try:
            from google.oauth2 import service_account
        except ImportError as exc:
            raise GenerationError(
                "google-auth is not installed, so a service account cannot be used. "
                "Run: bash tools/setup.sh"
            ) from exc

        credentials = service_account.Credentials.from_service_account_file(
            path, scopes=VERTEX_SCOPES
        )
        location = settings.get("location") or "global"
        # A vertex call with no deadline can hang for many minutes, and art.py retries
        # each asset: one stuck socket once cost 23 minutes of a single build. Give
        # every request a hard ceiling so a hung call fails fast and retries cheaply.
        from google.genai import types as _types

        timeout_ms = int(os.environ.get("TPT_IMAGE_TIMEOUT_MS", "120000"))
        client = genai.Client(
            vertexai=True,
            credentials=credentials,
            project=project,
            location=location,
            http_options=_types.HttpOptions(timeout=timeout_ms),
        )
        return client, settings["model"], "vertex"

    from .config import api_key as _env_api_key

    key = api_key_value or _env_api_key()
    if not key:
        raise GenerationError(
            "No GEMINI_API_KEY found. Either paste it into the .env file in the workspace "
            "root, or point image_generation at a service account instead. See "
            "tools/README.md section 2."
        )
    return genai.Client(api_key=key), _gemini_model(brand), "gemini_api"


# ---------------------------------------------------------------------------
# Generation
# ---------------------------------------------------------------------------


def _iter_parts(response):
    """Yield response parts across the shapes the SDK can return."""
    for candidate in getattr(response, "candidates", None) or []:
        content = getattr(candidate, "content", None)
        for part in getattr(content, "parts", None) or []:
            yield part


def _decode_inline(part) -> bytes | None:
    inline = getattr(part, "inline_data", None)
    if inline is None:
        return None
    data = getattr(inline, "data", None)
    if not data:
        return None
    return data if isinstance(data, bytes) else base64.b64decode(data)


def _models_config(aspect_ratio: str, image_size: str):
    """Build the generate_content config for image output, if the SDK supports it."""
    from google.genai import types

    kwargs = {"response_modalities": ["IMAGE"]}
    image_config = getattr(types, "ImageConfig", None)
    if image_config is not None:
        kwargs["image_config"] = image_config(aspect_ratio=aspect_ratio, image_size=image_size)
    return types.GenerateContentConfig(**kwargs)


def _try_models_api(client, model, prompt, aspect_ratio, image_size):
    response = client.models.generate_content(
        model=model, contents=prompt, config=_models_config(aspect_ratio, image_size)
    )
    for part in _iter_parts(response):
        data = _decode_inline(part)
        if data:
            return data
    return None


def _try_interactions_api(client, model, prompt, aspect_ratio, image_size):
    interaction = client.interactions.create(
        model=model,
        input=prompt,
        response_format={
            "type": "image",
            "mime_type": "image/png",
            "aspect_ratio": aspect_ratio,
            "image_size": image_size,
        },
    )
    data = getattr(getattr(interaction, "output_image", None), "data", None)
    if not data:
        return None
    return data if isinstance(data, bytes) else base64.b64decode(data)


def is_retryable(exc: Exception | str) -> bool:
    """True when the failure is capacity related and worth retrying.

    Distinguishing this from a real error matters: retrying a bad prompt wastes a minute,
    while refusing to retry a quota error loses half a clipart set.
    """
    text = exc if isinstance(exc, str) else str(exc)
    return any(marker in text for marker in RETRYABLE_MARKERS)


def retry_delay(attempt: int, base: float = RETRY_BASE_SECONDS) -> float:
    """Exponential backoff with jitter, so parallel callers do not sync up."""
    return base * (2 ** attempt) + random.uniform(0, 5)


def _generate_bytes(
    client, model: str, prompt: str, aspect_ratio: str, image_size: str, backend: str = ""
) -> tuple[bytes, str]:
    """Return (image_bytes, api_used).

    xAI is a single REST call. On Vertex, only the models API is attempted: the
    Interactions API rejects these image models outright with "Unsupported model
    interaction", so trying it only adds a misleading second error to every genuine
    failure. On the Gemini API key backend the Interactions API is the documented path,
    so it goes first there.
    """
    if backend == "xai":
        return _xai_generate(prompt, model, aspect_ratio, image_size), "xai.images.generations"
    if backend == "kie":
        return (_kie_generate(prompt, model, aspect_ratio, image_size),
                "kie.jobs.createTask")
    if backend == "magnific":
        from . import magnific

        settings = (client or {}) if isinstance(client, dict) else {}
        return (magnific.generate(
            prompt, model=model, aspect_ratio=aspect_ratio, image_size=image_size,
            quality=str(settings.get("quality", "low")),
            variant=str(settings.get("variant", "flare")),
            timeout=float(settings.get("timeout_seconds") or magnific.DEFAULT_TIMEOUT_S),
        ), "magnific.mcp.images_generate")

    problems: list[str] = []
    order = ("models",) if backend in ("vertex", "vertex_express") else ("interactions", "models")

    for attempt in order:
        try:
            if attempt == "models":
                data = _try_models_api(client, model, prompt, aspect_ratio, image_size)
                if data:
                    return data, "models.generate_content"
                problems.append("models API returned no inline image data")
            else:
                data = _try_interactions_api(client, model, prompt, aspect_ratio, image_size)
                if data:
                    return data, "interactions"
                problems.append("interactions API returned no image data")
        except Exception as exc:  # noqa: BLE001
            label = "models API" if attempt == "models" else "interactions API"
            problems.append(f"{label}: {type(exc).__name__}: {str(exc)[:300]}")

    raise GenerationError(
        f"Could not generate an image with model '{model}' on the {backend} backend.\n"
        + "\n".join(f"  - {problem}" for problem in problems)
        + "\nCheck which models and endpoints this project can reach with:\n"
        "  tools/py tools/scripts/check_api.py"
    )


def generate_image(
    prompt: str,
    out_path: Path | str,
    aspect_ratio: str = "1:1",
    image_size: str = "1K",
    model: str | None = None,
    api_key: str | None = None,
    backend: str | None = None,
    brand: dict | None = None,
    max_retries: int = DEFAULT_MAX_RETRIES,
    quiet: bool = False,
) -> Path:
    """Generate one image and write it to disk.

    image_size must be '1K', '2K', or '4K' with an uppercase K. Lowercase is rejected.
    Note 1K is the house default: 1024 px is ample for a 140-160 px line-art box, and it    
    keeps latency and cost at half of 2K. A 1K image stretched
    across A4 falls below the 300 DPI floor.

    Rate limit responses are retried with exponential backoff. Generating a set of eleven
    assets in a row will hit the quota, and losing half a clipart set to a transient 429 is
    a worse outcome than waiting a minute.
    """
    if image_size not in {"1K", "2K", "4K"}:
        raise GenerationError(f"image_size must be 1K, 2K, or 4K. Got {image_size!r}")

    from .config import load_brand

    brand = brand or load_brand()
    resolved = resolve_backend(brand, backend)
    if resolved == "flow":
        return _flow_generate(prompt, out_path, aspect_ratio, model, quiet)
    if resolved == "xai":
        client, model_id, backend_used = None, _xai_model(brand), "xai"
    elif resolved == "kie":
        client, model_id, backend_used = None, _kie_model(brand), "kie"
    elif resolved == "magnific":
        settings = _magnific_settings(brand)
        client, model_id, backend_used = settings, settings["model"], "magnific"
    else:
        client, model_id, backend_used = _build_client(brand, api_key, resolved)
    model_in_use = model or model_id

    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    last_error: GenerationError | None = None
    for attempt in range(max_retries + 1):
        try:
            data, _api_used = _generate_bytes(
                client, model_in_use, prompt, aspect_ratio, image_size, backend=backend_used
            )
        except GenerationError as exc:
            last_error = exc
            retryable = is_retryable(exc)
        except Exception as exc:  # noqa: BLE001
            last_error = GenerationError(_explain_api_error(exc, backend_used))
            retryable = is_retryable(exc)
        else:
            target.write_bytes(data)
            return target

        if not retryable or attempt >= max_retries:
            # A lane that cannot serve this account at all (billing 403, dead credential)
            # will keep failing identically. If Flow is signed in here, use it instead of
            # failing the build: same model, owner's own Flow entitlement, no Vertex billing.
            if _lane_blocked(last_error) and _flow_fallback_allowed():
                if not quiet:
                    print("vertex lane blocked for this account; falling back to Flow", flush=True)
                try:
                    return _flow_generate(prompt, out_path, aspect_ratio, model, quiet)
                except Exception as flow_exc:  # noqa: BLE001
                    raise GenerationError(
                        f"{last_error}\nFlow fallback also failed: {flow_exc}"
                    ) from flow_exc
            raise last_error

        wait = retry_delay(attempt)
        if not quiet:
            print(
                f"rate limited, waiting {wait:.0f}s "
                f"(retry {attempt + 1} of {max_retries})",
                flush=True,
            )
        time.sleep(wait)

    raise last_error or GenerationError("Generation failed with no recorded reason.")


def _lane_blocked(exc: Exception | None) -> bool:
    """True when retrying the same lane can never succeed for this account."""
    text = str(exc or "")
    markers = ("requires an eligible paid billing account", "PERMISSION_DENIED",
               "has not been used in project", "Out of credits", "payment")
    return any(m.lower() in text.lower() for m in markers)


def _flow_fallback_allowed() -> bool:
    if os.environ.get("ART_FLOW_FALLBACK", "1").strip() in ("0", "false", "no"):
        return False
    try:
        from . import flow_image

        return flow_image.available()
    except Exception:  # noqa: BLE001
        return False


def _flow_generate(prompt: str, out_path: Path | str, aspect_ratio: str = "1:1",
                   model: str | None = None, quiet: bool = False) -> Path:
    from . import flow_image

    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        data = flow_image.generate(prompt, target, aspect_ratio=aspect_ratio, model=model)
    except flow_image.FlowUnavailable as exc:
        raise GenerationError(f"Flow lane unavailable: {exc}") from exc
    except Exception as exc:  # noqa: BLE001
        raise GenerationError(f"Flow lane failed: {exc}") from exc
    target.write_bytes(data)
    if not quiet:
        print(f"flow: wrote {target.name} ({len(data) // 1024} KB)", flush=True)
    return target


def _explain_api_error(exc: Exception, backend: str = "") -> str:
    """Turn a Google API rejection into something actionable.

    The raw errors are genuinely misleading. A Vertex AI Express key produces a bare 403
    that reads like a permissions problem, when the real cause is that the key type is
    simply not valid for this endpoint.
    """
    text = str(exc)
    lines: list[str] = []

    if "AQ." in text or (backend == "gemini_api" and "API_KEY_SERVICE_BLOCKED" in text):
        lines.append(
            "If the key starts with 'AQ.' it is a Vertex AI Express key. Those work only "
            "against the Vertex AI endpoint, not the Gemini API. Either create a Gemini API "
            "key at https://aistudio.google.com/apikey (it starts with 'AIza'), or switch "
            "image_generation.backend to 'vertex' and use a service account."
        )

    if "API_KEY_SERVICE_BLOCKED" in text:
        lines.append(
            "Google reported API_KEY_SERVICE_BLOCKED. The key is recognised but is not "
            "permitted to call the Generative Language API. In Cloud Console, under APIs and "
            "Services, Credentials, either remove the key's API restrictions or add "
            "'Generative Language API'; and under APIs and Services, Library, confirm that "
            "'Generative Language API' is enabled for the project."
        )

    if "API_KEY_INVALID" in text or "API key not valid" in text:
        lines.append("Google rejected the key itself. Check it was copied in full.")

    if "PERMISSION_DENIED" in text and backend == "vertex":
        lines.append(
            "For a service account this usually means missing IAM permission. Grant the "
            "account the 'Vertex AI User' role (roles/aiplatform.user) on the project, and "
            "confirm the Vertex AI API is enabled."
        )

    if "billing" in text.lower():
        lines.append("Billing may not be enabled on the project. This model has no free tier.")

    if not lines:
        lines.append(f"Google returned: {text[:400]}")

    return "\n".join(lines)


class GenerationLog:
    """Append-only record of every generated asset, stored next to the product.

    Stage 06 has to prove where each asset came from. Reconstructing that from memory
    months later does not work, so it is written at generation time, not afterwards.
    """

    def __init__(self, slug: str, root: Path | None = None):
        from .config import product_dir

        base = Path(root) if root else product_dir(slug, create=True)
        self.slug = slug
        self.path = base / "generation-log.jsonl"

    def record(
        self,
        asset: str,
        prompt: str,
        model: str = DEFAULT_GEMINI_MODEL,
        image_size: str = "1K",
        aspect_ratio: str = "1:1",
        extra: dict | None = None,
    ) -> dict:
        entry = {
            "asset": asset,
            "model": model,
            "image_size": image_size,
            "aspect_ratio": aspect_ratio,
            "prompt": prompt,
            "generated_at": _dt.datetime.now().isoformat(timespec="seconds"),
        }
        if extra:
            entry.update(extra)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry

    def entries(self) -> list[dict]:
        if not self.path.is_file():
            return []
        rows = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                rows.append(json.loads(line))
        return rows

    def assets(self) -> set[str]:
        return {entry["asset"] for entry in self.entries()}

    # Magnific bills in credits (GPT Image 2: 33 / 152 / 640 per image at low / medium / high, x1 / x2 / x3
    # at 1K / 2K / 4K - docs.magnific.com) and publishes no per-image dollar price for the models this
    # pipeline uses, so its cost is reported as UNKNOWN rather than invented.
    UNPRICED_MODELS = ("gpt-2-mini",)

    def cost_report(self, prices: dict[str, float] | None = None) -> dict:
        """{'usd': known spend, 'images': n, 'unknown': n images with no published price, 'cached': n}"""
        table = prices or {"1K": 0.0336, "2K": 0.0504, "4K": 0.0756}
        total, unknown, cached = 0.0, 0, 0
        entries = self.entries()
        for entry in entries:
            model = str(entry.get("model", ""))
            if model == "cache" or str(entry.get("source", "")).startswith("cache:"):
                cached += 1                          # a reused picture costs nothing
            elif model.startswith("grok-imagine"):
                total += 0.04
            elif model == "z-image":
                total += 0.004                      # Kie.ai z-image, flat per image
            elif model in self.UNPRICED_MODELS or model.startswith("magnific") or ":gpt-2" in model:
                unknown += 1
            else:
                total += table.get(entry.get("image_size", "1K"), 0.0)
        return {"usd": round(total, 4), "images": len(entries), "unknown": unknown, "cached": cached}

    def cost_estimate(self, prices: dict[str, float] | None = None) -> float:
        """Known spend only (see cost_report for how many images have no published price)."""
        return self.cost_report(prices)["usd"]


def generate_pair(
    subject: str,
    out_dir: Path | str,
    stem: str,
    style_prefix: str = "",
    aspect_ratio: str = "1:1",
    image_size: str = "1K",
    log: GenerationLog | None = None,
    api_key: str | None = None,
    backend: str | None = None,
) -> dict:
    """Generate a color asset and its matching line-art version.

    The visual system requires both for every clipart asset. Generating them from the same
    subject description, with the line-art suffix applied, is what makes them match.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    prefix = f"{style_prefix.strip()} " if style_prefix else ""

    color_prompt = f"{prefix}{subject}".strip()
    line_prompt = f"{prefix}{subject}, {LINE_ART_SUFFIX}".strip()

    color_path = generate_image(
        color_prompt, out_dir / f"{stem}-color.png",
        aspect_ratio=aspect_ratio, image_size=image_size, api_key=api_key, backend=backend,
    )
    bw_path = generate_image(
        line_prompt, out_dir / f"{stem}-bw.png",
        aspect_ratio=aspect_ratio, image_size=image_size, api_key=api_key, backend=backend,
    )

    if log:
        log.record(f"{stem}-color.png", color_prompt, image_size=image_size, aspect_ratio=aspect_ratio)
        log.record(f"{stem}-bw.png", line_prompt, image_size=image_size, aspect_ratio=aspect_ratio)

    return {"color": color_path, "bw": bw_path}
