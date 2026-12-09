#!/usr/bin/env python3
"""
hand_panel.py - build the big cover panel: a real top-down photo of a child's hand
colouring on a blank sheet, with a worksheet page perspective-mapped onto that sheet
(multiply blend, hand + crayon kept on top).

Usage:
  python3 hand_panel.py PAGE.png OUT.png [--photo PHOTO.png] [--debug DIR]
  (as a module: hand_panel.build(page_path, out_path, photo_path=None, debug=None, crop_x0=20))

PAGE.png  : the worksheet page (any size, ~1275x1651 / letter portrait)
OUT.png   : output panel, cropped to the cover's big-panel aspect (1194x1311)
--photo   : the blank-sheet hand photo (default: shared/scenes/cover-v10/photo_honey_clean_src.png - the v10 honey-wood photo with the crayon scribble removed; older looks: v9/photo_honey_src.png, v8/photo_brown_src.png, v7/photo_src.png --crop-x0 91)
--crop-x0 : left edge of the panel crop inside the photo
Only numpy + Pillow are needed.
"""
import sys, json, argparse, os
from collections import deque
import numpy as np
from PIL import Image, ImageFilter

PANEL_W, PANEL_H = 1194, 1311

def default_photo():
    """The shipped v10 hand photo (repo copy first, then the studio checkout)."""
    here = os.path.dirname(os.path.abspath(__file__))
    for base in (os.path.join(here, '..', '..'), os.environ.get('OAK_ROOT') or '', '/opt/tpt/TPT'):
        p = os.path.join(base, 'shared', 'scenes', 'cover-v10', 'photo_honey_clean_src.png')
        if os.path.isfile(p): return os.path.normpath(p)
    return os.path.join(here, '..', '..', 'shared', 'scenes', 'cover-v10', 'photo_honey_clean_src.png')
PAPER_L, PAPER_C = 185, 22   # sheet = bright + near-neutral (works on light or dark wood)
PAPER_TARGET = (240, 240, 238)   # paper is white-balanced to this inside the sheet

def lum(a): return a[...,0]*0.299 + a[...,1]*0.587 + a[...,2]*0.114
def chroma(a):
    return np.hypot(a[...,0]-a[...,1], a[...,1]-a[...,2])

def largest_component(mask):
    h, w = mask.shape
    lab = np.zeros((h, w), np.int32); best = (0, None); cur = 0
    for y0 in range(h):
        for x0 in range(w):
            if mask[y0, x0] and not lab[y0, x0]:
                cur += 1; q = deque([(y0, x0)]); lab[y0, x0] = cur; n = 0
                while q:
                    y, x = q.popleft(); n += 1
                    for dy, dx in ((1,0),(-1,0),(0,1),(0,-1)):
                        yy, xx = y+dy, x+dx
                        if 0 <= yy < h and 0 <= xx < w and mask[yy, xx] and not lab[yy, xx]:
                            lab[yy, xx] = cur; q.append((yy, xx))
                if n > best[0]: best = (n, cur)
    return lab == best[1]

def find_sheet(photo):
    """Return the sheet's 4 corners (TL, TR, BR, BL) in photo pixel coords."""
    W, H = photo.size; s = 256 / max(W, H)
    sm = np.asarray(photo.resize((round(W*s), round(H*s)), Image.BILINEAR), np.float32)
    m = (lum(sm) > PAPER_L) & (chroma(sm) < PAPER_C)
    mi = Image.fromarray((m*255).astype(np.uint8)).filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(3))
    m = largest_component(np.asarray(mi) > 0)
    # fill holes caused by the hand: take row-wise extent
    ys, xs = np.nonzero(m)
    full = np.asarray(photo, np.float32)
    # coarse corners from extremes, refined at full res by edge search
    pts = np.stack([xs, ys], 1) / s
    c = {
      'TL': pts[np.argmin(pts[:,0] + pts[:,1])], 'TR': pts[np.argmax(pts[:,0] - pts[:,1])],
      'BR': pts[np.argmax(pts[:,0] + pts[:,1])], 'BL': pts[np.argmin(pts[:,0] - pts[:,1])]}
    # refine each edge with full-res line fits on the paper/wood boundary
    L = lum(full); paper = (L > PAPER_L) & (chroma(full) < PAPER_C)
    def edge_points(axis, lo, hi, fixed_guess, side):
        out = []
        for t in np.linspace(lo, hi, 40):
            t = int(t)
            if axis == 'v':   # vertical edge: scan x along row t
                row = paper[t, max(0,int(fixed_guess)-40):int(fixed_guess)+40]
                idx = np.nonzero(row)[0]
                if len(idx)==0 or len(idx)==len(row): continue
                x = (idx.min() if side=='left' else idx.max()) + max(0,int(fixed_guess)-40)
                out.append((x, t))
            else:             # horizontal edge: scan y along column t
                col = paper[max(0,int(fixed_guess)-40):int(fixed_guess)+40, t]
                idx = np.nonzero(col)[0]
                if len(idx)==0 or len(idx)==len(col): continue
                y = (idx.min() if side=='top' else idx.max()) + max(0,int(fixed_guess)-40)
                out.append((t, y))
        return np.array(out, np.float64)
    def fit(points, axis):
        # robust line fit: x = a*y + b (vertical) or y = a*x + b (horizontal)
        p = points
        for _ in range(3):
            if axis=='v': A = np.stack([p[:,1], np.ones(len(p))],1); r = p[:,0]
            else:         A = np.stack([p[:,0], np.ones(len(p))],1); r = p[:,1]
            k, *_ = np.linalg.lstsq(A, r, rcond=None); res = np.abs(A@k - r)
            keep = res < max(2.0, np.median(res)*2.5)
            if keep.sum() < 6: break
            p = p[keep]
        return k
    TL, TR, BR, BL = c['TL'], c['TR'], c['BR'], c['BL']
    pad = 0.12
    def span(a, b): d = b-a; return a + d*pad, b - d*pad
    y0, y1 = span(TL[1], BL[1]); left = fit(edge_points('v', y0, y1, (TL[0]+BL[0])/2, 'left'), 'v')
    y0, y1 = span(TR[1], BR[1]); right = fit(edge_points('v', y0, y1, (TR[0]+BR[0])/2, 'right'), 'v')
    x0, x1 = span(TL[0], TR[0]); top = fit(edge_points('h', x0, x1, (TL[1]+TR[1])/2, 'top'), 'h')
    x0, x1 = span(BL[0], BR[0]); bot = fit(edge_points('h', x0, x1, (BL[1]+BR[1])/2, 'bottom'), 'h')
    def inter(v, h):
        # x = a1*y + b1 ; y = a2*x + b2
        a1, b1 = v; a2, b2 = h
        y = (a2*b1 + b2) / (1 - a1*a2); x = a1*y + b1
        return np.array([x + 0.5, y + 0.5])
    return [inter(left, top), inter(right, top), inter(right, bot), inter(left, bot)]

def homography(src, dst):
    A = []; b = []
    for (x, y), (u, v) in zip(src, dst):
        A.append([x, y, 1, 0, 0, 0, -u*x, -u*y]); b.append(u)
        A.append([0, 0, 0, x, y, 1, -v*x, -v*y]); b.append(v)
    return np.linalg.solve(np.array(A, float), np.array(b, float))

def big_components(mask, min_px):
    h, w = mask.shape
    keep = np.zeros((h, w), bool); seen = np.zeros((h, w), bool)
    for y0 in range(h):
        for x0 in range(w):
            if mask[y0, x0] and not seen[y0, x0]:
                comp = [(y0, x0)]; seen[y0, x0] = True; i = 0
                while i < len(comp):
                    y, x = comp[i]; i += 1
                    for dy, dx in ((1,0),(-1,0),(0,1),(0,-1)):
                        yy, xx = y+dy, x+dx
                        if 0 <= yy < h and 0 <= xx < w and mask[yy, xx] and not seen[yy, xx]:
                            seen[yy, xx] = True; comp.append((yy, xx))
                if len(comp) >= min_px:
                    for y, x in comp: keep[y, x] = True
    return keep

def hand_mask(photo_a, sheet_poly):
    """Soft mask (0..1) of hand + crayon over the paper."""
    L = lum(photo_a); C = chroma(photo_a)
    Wd = photo_a.shape[1]; Hd = photo_a.shape[0]
    poly = Image.new('L', (Wd, Hd), 0)
    from PIL import ImageDraw
    ImageDraw.Draw(poly).polygon([tuple(p) for p in sheet_poly], fill=255)
    inside = np.asarray(poly) > 0
    inside_e = np.asarray(poly.filter(ImageFilter.MinFilter(9))) > 0
    paperC = np.median(C[inside]); paperL = np.median(L[inside])
    m = (((C - paperC) > 16) | ((L - paperL) < -95)) & inside_e
    mi = Image.fromarray((m*255).astype(np.uint8))
    mi = mi.filter(ImageFilter.MedianFilter(5))
    mi = mi.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.MinFilter(9))   # close holes
    m = np.asarray(mi) > 0
    # keep only blobs of meaningful size: big components touching the hand region
    small = Image.fromarray((m*255).astype(np.uint8)).resize((Wd//4, Hd//4), Image.NEAREST)
    keep = big_components(np.asarray(small) > 0, 150)
    keep = np.asarray(Image.fromarray((keep*255).astype(np.uint8)).resize((Wd, Hd), Image.NEAREST)) > 0
    m = m & keep
    # hard interior (closed mask, slightly eroded) + soft chroma/luma matte near its boundary
    interior = np.asarray(Image.fromarray((m*255).astype(np.uint8)).filter(ImageFilter.MinFilter(9)), np.float32) / 255.0
    near = np.asarray(Image.fromarray((m*255).astype(np.uint8)).filter(ImageFilter.MaxFilter(11)), np.float32) / 255.0
    soft = np.clip(((C - paperC) - 12.0) / 16.0, 0, 1)
    soft = np.maximum(soft, np.clip(((paperL - L) - 40.0) / 50.0, 0, 1))
    alpha = np.maximum(interior, soft * near)
    alpha = np.asarray(Image.fromarray((alpha*255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.6)), np.float32) / 255.0
    return alpha

def build(page_path, out_path, photo_path=None, debug=None, crop_x0=20):
    photo_path = photo_path or default_photo()
    photo = Image.open(photo_path).convert('RGB')
    W, H = photo.size
    corners = find_sheet(photo)
    pa = np.asarray(photo, np.float32)
    hm = hand_mask(pa, corners)
    page = Image.open(page_path).convert('RGB')
    pw, ph = page.size; page_ar = pw / ph
    TL, TR, BR, BL = [np.array(c) for c in corners]
    sw = (np.linalg.norm(TR-TL) + np.linalg.norm(BR-BL)) / 2
    sh = (np.linalg.norm(BL-TL) + np.linalg.norm(BR-TR)) / 2
    sheet_ar = sw / sh
    # fit page inside the sheet keeping its aspect (letterbox on the long side)
    if page_ar < sheet_ar:   # page narrower -> full height, pad sides
        uh = 1.0; uw = page_ar / sheet_ar
    else:                    # page wider -> full width, pad top/bottom
        uw = 1.0; uh = sheet_ar / page_ar
    u0, u1 = (1-uw)/2, (1+uw)/2; v0, v1 = (1-uh)/2, (1+uh)/2
    def bil(u, v): return (TL*(1-u)*(1-v) + TR*u*(1-v) + BR*u*v + BL*(1-u)*v)
    dst = [bil(u0,v0), bil(u1,v0), bil(u1,v1), bil(u0,v1)]
    src = [(0,0), (pw,0), (pw,ph), (0,ph)]
    coeffs = homography(dst, src)   # output -> input
    # supersample the page for crisp print, then warp
    warped = page.transform((W, H), Image.PERSPECTIVE, tuple(coeffs), resample=Image.BICUBIC, fillcolor=(255,255,255))
    warped = warped.filter(ImageFilter.GaussianBlur(0.55))
    ink = np.asarray(warped, np.float32) / 255.0
    ink = 0.09 + 0.91 * ink                     # printed blacks are never pure black
    ink = ink ** 1.05
    # only inside the sheet
    from PIL import ImageDraw
    poly = Image.new('L', (W, H), 0); ImageDraw.Draw(poly).polygon([tuple(p) for p in corners], fill=255)
    inside = np.asarray(poly.filter(ImageFilter.MinFilter(5)), np.float32)[..., None] / 255.0
    eff = 1 - (1 - ink) * (1 - hm[..., None]) * inside
    # white-balance the bare paper (not the hand) so every photo gives the same clean white sheet
    pm = np.asarray(poly.filter(ImageFilter.MinFilter(15))) > 0
    pm = pm & (hm < 0.02)
    med = np.array([np.median(pa[..., c][pm]) for c in range(3)])
    gain = np.clip(np.array(PAPER_TARGET) / med, 0.9, 1.2)
    gm = np.asarray(poly.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(1.0)), np.float32)[..., None] / 255.0 * (1 - hm[..., None])
    pa = pa * (1 + (gain - 1) * gm)
    out = np.clip(pa * eff, 0, 255).astype(np.uint8)
    res = Image.fromarray(out)
    # crop to panel aspect, centred
    tw = round(H * PANEL_W / PANEL_H)
    if tw <= W:
        x0 = (W - tw) // 2 if crop_x0 is None else max(0, min(W - tw, int(crop_x0))); res = res.crop((x0, 0, x0 + tw, H))
    else:
        th = round(W * PANEL_H / PANEL_W); y0 = (H - th) // 2; res = res.crop((0, y0, W, y0 + th))
    res.save(out_path)
    info = {'corners': [list(map(float, c)) for c in corners], 'sheet_ar': float(sheet_ar), 'out_size': res.size}
    if debug:
        os.makedirs(debug, exist_ok=True)
        Image.fromarray((hm*255).astype(np.uint8)).save(os.path.join(debug, 'hand_mask.png'))
        dbg = photo.copy(); d = ImageDraw.Draw(dbg)
        d.polygon([tuple(p) for p in corners], outline=(255,0,0), width=4)
        d.polygon([tuple(p) for p in dst], outline=(0,0,255), width=3)
        dbg.save(os.path.join(debug, 'corners.png'))
        json.dump(info, open(os.path.join(debug, 'info.json'), 'w'), indent=1)
    return info

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('page'); ap.add_argument('out')
    ap.add_argument('--photo', default=None)
    ap.add_argument('--crop-x0', type=int, default=20, help='left edge of the panel crop in the photo (default 20 keeps both edge supplies tidy for the brown photo)')
    ap.add_argument('--debug', default=None)
    a = ap.parse_args()
    print(json.dumps(build(a.page, a.out, a.photo, a.debug, a.crop_x0)))
