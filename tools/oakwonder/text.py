"""Ask the Gemini text model for activity content or the listing, using the same Google
account/credentials as image generation. The model id is oak_wonder.text_model in brand.json.

  tools/ow text content  build/<slug>/brief.json  > build/<slug>/content.draft.json
  tools/ow text listing  build/<slug>/brief.json  > build/<slug>/listing.draft.md
  add --dry-run to print the prompt without calling the model.
Always read and fix the output: check every answer by hand.
"""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
from .common import ROOT, brand, ow_cfg

def build_prompt(kind: str, brief: dict) -> str:
    t = (ROOT / "shared/prompts" / ("content_writing.txt" if kind == "content" else "listing_writing.txt")).read_text(encoding="utf-8")
    log = (ROOT / "shared/activity_log.json").read_text(encoding="utf-8")
    return t.replace("{BRIEF}", json.dumps(brief, indent=1, ensure_ascii=False)).replace("{ACTIVITY_LOG}", log)

def ask(prompt: str) -> str:
    from lib.generate import _build_client, resolve_backend
    from lib.config import api_key
    b = brand(); backend = resolve_backend(b)
    key = None
    if backend != "vertex":
        try: key = api_key()
        except Exception: key = None
    client, model_id, _backend = _build_client(b, key, backend)
    r = client.models.generate_content(model=model_id or ow_cfg().get("text_model", "gemini-2.5-flash"), contents=prompt)
    return r.text

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("kind", choices=["content", "listing"]); ap.add_argument("brief"); ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(); p = build_prompt(a.kind, json.loads(Path(a.brief).read_text(encoding="utf-8")))
    print(p if a.dry_run else ask(p))
