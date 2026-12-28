"""Required page-by-page check BEFORE the packet PDF is assembled (stage 05b, never skipped).

`oakwonder.packet.build` renders a DRAFT (qa/draft.pdf), turns every page into qa/pages/p-NN.png
and calls `run()` here. The final <slug>-packet.pdf is written ONLY when every page passes:

  1. automated checks per page: ink outside the 0.25in margin, near-empty page, broken or
     empty embedded images, text boxes colliding, © line + page number present;
     key pages also: the key is a copy of its activity page (every printed mark kept),
     it really has answers, the answers do not hide printed letters/numbers, and a
     coloring key is actually colored (no large uncolored areas inside the picture).
  2. a written vision verdict for EVERY page (Hermes looks at qa/pages/p-NN.png):
       tools/ow pagecheck verdict build/<slug> 7 pass "6 cards, letters readable, no overlap"
       tools/ow pagecheck verdict build/<slug> --file build/<slug>/qa/verdicts.json
     A verdict is tied to the image's SHA-256, so any re-render of a page clears it.

Results: build/<slug>/qa/pages.json  (also copied to products/<slug>/qa/ in step 10).
  tools/ow pagecheck show build/<slug>        # what is still failing or waiting for a verdict
"""
from __future__ import annotations
import argparse, datetime, hashlib, html, json, re, sys
from pathlib import Path
from .common import STUDIO

DPI = 100                    # page renders used for the checks (850 x 1100 px)
SVG2PX = DPI / 96            # SVG user units are CSS px (96/in)
MIN_NOTE = 12                # a verdict note must say what was looked at

def sha(p: Path) -> str: return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def now(): return datetime.datetime.now().astimezone().isoformat(timespec="seconds")
def report_path(build_dir: Path) -> Path: return Path(build_dir) / "qa" / "pages.json"

# ------------------------------------------------------------------ pixel helpers (pure Pillow)
def _L(im): return im.convert("L")
def _count(mask) -> int: return mask.histogram()[255]
def _thr(gray, lo=None, hi=None):
    return gray.point(lambda v: 255 if ((lo is None or v >= lo) and (hi is None or v < hi)) else 0)
def dark_mask(im, t=70): return _thr(_L(im), hi=t)                         # black print (not gray trace text)
def color_mask(im, s=70):
    return im.convert("HSV").getchannel("S").point(lambda v: 255 if v >= s else 0)
def red_mask(im):
    from PIL import ImageChops
    r, g, b = im.convert("RGB").split()
    return ImageChops.multiply(r.point(lambda v: 255 if v > 150 else 0), ImageChops.multiply(g.point(lambda v: 255 if v < 110 else 0), b.point(lambda v: 255 if v < 110 else 0)))

def uncolored_holes(im, box, min_px=1500):   # ~0.15 sq in: a missed part; small white eyes/beaks/uncoded details are fine
    """White areas fully enclosed by outlines inside `box` (a colored picture should have none)."""
    from PIL import Image
    c = im.convert("RGB").crop(box); W, H = c.size; px = c.load()
    white = [[False] * W for _ in range(H)]
    for y in range(H):
        for x in range(W):
            r, g, b = px[x, y]; white[y][x] = r > 235 and g > 235 and b > 235
    seen = [[False] * W for _ in range(H)]; holes = []
    for y in range(H):
        for x in range(W):
            if not white[y][x] or seen[y][x]: continue
            st = [(x, y)]; seen[y][x] = True; n = 0; edge = False
            while st:
                cx, cy = st.pop(); n += 1
                if cx in (0, W - 1) or cy in (0, H - 1): edge = True
                for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                    if 0 <= nx < W and 0 <= ny < H and white[ny][nx] and not seen[ny][nx]: seen[ny][nx] = True; st.append((nx, ny))
            if not edge and n >= min_px: holes.append(n)
    return holes

def _hex6(c: str) -> str:
    c = (c or "#000").strip().lower()
    if re.fullmatch(r"#[0-9a-f]{3}", c):
        c = "#" + "".join(ch * 2 for ch in c[1:])
    return c if re.fullmatch(r"#[0-9a-f]{6}", c) else {"white": "#ffffff", "black": "#000000"}.get(c, "#000000")


def cbc_issues(act: dict, art_dir: Path, svg: str = "", key_im=None, is_key: bool = False) -> list[str]:
    """Objective checks for a colour-by-number page, from the picture and the printed page, not from the
    planner's seeds:
      * every number of the key is printed on the picture, and every numeral sits inside a real region;
      * every region that can hold a numeral has one, and no part of a big winding region (an outer ring
        round wings and feet) is left more than ~1.6 numeral-spacings from a numeral;
      * key page: each region is filled with the colour its numeral names, and each numeral's ink is
        readable on that fill (black-on-black is a fail)."""
    import numpy as np
    from . import packet as PK
    prm = PK.normalise_params((act or {}).get("params") or {})
    try:
        L = PK.cbc_layout(PK.Art(art_dir), prm)
    except Exception as exc:  # noqa: BLE001
        return [f"colour page could not be analysed: {exc}"]
    out: list[str] = []
    ox, oy, dw, dh = L["box"]; iw, ih = L["size"]; lab = L["lab"]; ids = {c["id"] for c in L["comps"]}
    if svg:
        texts = text_boxes(svg)
        legend = {m.group(1) for t in texts for m in [re.match(r"^\((\d+)\) ", t["s"])] if m}
        nums = [t for t in texts if re.fullmatch(r"\d{1,2}", t["s"].strip()) and ox - 4 <= (t["x0"] + t["x1"]) / 2 <= ox + dw + 4
                and oy - 4 <= (t["y0"] + t["y1"]) / 2 <= oy + dh + 4]
        printed = {t["s"].strip() for t in nums}
        miss = sorted(legend - printed)
        if miss:
            out.append(f"key number(s) {', '.join(miss)} never appear on the picture")
        at = []                                                  # (ax, ay, comp_id, text)
        for t in nums:
            ax = int(((t["x0"] + t["x1"]) / 2 - ox) / dw * iw); ay = int(((t["y0"] + t["y1"]) / 2 - oy) / dh * ih)
            cid = int(lab[ay, ax]) if (0 <= ax < iw and 0 <= ay < ih) else 0
            if cid not in ids:
                out.append(f"numeral {t['s'].strip()} is not inside an enclosed region of the picture")
                break
            at.append((ax, ay, cid, t))
        if not out or all("not inside" not in m for m in out):
            have = {}
            for ax, ay, cid, _t in at:
                have.setdefault(cid, []).append((ax, ay))
            rmin = L["rmin"]; dist = L["dist"]
            for cp in L["comps"]:
                if cp["r"] < rmin:
                    continue                                     # too thin for a numeral: reported in the notes, not a fail
                if not have.get(cp["id"]):
                    out.append(f"a region of about {cp['area']} px has no numeral"); break
            if not out:                                          # a distinct part (lobe joined by a neck) with none
                for cid, x, y, r in PK.lineart.parts(lab, L["comps"], dist, rmin):
                    if not any(np.hypot(ax - x, ay - y) <= 0.8 * r + 4 for ax, ay in have.get(cid, [])):
                        out.append("a distinct part of the picture (a wing, foot or similar) has no numeral"); break
        if is_key and not out:
            for ax, ay, cid, t in at:
                lbs = [lb for lb in L["labels"] if lb["id"] == cid]
                if not lbs:
                    continue
                lb = min(lbs, key=lambda q: (q["x"] - (t["x0"] + t["x1"]) / 2) ** 2 + (q["y"] - (t["y0"] + t["y1"]) / 2) ** 2)
                if PK.contrast(_hex6(t.get("fill")), lb["hex"]) < 3.0:
                    out.append(f"numeral {t['s'].strip()} is unreadable: {t.get('fill')} ink on a {lb['hex']} fill"); break
    if key_im is not None and not out:
        from scipy import ndimage
        W, H = key_im.size; px = np.asarray(key_im.convert("RGB")); sc = 100 / 96; s_ = L["scale"]
        for cid in sorted({lb["id"] for lb in L["labels"]}):
            lbs = [lb for lb in L["labels"] if lb["id"] == cid]
            m = ndimage.binary_erosion(lab == cid, iterations=4)
            ys, xs = np.nonzero(m)
            for lb in lbs:                                      # leave out the ground under each numeral
                rad = lb["fs"] * 0.9 / s_
                lx, ly = (lb["x"] - ox) / dw * iw, (lb["y"] - oy) / dh * ih
                k = np.hypot(xs - lx, ys - ly) > rad
                xs, ys = xs[k], ys[k]
            if len(xs) < 20:
                continue
            sel = np.linspace(0, len(xs) - 1, min(500, len(xs))).astype(int)
            gx = ((ox + xs[sel] / iw * dw) * sc).astype(int); gy = ((oy + ys[sel] / ih * dh) * sc).astype(int)
            okp = (gx >= 0) & (gx < W) & (gy >= 0) & (gy < H)
            c = px[gy[okp], gx[okp]]
            if len(c) < 10:
                continue
            lb = lbs[0]
            got = np.median(c, axis=0); want = np.array([int(lb["hex"][i:i + 2], 16) for i in (1, 3, 5)])
            if np.abs(got - want).max() > 45:
                out.append(f"the region marked {lb['code']} is filled rgb{tuple(int(v) for v in got)} on the key, not the key's {lb['hex']}")
                break
    return out


# ------------------------------------------------------------------ SVG-level checks
TEXT_RX = re.compile(r"<text\b([^>]*)>(.*?)</text>", re.S)
ATTR = lambda a, k: (re.search(rf"\b{k}='([^']*)'", a) or re.search(rf'\b{k}="([^"]*)"', a))
def text_boxes(svg: str):
    out = []
    for m in TEXT_RX.finditer(svg):
        a, s = m.group(1), html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()
        if not s: continue
        g = lambda k, d=None: (ATTR(a, k).group(1) if ATTR(a, k) else d)
        try: x, y, size = float(g("x", 0)), float(g("y", 0)), float(g("font-size", 16))
        except ValueError: continue
        fill = (g("fill", "#000") or "#000").lower(); op = float(g("opacity", 1) or 1)
        if op < 0.2 or size < 4: continue                                        # invisible helper text
        bold = "bold" in (g("font-weight", "") or ""); w = float(g("textLength", 0) or 0) or len(s) * size * (0.58 if bold else 0.46)
        anc = g("text-anchor", "start"); x0 = x - (w / 2 if anc == "middle" else w if anc == "end" else 0)
        out.append({"s": s[:40], "x0": x0, "x1": x0 + w, "y0": y - size * 0.72, "y1": y + size * 0.2, "size": size, "fill": fill})
    return out

def text_overflow(svg: str, margin: float = 6.0):
    """Text that starts inside a drawn box but runs past the box edge.

    collisions() only compares text with other text, so a long sentence spilling out of its box
    and onto the next column passed every gate (owner: "ai slop"). Containers are the wide
    rects the page draws for rows/cards; chips, swatches and answer boxes stay below 120px.
    Widths use the same 0.46/0.58 em advance the renderers use, so text packed by fit_size is
    measured as fitting; the printed sheet edges are the "inside margins" check's job.
    """
    rects = []
    for m in re.finditer(r"<rect x='([-\d.]+)' y='([-\d.]+)' width='([\d.]+)' height='([\d.]+)'", svg):
        x, y, w, h = (float(g) for g in m.groups())
        if w >= 120 and h >= 30:
            rects.append((x, y, x + w, y + h))
    bad = []
    for t in text_boxes(svg):
        if t["fill"] in ("#fff", "#ffffff", "white"):
            continue
        cy = (t["y0"] + t["y1"]) / 2
        for x0, y0, x1, y1 in rects:
            if not (y0 - 2 <= cy <= y1 + 2):
                continue
            if x0 - 2 <= t["x0"] <= x1 and t["x1"] > x1 + 4:
                bad.append(f"'{t['s']}' runs {t['x1'] - x1:.0f}px past its box"); break
            # only an actual overhang of a text that lives in this box, never a text in a sibling box
            if t["x1"] > x0 + 6 and t["x0"] < x0 - 4 and t["x1"] <= x1 + 2:
                bad.append(f"'{t['s']}' starts {x0 - t['x0']:.0f}px left of its box"); break
    return bad


def declared_picture_missing(svg: str, act: dict | None) -> str:
    """Advisory only - NOT a build gate. '' when fine, else why a page may be named after a picture
    it does not draw.

    trace_shapes ignored params.art, so "Trace the Boat Shapes" printed four bare shapes and no boat
    (owner, 2026-11-29). But "no <image>" is not proof of a missing picture: dot_to_dot draws its
    picture as numbered dots and keeps params.art only for the key, and a blanket rule flagged 121
    shipped pages. Use this to triage (pagecheck audit), never to block a build.
    """
    prm = (act or {}).get("params") or {}
    if str((act or {}).get("type")) == "dot_to_dot":
        return ""      # art is only the key's "it is a ..." thumbnail; the dots ARE the picture
    decl = [v for k, v in prm.items() if k in ("art", "target") and isinstance(v, str) and v.strip()]
    if decl and "data:image" not in svg:
        return f"declares art '{decl[0]}' but the page shows no picture"
    return ""


def collisions(svg: str, answer="#d62828"):
    T = [t for t in text_boxes(svg) if t["fill"] not in (answer, "#fff", "#ffffff", "white")]   # red answers sit on purpose
    bad = []
    for i in range(len(T)):
        for j in range(i + 1, len(T)):
            a, b = T[i], T[j]
            ix = min(a["x1"], b["x1"]) - max(a["x0"], b["x0"]); iy = min(a["y1"], b["y1"]) - max(a["y0"], b["y0"])
            if ix <= 0 or iy <= 0: continue
            small = min((a["x1"] - a["x0"]) * (a["y1"] - a["y0"]), (b["x1"] - b["x0"]) * (b["y1"] - b["y0"]))
            if ix * iy > 0.25 * small: bad.append(f"'{a['s']}' / '{b['s']}'")
    return bad

def broken_images(svg: str):
    import base64, io
    from PIL import Image
    bad = []
    for i, m in enumerate(re.finditer(r"href='data:image/[a-z]+;base64,([^']*)'", svg)):
        try:
            im = Image.open(io.BytesIO(base64.b64decode(m.group(1)))); im.load()
            if im.width < 8 or im.height < 8: bad.append(f"image {i+1} is {im.size}")
            elif im.mode in ("RGBA", "LA") and im.getchannel("A").getextrema()[1] == 0: bad.append(f"image {i+1} is fully transparent")
            elif im.convert("L").getextrema()[0] > 250 and im.mode not in ("RGBA", "LA"): bad.append(f"image {i+1} is blank white")
        except Exception as e: bad.append(f"image {i+1} does not open ({e.__class__.__name__})")
    for m in re.finditer(r"href='(?!data:)([^']+)'", svg): bad.append(f"external image link {m.group(1)[:60]}")
    return bad

# ------------------------------------------------------------------ the run
def page_kind(n, meta):
    if n == 1: return "cover"
    if n in (2, 3): return "front"
    div = meta.get("DIV")
    if not isinstance(div, int): return "activity"   # no keys: nothing after the activities is a key
    if n == div: return "divider"
    if n > div: return "key"
    return "activity"

ANSWERABLE_CHECK = "every question answerable and keyed"
LABEL_CHECK = "labels and table text complete"
TASK_CHECK = "direction matches the page task"


def layout_text_checks(n, svg, meta, acts_by_page):
    """Deterministic checks on the drawn page: choice questions and complete labels."""
    from . import answerability as ANS
    from . import skill_labels as SL
    kind = page_kind(n, meta)
    out = []
    if not svg:
        return out
    if kind in ("activity", "key"):
        ap = n if kind == "activity" else next((int(p) for p, k in (meta.get("KEYMAP") or {}).items() if int(k) == n), None)
        a = acts_by_page.get(ap) or {}
        if a.get("type") in ANS.CHOICE_TYPES:
            bad = ANS.page_problems(svg, a, kind == "key")
            out.append({"check": ANSWERABLE_CHECK, "ok": not bad, "detail": "; ".join(bad[:4])})
        if meta.get("task_parity") and a:
            from . import task_contract as TC
            if TC.contract(a) is not None:
                bad = TC.page_problems(svg, a)
                out.append({"check": TASK_CHECK, "ok": not bad, "detail": "; ".join(bad[:4])})
        badges = re.findall(r"<g class='skill-badge'>(.*?)</g>", svg, re.S)
        if badges:
            bad = []
            for g in badges:
                label = " ".join(t["s"] for t in ANS.svg_texts(g))
                if not SL.is_complete(label):
                    bad.append(f"skill badge '{label}' is cut off")
            out.append({"check": LABEL_CHECK, "ok": not bad, "detail": "; ".join(bad)})
    if n == 2:
        bad = toc_problems(svg, meta.get("TOC") or [])
        out.append({"check": LABEL_CHECK, "ok": not bad, "detail": "; ".join(bad[:4])})
    return out


def toc_problems(svg, toc):
    from . import answerability as ANS
    texts = [t["s"] for t in ANS.svg_texts(svg)]
    flat = re.sub(r"\s+", "", " ".join(texts))
    bad = []
    for row in toc:
        for cell in list(row[1:3]):
            c = " ".join(str(cell or "").split())
            if c and re.sub(r"\s+", "", c) not in flat:
                bad.append(f"What's Included does not print '{c[:50]}' in full")
    return bad


def auto_checks(n, png: Path, svg: str, text: str, meta, acts_by_page, pages_png):
    from PIL import Image
    im = Image.open(png).convert("RGB"); W, H = im.size; kind = page_kind(n, meta); R = []
    ok = lambda name, c, detail="": R.append({"check": name, "ok": bool(c), "detail": detail})
    flat = text.replace("\n", " ")
    studio = STUDIO
    try:                                    # a seller build carries its own copyright; grade against that
        import json as _json
        _c = _json.loads((Path(png).resolve().parents[2] / "marketing/_coral.json").read_text())
        _b = _c.get("brand") or {}
        studio = (_c.get("copyright") or _b.get("copyright") or _b.get("store") or studio).strip() or studio
    except Exception:
        pass
    ok("© line", studio in flat, "" if studio in flat else f"'© {studio}' not found in the page text")
    ok("page number", re.search(rf"(^|\s){n}(\s|$)", text) is not None, "" if re.search(rf"(^|\s){n}(\s|$)", text) else f"number {n} not found")
    bi = broken_images(svg); ok("images open", not bi, "; ".join(bi[:5]))
    if kind != "cover":
        m = int(0.25 * DPI); band = Image.new("L", (W, H), 255)
        from PIL import ImageDraw; ImageDraw.Draw(band).rectangle((m, m, W - m, H - m), fill=0)
        if kind == "key": ImageDraw.Draw(band).rectangle((int(W * .38), 0, int(W * .62), int(46 / 96 * DPI)), fill=0)   # the ANSWER KEY tag sits on purpose at the top
        from PIL import ImageChops
        ink = _thr(_L(im), hi=200); out = _count(ImageChops.multiply(ink, band))
        ok("inside margins", out < 40, f"{out} px of ink within 0.25in of the edge" if out >= 40 else "")
        frac = _count(ink) / (W * H); ok("not near-empty", frac > 0.012 or kind == "divider" and frac > 0.004, f"ink covers {frac:.1%} of the page")
        col = collisions(svg); ok("no text collisions", not col, "; ".join(col[:4]))
        ovf = text_overflow(svg); ok("text fits its box", not ovf, "; ".join(ovf[:4]))
    if kind == "activity" and (acts_by_page.get(n) or {}).get("type") == "color_by_code":
        from . import colorsense as CS
        prm = (acts_by_page.get(n) or {}).get("params") or {}
        cpng = Path(png).parents[2] / ("_colored_%s.png" % prm.get("art", ""))
        iss = CS.check(prm.get("art", ""), prm.get("code"), prm.get("regions"), cpng if cpng.exists() else None)
        ok("color key matches the real object", not iss, "; ".join(iss))
        ci = cbc_issues(acts_by_page.get(n) or {}, Path(png).parents[2] / "art" / "clean", svg)
        ok("numbers sit in real regions and the key uses every number", not ci, "; ".join(ci[:3]))
    if kind == "key":
        act_p = next((int(p) for p, k in meta["KEYMAP"].items() if int(k) == n), None)
        a = acts_by_page.get(act_p, {}); A = Image.open(pages_png[act_p - 1]).convert("RGB")
        from PIL import ImageChops, ImageDraw
        keep = Image.new("L", (W, H), 255); d = ImageDraw.Draw(keep)
        d.rectangle((0, 0, W, int(50 * SVG2PX)), fill=0); d.rectangle((int(700 * SVG2PX), int(1000 * SVG2PX), W, H), fill=0)   # key tag + page number
        dA = ImageChops.multiply(dark_mask(A), keep).filter(__import__("PIL.ImageFilter", fromlist=["x"]).MinFilter(3))       # solid print only
        covered = ImageChops.lighter(_thr(_L(im), hi=120), color_mask(im, 60)).filter(__import__("PIL.ImageFilter", fromlist=["x"]).MaxFilter(5))
        nA = max(1, _count(dA)); lost = _count(ImageChops.multiply(dA, ImageChops.invert(covered)))
        ok("key is a copy of its activity", lost / nA < 0.03, f"{lost / nA:.1%} of activity p{act_p}'s print is missing on the key")
        redK = _count(red_mask(im)); redA = _count(red_mask(A)); colK = _count(color_mask(im)); colA = _count(color_mask(A))
        is_color = a.get("type") == "color_by_code"
        if is_color:
            # A black-and-white picture coloured by a black/white/orange code adds very few
            # *saturated* pixels, so the old 2%-colored rule failed a correctly coloured key
            # (b266cd89 p29). What matters is that the key differs from the blank activity.
            changed = _count(ImageChops.difference(im, A).convert("L").point(lambda v: 255 if v > 10 else 0))
            ok("key has answers", changed > 0.02 * W * H, f"{changed} px differ from the activity")
        else:
            ok("key has answers", (redK - redA) > 150, f"{redK - redA} new red px")
        hidden = _count(ImageChops.multiply(dark_mask(A, 60).filter(__import__("PIL.ImageFilter", fromlist=["x"]).MinFilter(3)), red_mask(im)))
        ok("answers do not hide printed text", hidden / nA < 0.06, f"{hidden / nA:.1%} of the printed marks are painted over in red" if hidden / nA >= 0.06 else "")
        if is_color:
            box = (int(60 * SVG2PX), int(240 * SVG2PX), int(756 * SVG2PX), int(990 * SVG2PX))
            ci = cbc_issues(a, Path(png).parents[2] / "art" / "clean", svg, im, is_key=True)
            ok("every region is filled with its numeral's key color", not ci, "; ".join(ci[:3]))
            holes = uncolored_holes(im, box); ok("coloring key fully colored", len(holes) == 0, f"{len(holes)} uncolored area(s) inside the picture, largest {max(holes) if holes else 0} px")
    R.extend(layout_text_checks(n, svg, meta, acts_by_page))
    return kind, R

VISION_HINT = {
    "cover": "cover photo: page sits flat on its sheet, title band and strip readable, nothing cropped",
    "front": "text readable, nothing overlapping or cut off, table numbers right",
    "divider": "divider text and pictures centred, nothing cut off",
    "activity": "every picture/number/letter readable, nothing overlaps or runs off, pictures big enough, the task is doable and has one right answer; the work FILLS the page - a page that is mostly blank white below or around the exercises FAILS",
    "key": "the same page as its activity with correct answers in the right places; answers do not hide letters",
}


def vision_hint(kind: str, act: dict | None = None) -> str:
    """The look-for text for one page.

    The generic key hint used to end with "coloring fully colored", so the reviewer failed a
    letter-tracing key (p21) for leaving the pictures black and white - the correct result there.
    Say the colouring requirement only on the page that actually colours.
    """
    if kind == "key" and (act or {}).get("type") == "color_by_code":
        return VISION_HINT["key"] + "; the picture is fully colored in its real colors"
    if kind == "key" and act:
        return (f"the same page as its activity ({act.get('title')}, {act.get('type')}) with correct answers "
                f"in the right places; answers do not hide printed letters or pictures; the pictures stay "
                f"black-and-white line art unless the activity is color_by_code")
    return VISION_HINT[kind]

def run(build_dir: Path, draft_pdf: Path, svgs: list[str], meta: dict, content: dict) -> dict:
    from pypdf import PdfReader
    from .common import pdf_pages_to_png
    b = Path(build_dir); qd = b / "qa"; pdir = qd / "pages"; pdir.mkdir(parents=True, exist_ok=True)
    for old in pdir.glob("p-*.png"): old.unlink()
    pngs = pdf_pages_to_png(draft_pdf, pdir, DPI, "p")
    texts = [p.extract_text() or "" for p in PdfReader(str(draft_pdf)).pages]
    acts_by_page = {p: content["activities"][i] for i, (p, *_) in enumerate(meta["TOC"])}
    prev = {}
    if report_path(b).exists():
        try: prev = {e["n"]: e for e in json.loads(report_path(b).read_text())["pages"]}
        except Exception: prev = {}
    entries = []
    for i, png in enumerate(pngs):
        n = i + 1; kind, R = auto_checks(n, png, svgs[i], texts[i], meta, acts_by_page, pngs); h = sha(png)
        v = (prev.get(n) or {}).get("vision")
        if v and v.get("sha") != h: v = None                                        # page changed: look again
        title = acts_by_page.get(n, {}).get("title") if kind == "activity" else None
        if kind == "key":
            ap = next((int(p) for p, k in meta["KEYMAP"].items() if int(k) == n), None); title = f"key for p{ap} {acts_by_page.get(ap, {}).get('title', '')}"
        e = {"n": n, "kind": kind, "title": title, "png": str(png.relative_to(b)), "sha": h, "auto": R,
             "auto_ok": all(r["ok"] for r in R),
             "look_for": vision_hint(kind, acts_by_page.get(n if kind == "activity" else
                 next((int(p) for p, k in meta["KEYMAP"].items() if int(k) == n), None))),
             "vision": v}
        e["ok"] = e["auto_ok"] and bool(v) and v.get("verdict") == "pass"; entries.append(e)
    rep = {"slug": meta["slug"], "checked_at": now(), "draft_pdf": str(Path(draft_pdf).relative_to(b)), "draft_sha": sha(draft_pdf),
           "pages_total": len(entries), "auto_failed": [e["n"] for e in entries if not e["auto_ok"]],
           "awaiting_vision": [e["n"] for e in entries if not e["vision"]],
           "vision_failed": [e["n"] for e in entries if e["vision"] and e["vision"].get("verdict") != "pass"], "pages": entries}
    rep["status"] = "pass" if all(e["ok"] for e in entries) else ("fail" if rep["auto_failed"] or rep["vision_failed"] else "awaiting_vision")
    _write(b, rep)
    try: rep["sheets"] = [s.name for s in make_sheets(b, meta, pngs)]   # 4 pages per vision call
    except Exception: rep["sheets"] = []
    return rep

def make_sheets(build_dir: Path, meta: dict, pngs: list[Path] | None = None,
                awaiting: list[int] | set[int] | None = None) -> list[Path]:
    """2x2 contact sheets (qa/sheets/) of the pages still awaiting a vision look.

    Each sheet is a 1700x2200 RGB image holding four 850x1100 page renders under a bold label
    banner ("p4 (Activity) — p17 (Key)"), so a vision pass reads 4 pages per call instead of
    opening 28 single pages. qa/sheets/front.png = pages 1, 2, 3 + divider; qa/sheets/pair-NN.png
    = two activity+key pairs each. Single page renders stay in qa/pages/ for zooming in.
    """
    from PIL import Image, ImageDraw, ImageFont
    b = Path(build_dir); sd = b / "qa" / "sheets"; sd.mkdir(parents=True, exist_ok=True)
    for old in sd.glob("*.png"): old.unlink()
    try: rep = json.loads(report_path(b).read_text())
    except Exception: return []
    E = {e["n"]: e for e in rep.get("pages", [])}
    awaiting = set((rep.get("awaiting_vision") or []) if awaiting is None else awaiting)
    if not awaiting: return []
    try: font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 30)
    except Exception: font = ImageFont.load_default()
    def label(e: dict) -> str:
        return f"p{e['n']} ({e['kind']})" + (f" — {t}" if (t := (e.get('title') or '')[:60]) else "")
    def sheet(name: str, ns: list[int]) -> Path:
        im = Image.new("RGB", (1700, 2200), "white"); d = ImageDraw.Draw(im)
        for q, n in enumerate(ns[:4]):
            e = E.get(n) or {}
            px = b / (e.get("png") or "")
            if not px.is_file(): continue
            pg = Image.open(px).convert("RGB")
            if pg.size != (850, 1100): pg = pg.resize((850, 1100))
            x, y = (q % 2) * 850, (q // 2) * 1100
            im.paste(pg, (x, y))
            d.rectangle((x, y, x + 850, y + 44), fill=(17, 17, 17))
            d.text((x + 14, y + 8), label(e), fill="white", font=font)
        out = sd / name; im.save(out); return out
    made = []
    front = [n for n in (1, 2, 3, meta.get("DIV")) if n in awaiting and n in E]
    if front: made.append(sheet("front.png", front))
    pairs: list[int] = []
    km = {int(k): int(v) for k, v in (meta.get("KEYMAP") or {}).items()}
    for p, *_ in meta.get("TOC", []):
        k = km.get(int(p))
        if k is None:
            if int(p) in awaiting: pairs.append(int(p))
            continue
        if p in awaiting or k in awaiting: pairs += [int(p), k]
    for i in range(0, len(pairs), 4): made.append(sheet(f"pair-{i // 4 + 1:02d}.png", pairs[i:i + 4]))
    return made

def _write(b: Path, rep: dict):
    import os, tempfile
    p = report_path(b); p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=p.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f: json.dump(rep, f, indent=1, ensure_ascii=False)
    os.replace(tmp, p)
    oid = rep.get("order_id") or (json.loads((b / "meta.json").read_text()).get("order_id") if (b / "meta.json").exists() else None)
    if oid: sync_progress(oid, rep)

def sync_progress(oid: str, rep: dict):
    """Mirror the page check into orders/<id>.progress.json (ids c1..cN) for the Control Center bar."""
    from . import progress as P
    try: d = P.load(oid)
    except Exception: return
    have = {p["id"]: p for p in d["pages"]}
    for e in rep["pages"]:
        pid = f"c{e['n']}"; st = "done" if e["ok"] else ("pending" if e["auto_ok"] else "check")
        if pid in have: have[pid]["status"] = st
        else: d["pages"].append({"id": pid, "label": f"Check page {e['n']}", "status": st}); have[pid] = d["pages"][-1]
    done = sum(1 for e in rep["pages"] if e["ok"])
    d["current_step"] = "5b Page check"; d["current_item"] = f"page check {done}/{rep['pages_total']} passed" + (f", waiting for a look at {len(rep['awaiting_vision'])}" if rep["awaiting_vision"] else "")
    P.save(oid, d)

def verdict(build_dir: Path, items: list[tuple[int, str, str]], by="hermes"):
    b = Path(build_dir); rep = json.loads(report_path(b).read_text()); E = {e["n"]: e for e in rep["pages"]}
    for n, v, note in items:
        if n not in E: raise SystemExit(f"page {n} is not in the report (1..{len(E)})")
        if v not in ("pass", "fail"): raise SystemExit("verdict must be pass or fail")
        if len((note or "").strip()) < MIN_NOTE: raise SystemExit(f"page {n}: write what you saw (at least {MIN_NOTE} characters)")
        e = E[n]
        if sha(b / e["png"]) != e["sha"]: raise SystemExit(f"page {n}: the image changed since the check; rebuild first")
        e["vision"] = {"verdict": v, "note": note.strip(), "sha": e["sha"], "by": by, "at": now()}
        e["ok"] = e["auto_ok"] and v == "pass"
    rep["awaiting_vision"] = [e["n"] for e in rep["pages"] if not e["vision"]]
    rep["vision_failed"] = [e["n"] for e in rep["pages"] if e["vision"] and e["vision"]["verdict"] != "pass"]
    rep["status"] = "pass" if all(e["ok"] for e in rep["pages"]) else ("fail" if rep["auto_failed"] or rep["vision_failed"] else "awaiting_vision")
    _write(b, rep); return rep

def summary(rep) -> str:
    L = [f"page check: {rep['status'].upper()}  ({sum(e['ok'] for e in rep['pages'])}/{rep['pages_total']} pages passed)"]
    for e in rep["pages"]:
        bad = [f"{r['check']}: {r['detail']}" for r in e["auto"] if not r["ok"]]
        if bad: L.append(f"  p{e['n']} AUTO FAIL  " + " | ".join(bad))
        elif e["vision"] and e["vision"]["verdict"] != "pass": L.append(f"  p{e['n']} VISION FAIL  {e['vision']['note']}")
    if rep["awaiting_vision"]:
        L.append(f"  waiting for a written look (verdict) at pages: {rep['awaiting_vision']}")
        L.append(f"  look at the 2x2 contact sheets in qa/sheets/ ({', '.join(rep.get('sheets') or []) or 'rebuild to make them'})"
                 " — 4 pages per vision call; zoom into qa/pages/p-NN.png only for a questionable page")
    return "\n".join(L)

def main():
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("show"); s.add_argument("build")
    au = sp.add_parser("audit", help="advisory: activities that declare a picture but draw none")
    au.add_argument("build")
    v = sp.add_parser("verdict"); v.add_argument("build"); v.add_argument("page", nargs="?"); v.add_argument("verdict", nargs="?"); v.add_argument("note", nargs="?")
    v.add_argument("--file", help='JSON {"7": ["pass", "note"], ...}'); v.add_argument("--by", default="hermes")
    g = ap.parse_args(); b = Path(g.build)
    if g.cmd == "show": print(summary(json.loads(report_path(b).read_text()))); return
    if g.cmd == "audit":
        from . import packet as PK
        C = json.loads((b / "content.json").read_text(encoding="utf-8"))
        art = PK.Art(b / "art" / "clean")
        out = []
        for i, a in enumerate(C.get("activities") or [], 1):
            try:
                inner = PK.TYPES[a["type"]](art, a.get("params") or {})(False)[0]
            except Exception:
                continue
            msg = declared_picture_missing(inner, a)
            if msg:
                out.append(f"act {i:2} '{a.get('title', '')}' ({a['type']}): {msg}")
        print("\n".join(out) or "every activity that declares a picture draws one")
        return
    items = []
    if g.file:
        for k, (vv, note) in json.loads(Path(g.file).read_text(encoding="utf-8")).items(): items.append((int(k), vv, note))
    else:
        if not (g.page and g.verdict): raise SystemExit("usage: verdict <build> <page> pass|fail \"what you saw\"")
        items.append((int(g.page), g.verdict, g.note or ""))
    rep = verdict(b, items, g.by); print(summary(rep))
    if rep["status"] == "pass": print("all pages passed: run `tools/ow packet ...` again to assemble the final PDF")

if __name__ == "__main__": main()
