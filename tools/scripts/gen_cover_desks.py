"""Generate the cover desk-photo library (shared/scenes/cover-desks/).

Top-down flat-lay classroom desk photos for tools/oakwonder/marketing_bold.py: light honey oak, a few
classroom items only along the edges / corners, a bare clear centre where the page is placed.
Uses the repo's own image lane (tools.lib.generate, backend from brand.json). One-off; the outputs are committed.

  tools/py tools/scripts/gen_cover_desks.py            # every missing image
  tools/py tools/scripts/gen_cover_desks.py --only big-03 --force
"""
from __future__ import annotations
import argparse, json, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "shared" / "scenes" / "cover-desks"

BASE = ("Realistic top-down flat-lay photograph, shot straight down from above, of a light honey oak wooden desk "
        "filling the whole frame edge to edge, fine visible oak grain, soft diffused natural window light, calm premium "
        "editorial stock-photo look, true-to-life colours. The CENTER of the frame (the middle 65 percent, both ways) is "
        "completely bare, clean, empty oak wood: nothing lies there and nothing casts a shadow into it. {items} "
        "Every object rests flat on the wood with a soft realistic contact shadow and is partly cropped by the frame edge. "
        "No paper sheets, no notebooks, no text, no logos, no labels, no hands, no people, no scissors, no borders, "
        "no clutter. Minimal, tidy, uncluttered, plenty of empty wood.")

# (items clause) per variant; the big and small sets use different compositions
BIG = [
 "Along the left edge: a few plain unwrapped crayons (blue, green, red) and two sharpened yellow pencils fanned out. In the top-right corner: a small cluster of silver paper clips and a yellow sticky-note pad. In the bottom-right corner: a red apple.",
 "In the top-left corner: three sharpened coloured pencils (red, blue, green) lying side by side along the top edge. Along the right edge: a small white pot with a green succulent plant, only its edge visible. In the bottom-left corner: a pink pencil eraser and two silver paper clips.",
 "Along the bottom edge: a row of five plain unwrapped crayons in rainbow colours lying side by side. In the top-right corner: a pastel yellow sticky-note pad with a pencil on top of it. In the top-left corner: a few silver binder clips.",
 "Along the right edge: two sharpened yellow pencils and a blue pen. In the bottom-left corner: a green apple. In the top-left corner: a small stack of pastel sticky notes (pink, mint, yellow).",
 "In the top-right corner: a small terracotta pot with a green plant leaves spilling in from the corner. Along the left edge: a few crayons (orange, yellow, blue) and a pencil. In the bottom-right corner: a few colourful paper clips.",
 "Along the top edge: a wooden ruler (plain, no numbers needed) only partly visible and two pencils. In the bottom-left corner: a roll of washi tape and a small pencil sharpener. In the bottom-right corner: a red apple.",
 "Along the left edge and the bottom-left corner: a loose scatter of crayons (yellow, red, green, purple) and a pencil. In the top-right corner: a mug of pencils, only its rim visible from above, and a yellow sticky-note pad.",
 "Along the bottom edge: two sharpened pencils, a pink eraser and a few silver paper clips. Along the right edge: a small succulent in a white pot, partly visible. In the top-left corner: a stack of pastel sticky notes.",
]
SMALL = [
 "In the top-left corner: three plain crayons (red, yellow, blue). In the bottom-right corner: a few silver paper clips and a yellow sticky-note pad.",
 "Along the right edge: two sharpened yellow pencils. In the bottom-left corner: a small red apple. ",
 "In the bottom-left corner: a small white pot with a green succulent, only partly visible. In the top-right corner: two silver paper clips.",
 "Along the top edge: a row of four plain crayons in rainbow colours, partly cropped. In the bottom-right corner: a pink eraser.",
 "In the top-right corner: a pastel pink and mint sticky-note stack. In the bottom-left corner: two coloured pencils (green and blue).",
 "Along the left edge: a sharpened yellow pencil and a blue pen. In the bottom-right corner: a roll of washi tape.",
 "In the bottom-right corner: a green apple. In the top-left corner: three colourful paper clips and a crayon.",
 "In the top-left corner: a small terracotta pot with a green plant, partly visible. Along the bottom edge: a yellow pencil and a red crayon.",
]

TAGS = {
 "big-01": ["crayons","pencils","clips","sticky","apple"], "big-02": ["pencils","plant","eraser","clips"],
 "big-03": ["crayons","sticky","pencils","clips"], "big-04": ["pencils","pen","apple","sticky"],
 "big-05": ["plant","crayons","pencils","clips"], "big-06": ["ruler","pencils","tape","sharpener","apple"],
 "big-07": ["crayons","pencils","mug","sticky"], "big-08": ["pencils","eraser","clips","plant","sticky"],
 "small-01": ["crayons","clips","sticky"], "small-02": ["pencils","apple"], "small-03": ["plant","clips"], "small-04": ["crayons","eraser"],
 "small-05": ["sticky","pencils"], "small-06": ["pencils","pen","tape"], "small-07": ["apple","clips","crayons"], "small-08": ["plant","pencils","crayons"],
}

def jobs():
    for kind, items, ar in (("big", BIG, "3:4"), ("small", SMALL, "1:1")):
        for i, it in enumerate(items, 1):
            yield "%s-%02d" % (kind, i), kind, ar, BASE.format(items=it)

def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--only"); ap.add_argument("--force", action="store_true")
    ap.add_argument("--size", default="2K"); ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args(argv)
    from tools.lib.generate import generate_image
    OUT.mkdir(parents=True, exist_ok=True)
    todo = [j for j in jobs() if (not a.only or j[0] in a.only.split(",")) and (a.force or not (OUT / (j[0] + ".jpg")).exists())]
    def one(j):
        name, kind, ar, pr = j
        try:
            from PIL import Image
            tmp = OUT / (name + ".raw.png")
            generate_image(pr, tmp, aspect_ratio=ar, image_size=a.size, quiet=True)
            im = Image.open(tmp).convert("RGB"); im.save(OUT / (name + ".jpg"), quality=92, optimize=True); tmp.unlink()
            return name, "ok %dx%d" % im.size
        except Exception as e:  # noqa: BLE001
            return name, "ERR " + str(e)[:200]
    with ThreadPoolExecutor(a.workers) as ex:
        for name, st in ex.map(one, todo): print(name, st, flush=True)
    (OUT / "prompts.json").write_text(json.dumps({n: p for n, _, _, p in jobs()}, indent=1), encoding="utf-8")
    from PIL import Image
    man = {}
    for n, kind, ar, pr in jobs():
        if (OUT / (n + ".jpg")).exists():
            man[n] = {"kind": kind, "file": n + ".jpg", "size": list(Image.open(OUT / (n + ".jpg")).size), "aspect": ar,
                      "tags": TAGS[n], "source": "generated by tools/scripts/gen_cover_desks.py (brand.json image lane); no stock imagery"}
    (OUT / "manifest.json").write_text(json.dumps(man, indent=1), encoding="utf-8")

if __name__ == "__main__":
    main()
