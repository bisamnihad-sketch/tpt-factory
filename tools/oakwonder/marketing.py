"""Cover + 4 thumbnails in the approved Oak & Wonder style (port of mk3.py, sheetcomp.py,
corners.py, newpanels.py, run_thumbs.py, mkcover_new.py).

Method (never fake the product): the image model makes desk scenes with BLANK paper; this
module finds the sheet corners, perspective-warps the REAL rendered page onto the sheet,
multiply-blends it with the photo's lighting, keeps props that sit on the paper on top, crops
the panel, and sets all text in code with Anton. Pure Pillow + Playwright.

Usage: tools/ow marketing build/<slug>/marketing.json
"""
from __future__ import annotations
import argparse, json
from pathlib import Path
from PIL import Image, ImageChops, ImageDraw, ImageFilter
from .common import TEAL, YELLOW, INK, STRIP_TEXT, STUDIO, esc, data_uri, html_to_png

# ------------------------------------------------------------- geometry
def _solve(A, b):
    n = len(b); M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c])); M[c], M[p] = M[p], M[c]
        for r in range(n):
            if r != c:
                f = M[r][c] / M[c][c]; M[r] = [x - f * y for x, y in zip(M[r], M[c])]
    return [M[i][n] / M[i][i] for i in range(n)]

def persp_coeffs(dst_quad, src_quad):
    """PIL PERSPECTIVE coefficients mapping output (scene) points to input (page) points."""
    A, b = [], []
    for (x, y), (u, v) in zip(dst_quad, src_quad):
        A.append([x, y, 1, 0, 0, 0, -u * x, -u * y]); b.append(u)
        A.append([0, 0, 0, x, y, 1, -v * x, -v * y]); b.append(v)
    return _solve(A, b)

def detect_corners(scene: Image.Image, lum=195, sat=30):
    """Largest bright, unsaturated blob = the blank sheet. Returns [TL, TR, BR, BL] in scene px."""
    sm = scene.convert("RGB").copy(); sm.thumbnail((420, 420)); W, H = sm.size; px = sm.load(); k = scene.width / W
    ok = [[False] * W for _ in range(H)]
    for y in range(H):
        for x in range(W):
            r, g, b_ = px[x, y]
            ok[y][x] = (0.299 * r + 0.587 * g + 0.114 * b_) > lum and (max(r, g, b_) - min(r, g, b_)) < sat
    seen = [[False] * W for _ in range(H)]; best = []
    for y in range(H):
        for x in range(W):
            if ok[y][x] and not seen[y][x]:
                comp = []; st = [(x, y)]; seen[y][x] = True
                while st:
                    cx, cy = st.pop(); comp.append((cx, cy))
                    for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                        if 0 <= nx < W and 0 <= ny < H and ok[ny][nx] and not seen[ny][nx]: seen[ny][nx] = True; st.append((nx, ny))
                if len(comp) > len(best): best = comp
    if len(best) < W * H * 0.05: raise ValueError("no blank sheet found - regenerate the scene or pass corners by hand")
    tl = min(best, key=lambda p: p[0] + p[1]); br = max(best, key=lambda p: p[0] + p[1])
    tr = max(best, key=lambda p: p[0] - p[1]); bl = min(best, key=lambda p: p[0] - p[1])
    return [(p[0] * k, p[1] * k) for p in (tl, tr, br, bl)]

def comp(scene: Image.Image, sheets, S=2) -> Image.Image:
    """sheets: [(page_image, [TL,TR,BR,BL])], drawn in order (last on top)."""
    scene = scene.convert("RGB"); W, H = scene.size; out = scene.copy()
    hist = scene.convert("L").histogram(); tot = sum(hist); acc = 0; white = 250
    for v in range(256):
        acc += hist[v]
        if acc >= tot * 0.97: white = max(v, 200); break
    shade = scene.point(lambda v: min(255, int(v * 255 / white)))
    hsv = scene.convert("HSV"); paper = ImageChops.multiply(hsv.getchannel("S").point(lambda v: 255 if v < 60 else 0),
                                                           scene.convert("L").point(lambda v: 255 if v > white * 0.55 else 0)).filter(ImageFilter.GaussianBlur(1.2))
    for page, quad in sheets:
        page = page.convert("RGB"); pw, ph = page.size
        big = page.transform((W * S, H * S), Image.Transform.PERSPECTIVE,
                             persp_coeffs([(x * S, y * S) for x, y in quad], [(0, 0), (pw, 0), (pw, ph), (0, ph)]),
                             Image.Resampling.BICUBIC, fillcolor=(255, 255, 255)).resize((W, H), Image.Resampling.LANCZOS)
        poly = Image.new("L", (W, H), 0); ImageDraw.Draw(poly).polygon([tuple(p) for p in quad], fill=255)
        mask = ImageChops.multiply(poly.filter(ImageFilter.GaussianBlur(0.8)), paper)   # props on the paper stay on top
        out = Image.composite(ImageChops.multiply(big, shade), out, mask)
    return out

PANEL_QA: list[dict] = []          # filled by panel(); written to marketing/_qa.json by build()
def ghost_ratio(scene: Image.Image, quad, lum=195, sat=30) -> float:
    """Blank-paper pixels left visible just OUTSIDE the warped page (a 'second sheet' edge), as a
    share of the page area. 0 = the page covers its sheet exactly."""
    sm = scene.convert("RGB").copy(); k = 512 / max(sm.size); sm = sm.resize((max(1, int(sm.width * k)), max(1, int(sm.height * k))))
    L = sm.convert("L").point(lambda v: 255 if v > lum else 0); S = sm.convert("HSV").getchannel("S").point(lambda v: 255 if v < 40 else 0)
    blank = ImageChops.multiply(L, S)
    poly = Image.new("L", sm.size, 0); ImageDraw.Draw(poly).polygon([(x * k, y * k) for x, y in quad], fill=255)
    area = max(1, poly.histogram()[255]); ring = ImageChops.subtract(poly.filter(ImageFilter.MaxFilter(15)), poly.filter(ImageFilter.MaxFilter(3)))
    return ImageChops.multiply(blank, ring).histogram()[255] / area

def crop_panel(img: Image.Image, quads, w, h, zoom=1.0) -> Image.Image:
    xs = [p[0] for q in quads for p in q]; ys = [p[1] for q in quads for p in q]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    bw, bh = (max(xs) - min(xs)) * 1.08 / zoom, (max(ys) - min(ys)) * 1.08 / zoom
    if bw / bh < w / h: bw = bh * w / h
    else: bh = bw * h / w
    s = min(1.0, img.width / bw, img.height / bh); bw, bh = bw * s, bh * s
    x0 = min(max(0, cx - bw / 2), img.width - bw); y0 = min(max(0, cy - bh / 2), img.height - bh)
    return img.crop((int(x0), int(y0), int(x0 + bw), int(y0 + bh))).resize((w, h), Image.Resampling.LANCZOS)

def panel(spec: dict, base: Path, w: int, h: int) -> Image.Image:
    """spec: {scene, pages:[png,...], corners?: [[TL,TR,BR,BL],...], zoom}"""
    scene = Image.open(base / spec["scene"]).convert("RGB")
    quads = spec.get("corners") or [detect_corners(scene)]
    pages = [Image.open(base / p) for p in spec["pages"]]
    if len(quads) < len(pages): raise ValueError(f"{spec['scene']}: {len(pages)} pages but {len(quads)} sheet(s) - pass corners for each sheet")
    PANEL_QA.append({"scene": spec["scene"], "pages": spec["pages"], "ghost": [round(ghost_ratio(scene, q), 4) for q in quads[:len(pages)]]})
    return crop_panel(comp(scene, list(zip(pages, quads))), quads, w, h, spec.get("zoom", 1.0))

# ------------------------------------------------------------- layouts (SVG -> PNG via Chromium)
def _txt(x, y, s, size, fill, spacing=0, length=None, anchor="middle"):
    L = f" textLength='{length:.0f}' lengthAdjust='spacingAndGlyphs'" if length else ""
    return f"<text x='{x:.1f}' y='{y:.1f}' font-family='Anton' font-size='{size:.1f}' fill='{fill}' letter-spacing='{spacing:.2f}' text-anchor='{anchor}'{L}>{esc(s.upper())}</text>"

def _doc(W, H, body):
    from .common import font_css
    return (f"<html><head><meta charset='utf-8'><style>{font_css()}body{{margin:0}}</style></head><body>"
            f"<svg xmlns='http://www.w3.org/2000/svg' width='{W}' height='{H}'>{body}</svg></body></html>")

def thumbnail(title, strip, panels, pages_n, grade, out: Path, big_left=True, W=1200, H=1200):
    band, st, bar = H * .153, H * .077, H * .133; m, g = W * .012, W * .009; dv = W * .004
    b = f"<rect width='{W}' height='{H}' fill='#fff'/><rect width='{W}' height='{band}' fill='{TEAL}'/>"
    fs = min(band * .86, .94 * W / (max(1, len(title)) * .47)); b += _txt(W / 2, band / 2 + fs * .36, title, fs, "#fff", W * .002)
    b += f"<rect y='{band}' width='{W}' height='{st}' fill='{YELLOW}'/>"
    fs2 = min(st * .74, .92 * W / (max(1, len(strip)) * .47)); b += _txt(W / 2, band + st / 2 + fs2 * .36, strip, fs2, STRIP_TEXT, W * .0015)
    top = band + st; bot = H - bar; ih = bot - top - 2 * m; iw = W - 2 * m
    bw = iw * .645; sw = iw - bw - g; sh = (ih - g) / 2
    bx = m if big_left else m + sw + g; sx = m + bw + g if big_left else m
    tmp = out.parent / f"_{out.stem}"; tmp.mkdir(parents=True, exist_ok=True)
    for i, (px, py, pw, ph) in enumerate([(bx, top + m, bw, ih), (sx, top + m, sw, sh), (sx, top + m + sh + g, sw, sh)]):
        if i < len(panels):
            im = panels[i].resize((int(pw), int(ph))); b += f"<image x='{px:.1f}' y='{py:.1f}' width='{pw:.1f}' height='{ph:.1f}' href='{data_uri(im, 'JPEG', 92)}'/>"
    for y in (band, top, bot): b += f"<rect y='{y - dv/2:.1f}' width='{W}' height='{dv:.1f}' fill='{INK}'/>"
    b += f"<rect y='{bot}' width='{W*.52}' height='{bar}' fill='#fff'/><rect x='{W*.52}' y='{bot}' width='{W*.48}' height='{bar}' fill='{INK}'/>"
    fb = bar * .46; right = f"{pages_n} PAGES • {grade}"
    b += _txt(W * .26, bot + bar / 2 + fb * .36, STUDIO, fb, INK, length=W * .46 if len(STUDIO) > 14 else None)
    b += _txt(W * .76, bot + bar / 2 + fb * .36, right, fb, "#fff", length=W * .42 if len(right) > 14 else None)
    b += f"<rect x='{W*.52 - dv/2:.1f}' y='{bot}' width='{dv:.1f}' height='{bar}' fill='{INK}'/>"
    return html_to_png(_doc(W, H, b), out, W, H)

def cover(title, strip, panel_img, pages_n, out: Path, W=1632, H=2112):
    band, st, bar, m = H * .13, H * .065, H * .095, 20; dv = W * .004
    b = f"<rect width='{W}' height='{H}' fill='#fff'/><rect width='{W}' height='{band}' fill='{TEAL}'/>"
    fs = band * .74; b += _txt(W / 2, band / 2 + fs * .36, title, fs, "#fff", length=W * .92 if len(title) * fs * .47 > W * .92 else None)
    b += f"<rect y='{band}' width='{W}' height='{st}' fill='{YELLOW}'/>"
    fs2 = min(st * .72, .92 * W / (max(1, len(strip)) * .47)); b += _txt(W / 2, band + st / 2 + fs2 * .36, strip, fs2, STRIP_TEXT)
    top = band + st; bot = H - bar; pw, ph = W - 2 * m, bot - top - 2 * m
    b += f"<image x='{m}' y='{top+m}' width='{pw}' height='{ph}' href='{data_uri(panel_img.resize((int(pw), int(ph))), 'JPEG', 92)}'/>"
    for y in (band, top, bot): b += f"<rect y='{y - dv/2:.1f}' width='{W}' height='{dv:.1f}' fill='{INK}'/>"
    b += f"<rect y='{bot}' width='{W/2}' height='{bar}' fill='#fff'/><rect x='{W/2}' y='{bot}' width='{W/2}' height='{bar}' fill='{INK}'/>"
    b += _txt(W * .25, bot + bar / 2 + bar * .56 * .36, f"{pages_n} PAGES", bar * .56, INK)
    b += _txt(W * .75, bot + bar / 2 + bar * .42 * .36, f"© {STUDIO}", bar * .42, "#fff", length=W * .43)
    return html_to_png(_doc(W, H, b), out, W, H)

def build(spec_path: Path):
    S = json.loads(Path(spec_path).read_text(encoding="utf-8")); base = Path(spec_path).parent; out = base / S.get("out_dir", "marketing")
    res = []; qa = {}
    for i, t in enumerate(S["thumbs"][:4]):
        PANEL_QA.clear()
        W = 1200; inner = W - 2 * W * .012; bw = inner * .645; sw = inner - bw - W * .009; ih = 1200 * (1 - .153 - .077 - .133) - 2 * W * .012
        sizes = [(int(bw), int(ih)), (int(sw), int((ih - W * .009) / 2)), (int(sw), int((ih - W * .009) / 2))]
        pans = [panel(p, base, *sizes[j]) for j, p in enumerate(t["panels"][:3])]
        res.append(thumbnail(t["title"], t["strip"], pans, S["pages"], S["grade"], out / f"thumb-{i+1}.png", big_left=(i % 2 == 0)))
        qa[f"thumb-{i+1}"] = {"title": t["title"], "strip": t["strip"], "panels": list(PANEL_QA)}
    PANEL_QA.clear(); c = S["cover"]; pw, ph = 1632 - 40, int(2112 * (1 - .13 - .065 - .095)) - 40
    res.append(cover(c["title"], c["strip"], panel(c["panel"], base, pw, ph), S["pages"], out / "cover.png"))
    qa["cover"] = {"title": c["title"], "strip": c["strip"], "panels": list(PANEL_QA)}
    (out / "_qa.json").write_text(json.dumps(qa, indent=1, ensure_ascii=False), encoding="utf-8")
    return res

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("spec"); a = ap.parse_args()
    for p in build(Path(a.spec)): print(p)
