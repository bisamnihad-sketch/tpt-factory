"""Color-by-number sense check: the key colours must match what the object really looks like.

    check(art_name, code, regions, colored_png=None) -> list[str]   (empty = fine)

Rules per object (matched on words in the art name): the colour families that make up the
object's body ("main"), small parts allowed in other families ("minor", e.g. a pumpkin's green
stem or leaf, each at most `minor_max` of the coloured area) and families that never belong.
With the coloured key image the shares are measured in pixels; without it, by region count.
Also: every region number must be in the code, and every code colour must be used.
"""
from __future__ import annotations

import colorsys
import re

FAMILIES = ("red", "orange", "yellow", "green", "blue", "purple", "pink", "brown", "black", "gray", "white")

# object -> (main families, minor families, minor_max share, never families)
RULES = {
    "pumpkin":   ({"orange"}, {"green", "brown", "yellow"}, 0.15, {"blue", "purple", "pink", "gray"}),
    "carrot":    ({"orange"}, {"green"}, 0.25, {"blue", "purple", "pink"}),
    "orange":    ({"orange"}, {"green", "brown"}, 0.15, {"blue", "purple", "pink"}),
    "apple":     ({"red", "green", "yellow"}, {"brown", "green"}, 0.2, {"blue", "purple", "pink", "orange"}),
    "banana":    ({"yellow"}, {"brown", "green"}, 0.15, {"blue", "purple", "pink", "red"}),
    "sun":       ({"yellow", "orange"}, {"red"}, 0.2, {"blue", "purple", "green", "pink", "brown"}),
    "leaf":      ({"green", "orange", "red", "yellow", "brown"}, set(), 0.0, {"blue", "purple", "pink"}),
    "acorn":     ({"brown"}, {"orange", "yellow", "green"}, 0.35, {"blue", "purple", "pink"}),
    "tree":      ({"green", "brown", "orange", "red", "yellow"}, set(), 0.0, {"blue", "purple", "pink"}),
    "corn":      ({"yellow"}, {"green", "brown", "orange"}, 0.35, {"blue", "purple", "pink"}),
    "turkey":    ({"brown", "orange", "red", "yellow"}, {"black", "white"}, 0.15, {"blue", "purple", "pink", "green"}),
    "snowman":   ({"white", "gray", "blue"}, {"orange", "black", "red", "green", "brown", "purple"}, 0.25, set()),
    "strawberry": ({"red"}, {"green", "yellow"}, 0.25, {"blue", "purple", "orange", "brown"}),
    "watermelon": ({"red", "pink", "green"}, {"black"}, 0.1, {"blue", "purple", "orange"}),
    "frog":      ({"green"}, {"yellow", "pink", "red", "black", "white"}, 0.25, {"blue", "purple", "orange"}),
    "pig":       ({"pink"}, {"black", "white", "red"}, 0.15, {"blue", "green", "orange"}),
    "cloud":     ({"white", "gray", "blue"}, set(), 0.0, {"green", "orange", "red", "brown"}),
    "heart":     ({"red", "pink"}, set(), 0.0, {"green", "brown"}),
}


def family(hx: str) -> str:
    h = hx.lstrip("#"); r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return family_rgb(r, g, b)


def family_rgb(r, g, b) -> str:
    hh, ll, ss = colorsys.rgb_to_hls(r, g, b); deg = hh * 360
    if ll < 0.15: return "black"
    if ll > 0.9: return "white"
    if ss < 0.18: return "gray"
    if (deg < 45 or deg > 330) and ll < 0.4 and ss < 0.75: return "brown"
    if 15 <= deg < 45 and ll < 0.45: return "brown"
    if deg < 15 or deg >= 345: return "pink" if ll > 0.7 else "red"
    if deg < 45: return "orange"
    if deg < 70: return "yellow"
    if deg < 170: return "green"
    if deg < 255: return "blue"
    if deg < 290: return "purple"
    return "pink"


def rule_for(art_name: str):
    words = set(re.split(r"[^a-z]+", (art_name or "").lower()))
    for k, v in RULES.items():
        if k in words or (art_name or "").lower().startswith(k):
            return k, v
    return None, None


def _shares_from_image(path, fams):
    from PIL import Image
    im = Image.open(path).convert("RGB"); im.thumbnail((300, 300))
    cnt = {}
    for r, g, b in (im.get_flattened_data() if hasattr(im, "get_flattened_data") else im.getdata()):
        f = family_rgb(r / 255, g / 255, b / 255)
        if f in ("black", "white") and f not in fams: continue       # outlines + paper
        cnt[f] = cnt.get(f, 0) + 1
    tot = sum(cnt.values()) or 1
    return {k: v / tot for k, v in cnt.items()}


def check(art_name, code, regions, colored_png=None) -> list[str]:
    issues = []
    code = code or {}
    nums = [str(r[2]) for r in regions or []]
    missing = sorted(set(nums) - set(map(str, code)))
    if missing: issues.append("region number(s) %s have no colour in the code" % ", ".join(missing))
    unused = sorted(set(map(str, code)) - set(nums))
    if unused: issues.append("code colour(s) %s are not used by any region" % ", ".join(unused))
    if not regions: issues.append("no numbered regions")
    fam = {str(k): family(v[1]) for k, v in code.items() if isinstance(v, (list, tuple)) and len(v) > 1}
    for k, v in code.items():                      # the word must match the swatch
        if isinstance(v, (list, tuple)) and len(v) > 1:
            word = str(v[0]).lower()
            if word in FAMILIES and word != fam[str(k)] and {word, fam[str(k)]} not in ({"red", "pink"}, {"orange", "brown"}, {"gray", "white"}):
                issues.append("code %s says '%s' but the swatch %s looks %s" % (k, v[0], v[1], fam[str(k)]))
    obj, rule = rule_for(art_name)
    if not rule:
        return issues
    main, minor, minor_max, never = rule
    used = set(fam[n] for n in nums if n in fam)
    bad = sorted(used & never)
    if bad: issues.append("a %s is never %s - pick colours the real object has" % (obj, "/".join(bad)))
    if colored_png:
        try: shares = _shares_from_image(colored_png, used)
        except Exception: shares = None
    else:
        shares = None
    if shares is None:
        c = {}
        for n in nums:
            if n in fam: c[fam[n]] = c.get(fam[n], 0) + 1
        t = sum(c.values()) or 1; shares = {k: v / t for k, v in c.items()}; how = "of the regions"
    else:
        how = "of the coloured area"
    m = sum(v for k, v in shares.items() if k in main)
    if m < 0.5:
        issues.append("a %s should be mostly %s but only %.0f%% %s is" % (obj, "/".join(sorted(main)), m * 100, how))
    for k, v in shares.items():
        if k in main: continue
        if k in minor and v > minor_max + 1e-9 and how != "of the regions":   # area is only known from the image
            issues.append("%s covers %.0f%% %s - on a %s %s is only for small parts (max %.0f%%)" % (k, v * 100, how, obj, k, minor_max * 100))
        elif k not in minor and k not in never and v > 0.05 and k not in ("black", "white"):
            issues.append("%s (%.0f%% %s) is not a colour a %s has" % (k, v * 100, how, obj))
    return issues


if __name__ == "__main__":
    import json, sys
    a = json.loads(sys.argv[1]); print("\n".join(check(a["art"], a["code"], a["regions"], sys.argv[2] if len(sys.argv) > 2 else None)) or "ok")
