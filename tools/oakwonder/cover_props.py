"""Colour the studio's line-art clipart into cover props (stickers for the wood desk).

  tools/ow cover_props                 # rebuild every prop named in tools/config/cover_seasons.json
  tools/ow cover_props --only pumpkin  # one prop

Reads shared/clipart/clean/<name>.png (the studio's own transparent line art), flat-fills its enclosed
regions largest-first with the colours in cover_seasons.json "prop_colors", leaves the small face regions white,
adds a white die-cut border and writes shared/scenes/props/cover/<name>.png (max 560 px). The cover renderer only reads
those finished props, so shared/clipart (git-ignored) is not needed at render time. Needs scipy.
"""
from __future__ import annotations
import argparse, json, os, sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageFilter
from scipy import ndimage as ndi

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("OAK_ROOT") or HERE.parents[1]).resolve()
OUT_DIR = ROOT / "shared" / "scenes" / "props" / "cover"
MAXSIDE = 560

def _hex(h):
    h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))

def config():
    return json.loads((ROOT / "tools" / "config" / "cover_seasons.json").read_text(encoding="utf-8"))

def _src(name):
    for base in (ROOT, Path("/opt/tpt/TPT")):
        p = base / "shared" / "clipart" / "clean" / (name + ".png")
        if p.is_file(): return p
    return None

def colour_prop(src, colours, border=14):
    im = Image.open(src).convert("RGBA")
    im.thumbnail((MAXSIDE - 2 * border, MAXSIDE - 2 * border), Image.LANCZOS)
    a = np.asarray(im).astype(np.float32); alpha = a[..., 3]; lum = a[..., :3].mean(-1)
    white = (alpha > 200) & (lum > 170)
    lab, n = ndi.label(white)
    areas = ndi.sum(white, lab, index=np.arange(1, n + 1))
    solid = float((alpha > 200).sum())
    order = [i + 1 for i in np.argsort(-areas) if areas[i] >= 0.006 * solid]
    out = a.copy()
    for rank, idx in enumerate(order):
        m = lab == idx
        m = ndi.binary_dilation(m, iterations=2) & (lum > 90) & (alpha > 0)    # eat the anti-aliased rim, keep the ink
        col = np.array(_hex(colours[rank % len(colours)]), np.float32)
        k = np.clip(lum[m] / 255.0, 0, 1)[:, None]
        out[m, :3] = col * k
    res = Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGBA")
    # die-cut sticker border
    pad = Image.new("RGBA", (res.width + 2 * border, res.height + 2 * border), (0, 0, 0, 0)); pad.paste(res, (border, border))
    al = pad.getchannel("A").filter(ImageFilter.MaxFilter(3)).point(lambda v: 255 if v > 40 else 0)
    grown = al.filter(ImageFilter.MaxFilter(2 * border // 2 * 2 + 1)).filter(ImageFilter.GaussianBlur(1.2))
    rim = Image.new("RGBA", pad.size, (255, 253, 247, 255)); rim.putalpha(grown)
    rim.alpha_composite(pad)
    return rim

def build(only=None):
    cfg = config(); names = set()
    for s in list(cfg["seasons"].values()) + [cfg["default"]]:
        names.update(s.get("props", [])); names.update(s.get("accents", []))
    OUT_DIR.mkdir(parents=True, exist_ok=True); made = []
    for n in sorted(names):
        if only and n not in only: continue
        src = _src(n)
        if not src: print("skip (no clipart): %s" % n); continue
        cols = cfg["prop_colors"].get(n) or cfg["crayon_colors"]
        colour_prop(src, cols).save(OUT_DIR / (n + ".png"), optimize=True); made.append(n)
    return made

def main(argv=None):
    ap = argparse.ArgumentParser(prog="tools/ow cover_props"); ap.add_argument("--only", nargs="*")
    a = ap.parse_args(argv)
    print("built:", ", ".join(build(a.only)))
    return 0

if __name__ == "__main__":
    sys.exit(main())
