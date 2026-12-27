"""Six original Brand Template cover/thumbnail layouts inspired by top TpT storefronts.

Registered into oakwonder.layouts.TEMPLATES & RENDER so every build, cover-page (1632x2112),
thumbnail (1600x1600), and Admin live preview uses the exact same renderer.
"""
from __future__ import annotations

import math
import os
import re
from pathlib import Path
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

W = 1600
BRAND_LAYOUT_NAMES = (
    "duo-band-mosaic",
    "neon-split-banner",
    "editorial-collage-grid",
    "warm-minimal-crest",
    "crimson-bookend-desk",
    "rainbow-scallop-pop",
)


def _open_page(rel: str, base: Path) -> Image.Image | None:
    p = Path(rel)
    if not p.is_absolute():
        p = Path(base) / p
    if not p.is_file():
        return None
    try:
        return Image.open(p).convert("RGB")
    except Exception:
        return None


def _collect_pages(asset: dict, base: Path, want: int = 4) -> list[Image.Image]:
    """Return up to want distinct real worksheet page images from the build or preview kit."""
    from . import layouts as L

    raw = [str(p) for p in (asset.get("pages") or []) if p]
    if len(raw) < want:
        raw = L._topup_pages(base, raw, want=want)
    if len(raw) < want:
        seen = {os.path.basename(p) for p in raw}
        search_dirs = [Path(base) / "hi"]
        if raw:
            search_dirs.append(Path(raw[0]).parent if Path(raw[0]).is_absolute() else (Path(base) / raw[0]).parent)
        cands = []
        for d in search_dirs:
            if d.is_dir():
                for f in sorted(d.glob("p-*.png")):
                    if f.name not in seen:
                        cands.append(str(f))
                        seen.add(f.name)
        cands.sort(key=lambda x: (os.path.basename(x) == "p-15.png", x))
        raw.extend(cands[: max(0, want - len(raw))])
    imgs = []
    for rel in raw:
        im = _open_page(rel, base)
        if im is not None:
            imgs.append(im)
        if len(imgs) >= want:
            break
    if not imgs:
        blank = Image.new("RGB", (850, 1100), (255, 255, 255))
        ImageDraw.Draw(blank).rectangle([30, 30, 820, 1070], outline=(40, 40, 40), width=6)
        imgs = [blank]
    return imgs


def _wood_backdrop(asset: dict, base: Path, w: int, h: int, tone: str = "warm") -> Image.Image:
    """Load real wood desk photo from scene or cover-desks and tint/crop cleanly to (w, h)."""
    scene_rel = asset.get("scene") or ""
    p = Path(scene_rel)
    if scene_rel and not p.is_absolute():
        p = Path(base) / p
    im = None
    if scene_rel and p.is_file():
        try:
            im = Image.open(p).convert("RGB")
        except Exception:
            im = None
    if im is None:
        fallback = Path("/opt/tpt/TPT/shared/brand-preview/scenes/desk-empty.jpg")
        if fallback.is_file():
            im = Image.open(fallback).convert("RGB")
    if im is None:
        base_col = (182, 134, 84) if tone == "warm" else (232, 232, 230)
        return Image.new("RGB", (w, h), base_col)

    im = ImageOps.fit(im, (w, h), method=Image.LANCZOS, centering=(0.5, 0.5))
    if tone == "warm":
        im = ImageEnhance.Color(im).enhance(1.18)
        im = ImageEnhance.Brightness(im).enhance(0.95)
        im = ImageEnhance.Contrast(im).enhance(1.06)
    elif tone == "whitewash":
        gray = ImageOps.grayscale(im).convert("RGB")
        gray = ImageEnhance.Contrast(gray).enhance(0.55)
        im = Image.blend(gray, Image.new("RGB", (w, h), (246, 247, 248)), 0.72)
    elif tone == "pale_grey":
        gray = ImageOps.grayscale(im).convert("RGB")
        gray = ImageEnhance.Contrast(gray).enhance(0.75)
        im = Image.blend(gray, Image.new("RGB", (w, h), (225, 227, 229)), 0.56)
    elif tone == "honey":
        im = ImageEnhance.Color(im).enhance(1.22)
        im = ImageEnhance.Brightness(im).enhance(1.02)
    return im


def _paste_page_card(
    canvas: Image.Image,
    page: Image.Image,
    cx: int,
    cy: int,
    target_w: int,
    angle: float = 0.0,
    border_col: tuple[int, int, int] = (230, 230, 230),
    border_w: int = 3,
    shadow_alpha: int = 105,
    shadow_blur: int = 18,
    shadow_off: tuple[int, int] = (10, 14),
    backing_col: tuple[int, int, int] | None = None,
    backing_off: tuple[int, int] = (-14, -14),
) -> None:
    """Paste a crisp real worksheet page with optional colored backing sheet, border, rotation, and soft shadow."""
    asp = page.height / max(1, page.width)
    tw = max(40, int(target_w))
    th = max(50, int(round(tw * asp)))
    pg = page.resize((tw, th), Image.LANCZOS).convert("RGBA")

    if border_w > 0:
        d = ImageDraw.Draw(pg)
        d.rectangle([0, 0, tw - 1, th - 1], outline=border_col + (255,), width=border_w)

    if backing_col is not None:
        pad_x = abs(backing_off[0]) + 4
        pad_y = abs(backing_off[1]) + 4
        comp = Image.new("RGBA", (tw + pad_x, th + pad_y), (0, 0, 0, 0))
        bx = 0 if backing_off[0] < 0 else backing_off[0]
        by = 0 if backing_off[1] < 0 else backing_off[1]
        px = -backing_off[0] if backing_off[0] < 0 else 0
        py = -backing_off[1] if backing_off[1] < 0 else 0
        ImageDraw.Draw(comp).rectangle([bx, by, bx + tw - 1, by + th - 1], fill=backing_col + (255,))
        comp.paste(pg, (px, py), pg)
        pg = comp

    pad = shadow_blur * 2 + 24
    if abs(angle) > 0.1:
        pg_rot = pg.rotate(angle, resample=Image.BICUBIC, expand=True)
    else:
        pg_rot = pg

    lw = pg_rot.width + pad * 2
    lh = pg_rot.height + pad * 2
    layer = Image.new("RGBA", (lw, lh), (0, 0, 0, 0))
    alpha_mask = pg_rot.split()[3]
    sh = Image.new("RGBA", (lw, lh), (0, 0, 0, 0))
    sh_solid = Image.new("RGBA", pg_rot.size, (15, 18, 22, shadow_alpha))
    sh.paste(sh_solid, (pad + shadow_off[0], pad + shadow_off[1]), alpha_mask)
    sh = sh.filter(ImageFilter.GaussianBlur(shadow_blur))

    layer.alpha_composite(sh)
    layer.paste(pg_rot, (pad, pad), pg_rot)

    paste_x = int(cx - lw / 2)
    paste_y = int(cy - lh / 2)
    canvas_rgba = canvas.convert("RGBA")
    canvas_rgba.alpha_composite(layer, (paste_x, paste_y))
    canvas.paste(canvas_rgba.convert("RGB"))


def _fit_single_line(text: str, font_fn, max_w: int, max_size: int, min_size: int = 22):
    sz = int(max_size)
    while sz > min_size:
        f = font_fn(sz)
        if f.getlength(text) <= max_w:
            return f
        sz -= 2
    return font_fn(min_size)


def _draw_centered_text(d: ImageDraw.ImageDraw, cx: float, cy: float, text: str, f, fill):
    bb = d.textbbox((0, 0), text, font=f)
    tw = bb[2] - bb[0]
    th = bb[3] - bb[1]
    d.text((cx - tw / 2 - bb[0], cy - th / 2 - bb[1]), text, font=f, fill=fill)


def _draw_left_text(d: ImageDraw.ImageDraw, x: float, cy: float, text: str, f, fill):
    bb = d.textbbox((0, 0), text, font=f)
    th = bb[3] - bb[1]
    d.text((x - bb[0], cy - th / 2 - bb[1]), text, font=f, fill=fill)


def _split_two_lines(asset: dict, S) -> tuple[str, str]:
    parts = [p.strip() for p in (asset.get("title") or "").split("|") if p.strip()]
    if len(parts) >= 2:
        return S.case(parts[0]), S.case(" ".join(parts[1:]))
    words = (parts[0] if parts else "WORKSHEET PACK").split()
    if len(words) >= 2:
        mid = max(1, len(words) // 2)
        return S.case(" ".join(words[:mid])), S.case(" ".join(words[mid:]))
    return S.case(parts[0] if parts else "WORKSHEET"), S.case(asset.get("sub") or "PACKET")


def _extract_grade_code(right: str) -> str:
    up = (right or "").upper()
    if "PREK" in up or "PRE-K" in up:
        return "PK"
    if "KINDERGARTEN" in up or "KG" in up:
        return "KG"
    for g in ("K-2", "K-1", "1-2", "2-3", "3-5", "1ST", "2ND", "3RD", "4TH", "5TH"):
        if g in up:
            return g
    return "K-2"


def _extract_pages_label(right: str) -> str:
    m = re.search(r"(\d+)\s*PAGES?", (right or "").upper())
    return f"{m.group(1)} PAGES" if m else "NO PREP"


def _initials(store: str) -> str:
    words = [w for w in (store or "MS").replace("&", " ").split() if w]
    if not words:
        return "MS"
    if len(words) == 1:
        return words[0][:2].upper()
    return (words[0][0] + words[1][0]).upper()


# ------------------------------------------------------------------
# 1. duo-band-mosaic (inspired by Ref 1: American Symbols)
# ------------------------------------------------------------------
def _extract_grade_full(right: str) -> str:
    parts = [p.strip() for p in (right or "").split("•") if p.strip()]
    if parts:
        return parts[0].upper()
    return "GRADES K-2"


def _crop_top_focus(page: Image.Image, frac: float = 0.80) -> Image.Image:
    """Keep the crisp top+middle activity content so right-strip tiles read clearly at thumbnail size."""
    w, h = page.size
    return page.crop((0, 0, w, max(100, int(h * frac))))


def _paste_prop_sprite(
    canvas: Image.Image,
    filename: str,
    cx: int,
    cy: int,
    target_w: int,
    angle: float = 0.0,
    crop_box: tuple[float, float, float, float] | None = None,
    shadow_alpha: int = 95,
    desat: float = 1.0,
) -> None:
    """Paste an alpha-cut photographed classroom prop with a soft realistic drop shadow."""
    fp = Path("/opt/tpt/TPT/shared/scenes/props") / filename
    if not fp.is_file():
        return
    im = Image.open(fp).convert("RGBA")
    if crop_box is not None:
        w, h = im.size
        im = im.crop((int(w * crop_box[0]), int(h * crop_box[1]), int(w * crop_box[2]), int(h * crop_box[3])))
    bbox = im.getbbox()
    if bbox:
        im = im.crop(bbox)
    asp = im.height / max(1, im.width)
    tw = max(30, int(target_w))
    th = max(30, int(round(tw * asp)))
    im = im.resize((tw, th), Image.LANCZOS)
    if desat < 0.99:
        rgb_part = ImageEnhance.Color(im.convert("RGB")).enhance(desat)
        rgb_part = ImageEnhance.Contrast(rgb_part).enhance(0.92)
        im = Image.merge("RGBA", (*rgb_part.split(), im.split()[3]))
    if abs(angle) > 0.1:
        im = im.rotate(angle, resample=Image.BICUBIC, expand=True)

    pad = 36
    lw, lh = im.width + pad * 2, im.height + pad * 2
    layer = Image.new("RGBA", (lw, lh), (0, 0, 0, 0))
    alpha = im.split()[3]
    sh = Image.new("RGBA", (lw, lh), (0, 0, 0, 0))
    sh.paste(Image.new("RGBA", im.size, (18, 20, 24, shadow_alpha)), (pad + 8, pad + 12), alpha)
    sh = sh.filter(ImageFilter.GaussianBlur(10))
    layer.alpha_composite(sh)
    layer.paste(im, (pad, pad), im)

    c_rgba = canvas.convert("RGBA")
    c_rgba.alpha_composite(layer, (int(cx - lw / 2), int(cy - lh / 2)))
    canvas.paste(c_rgba.convert("RGB"))



# Pencil-tip anchor for the replacement child-hand sprite (1024x1024 source pixels).
_HAND_TIP_XY = (240.0, 208.0)
_HAND_ERASER_XY = (720.0, 590.0)


def _page_content_point(cx, cy, pg_w, angle=0.0, fx=0.80, fy=0.82, aspect=1.294):
    """Point inside the lower-right of a pasted worksheet, accounting for page rotation."""
    import math
    pg_h = pg_w * aspect
    lx = (fx - 0.5) * pg_w
    ly = (fy - 0.5) * pg_h
    if abs(angle) < 0.05:
        return (cx + lx, cy + ly)
    rad = math.radians(angle)
    cos_a, sin_a = math.cos(rad), math.sin(rad)
    # PIL rotate(+angle) is counter-clockwise visually. With y down:
    rx = lx * cos_a + ly * sin_a
    ry = -lx * sin_a + ly * cos_a
    return (cx + rx, cy + ry)



def _paste_hand_tip(
    canvas: Image.Image,
    tip_xy: tuple[float, float],
    target_w: int,
    angle: float = 20.0,
    shadow_alpha: int = 72,
    desat: float = 0.93,
    bounds: tuple[int, int, int, int] | None = None,
) -> None:
    """Paste the child hand so its pencil tip lands on tip_xy.

    target_w is the width of the alpha-cropped sprite. The ferrule and eraser
    stay inside bounds (the canvas by default). Scale grows only until the
    sleeve leaves the bottom or right edge of those bounds.
    """
    fp = Path("/opt/tpt/TPT/shared/scenes/props") / "prop-child-hand.png"
    if not fp.is_file():
        return
    src = Image.open(fp).convert("RGBA")
    bbox = src.getbbox()
    if not bbox:
        return
    tip = (_HAND_TIP_XY[0] - bbox[0], _HAND_TIP_XY[1] - bbox[1])
    eraser = (_HAND_ERASER_XY[0] - bbox[0], _HAND_ERASER_XY[1] - bbox[1])
    src = src.crop(bbox)
    src_w, src_h = src.size

    if bounds is None:
        bx0, by0, bx1, by1 = 0, 0, canvas.width, canvas.height
    else:
        bx0, by0, bx1, by1 = bounds

    def _prepare(tw: int):
        tw = max(40, int(tw))
        th = max(40, int(round(src_h * tw / src_w)))
        im = src.resize((tw, th), Image.LANCZOS)
        t = (tip[0] * tw / src_w, tip[1] * th / src_h)
        e = (eraser[0] * tw / src_w, eraser[1] * th / src_h)
        if desat < 0.99:
            rgb_part = ImageEnhance.Color(im.convert("RGB")).enhance(desat)
            rgb_part = ImageEnhance.Contrast(rgb_part).enhance(0.92)
            im = Image.merge("RGBA", (*rgb_part.split(), im.split()[3]))
        w0, h0 = im.size
        rot = im.rotate(angle, resample=Image.BICUBIC, expand=True) if abs(angle) > 0.1 else im

        def _map(pt):
            if abs(angle) <= 0.1:
                return pt
            mark = Image.new("L", (w0, h0), 0)
            ImageDraw.Draw(mark).ellipse([pt[0] - 2, pt[1] - 2, pt[0] + 2, pt[1] + 2], fill=255)
            mr = mark.rotate(angle, resample=Image.BICUBIC, expand=True)
            bb = mr.point(lambda v: 255 if v > 40 else 0).getbbox()
            if not bb:
                return pt
            return ((bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0)

        return rot, _map(t), _map(e)

    tw = max(40, int(target_w))
    chosen = None
    for _ in range(10):
        rot, tip_r, erase_r = _prepare(tw)
        pad = 36
        ox = tip_xy[0] - (tip_r[0] + pad)
        oy = tip_xy[1] - (tip_r[1] + pad)
        ex = ox + pad + erase_r[0]
        ey = oy + pad + erase_r[1]
        eraser_inside = (bx0 + 4) <= ex <= (bx1 - 10) and (by0 + 4) <= ey <= (by1 - 10)
        sx = ox + pad
        sy = oy + pad
        sleeve_exits = (sx + rot.width) >= (bx1 - 1) or (sy + rot.height) >= (by1 - 1)
        chosen = (rot, tip_r)
        if eraser_inside and sleeve_exits:
            break
        if not eraser_inside:
            nxt = int(tw * 0.90)
            if nxt >= tw or nxt < 70:
                break
            tw = nxt
            continue
        nxt = int(tw * 1.07)
        if nxt <= tw:
            break
        tw = nxt

    rot, tip_r = chosen
    pad = 36
    lw, lh = rot.width + pad * 2, rot.height + pad * 2
    layer = Image.new("RGBA", (lw, lh), (0, 0, 0, 0))
    alpha = rot.split()[3]
    sh = Image.new("RGBA", (lw, lh), (0, 0, 0, 0))
    sh.paste(Image.new("RGBA", rot.size, (18, 20, 24, shadow_alpha)), (pad + 8, pad + 12), alpha)
    sh = sh.filter(ImageFilter.GaussianBlur(10))
    layer.alpha_composite(sh)
    layer.paste(rot, (pad, pad), rot)
    ox = int(round(tip_xy[0] - (tip_r[0] + pad)))
    oy = int(round(tip_xy[1] - (tip_r[1] + pad)))
    c_rgba = canvas.convert("RGBA")
    c_rgba.alpha_composite(layer, (ox, oy))
    canvas.paste(c_rgba.convert("RGB"))


def _clean_light_grey_wood(w: int, h: int, crop_shift: float = 0.5) -> Image.Image:
    """Clean, prop-free pale silver-grey wood plank desk with crisp natural grain and zero yellow cast."""
    im = _clean_oak_desk(w, h, crop_shift=crop_shift)
    gray = ImageOps.grayscale(im)
    gray = ImageOps.autocontrast(gray, cutoff=1)
    gray = ImageEnhance.Contrast(gray).enhance(0.88)
    gray = ImageEnhance.Brightness(gray).enhance(1.36)
    rgb_g = gray.convert("RGB")
    # Crisp light cool-grey wood plank tint (zero yellow cast, natural grain intact)
    return Image.blend(rgb_g, Image.new("RGB", (w, h), (222, 226, 230)), 0.34)


def _clean_oak_desk(w: int, h: int, crop_shift: float = 0.5) -> Image.Image:
    """Clean, prop-free warm honey-oak wood plank desk surface."""
    for cand in (
        Path("/opt/tpt/TPT/shared/scenes/textures/oak-light.jpg"),
        Path("/opt/tpt/TPT/shared/scenes/props/desk-wood.jpg"),
        Path("/opt/tpt/TPT/shared/scenes/props/desk-clean.jpg"),
    ):
        if cand.is_file():
            im = Image.open(cand).convert("RGB")
            im = ImageOps.fit(im, (w, h), method=Image.LANCZOS, centering=(crop_shift, crop_shift))
            im = ImageEnhance.Brightness(im).enhance(1.03)
            im = ImageEnhance.Contrast(im).enhance(0.96)
            return im
    return Image.new("RGB", (w, h), (192, 142, 86))


def _card_callouts(asset: dict) -> list[str]:
    """Return 3 crisp explanatory use-case labels for the right-hand preview cards."""
    defaults = ["BEST FOR CENTERS", "MORNING WORK", "NO-PREP PRINT & GO"]
    for key in ("best_for", "highlights", "tags"):
        vals = asset.get(key)
        if isinstance(vals, list):
            cleaned = [str(v).strip().upper() for v in vals if str(v).strip()]
            if cleaned:
                out = cleaned[:3]
                while len(out) < 3:
                    out.append(defaults[len(out)])
                return out
    return defaults


def t_duo_band_mosaic(asset, base, S, H, right):
    from . import layouts as L

    line1, line2 = _split_two_lines(asset, S)
    pages = _collect_pages(asset, base, want=5)
    c = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(c)

    # Stacked two-tier header + crisp Grade & Page Count badge bar
    top_h = int(H * 0.132)
    bot_h = int(H * 0.106)
    stat_h = int(H * 0.064)
    hdr_h = top_h + bot_h + stat_h

    d.rectangle([0, 0, W, top_h], fill=(255, 255, 255))
    d.rectangle([0, top_h, W, hdr_h], fill=S.primary)

    f1 = _fit_single_line(line1, lambda sz: L.font(S.s["title_font"], sz, 700, S.extra), W - 96, int(top_h * 0.82))
    _draw_centered_text(d, W / 2, top_h / 2, line1, f1, S.ink)

    f2 = _fit_single_line(line2, lambda sz: L.font(S.s["body_font"], sz, 700, S.extra), W - 120, int(bot_h * 0.74))
    _draw_centered_text(d, W / 2, top_h + bot_h / 2 + 2, line2, f2, (255, 255, 255))

    # Crisp dual high-contrast pills: GRADE LEVEL + NUMBER OF PAGES
    grade_txt = _extract_grade_full(right)
    pages_txt = _extract_pages_label(right)
    pill_h = int(stat_h * 0.76)
    pill_cy = top_h + bot_h + stat_h * 0.46
    f_stat = _fit_single_line(
        grade_txt + "   " + pages_txt,
        lambda sz: L.font(S.s["body_font"], sz, 800, S.extra),
        W - 260,
        int(pill_h * 0.62),
    )
    gw = int(f_stat.getlength(grade_txt)) + 66
    pw_st = int(f_stat.getlength(pages_txt)) + 66
    gap_st = 26
    tot_st = gw + gap_st + pw_st
    sx0 = (W - tot_st) / 2

    pal_ov = bool(S.s.get("palette_override"))
    blue_accent = S.footer_bg if pal_ov else (29, 95, 214)
    gold_accent = S.accent if pal_ov else (255, 204, 36)
    gbs = grade_badge_style(S)
    pr = pill_radius(S, pill_h)
    if gbs == "off":
        px0_st = (W - pw_st) // 2
        d.rounded_rectangle([px0_st, pill_cy - pill_h / 2, px0_st + pw_st, pill_cy + pill_h / 2], radius=pr, fill=gold_accent)
        _draw_centered_text(d, px0_st + pw_st / 2, pill_cy, pages_txt, f_stat, _auto_ink_rgb(gold_accent))
    elif gbs == "plain":
        _draw_centered_text(d, sx0 + gw / 2, pill_cy, grade_txt, f_stat, S.title_on_primary)
        px0_st = sx0 + gw + gap_st
        d.rounded_rectangle([px0_st, pill_cy - pill_h / 2, px0_st + pw_st, pill_cy + pill_h / 2], radius=pr, fill=gold_accent)
        _draw_centered_text(d, px0_st + pw_st / 2, pill_cy, pages_txt, f_stat, _auto_ink_rgb(gold_accent))
    else:
        d.rounded_rectangle([sx0, pill_cy - pill_h / 2, sx0 + gw, pill_cy + pill_h / 2], radius=pr, fill=blue_accent)
        _draw_centered_text(d, sx0 + gw / 2, pill_cy, grade_txt, f_stat, _auto_ink_rgb(blue_accent))
        px0_st = sx0 + gw + gap_st
        d.rounded_rectangle([px0_st, pill_cy - pill_h / 2, px0_st + pw_st, pill_cy + pill_h / 2], radius=pr, fill=gold_accent)
        _draw_centered_text(d, px0_st + pw_st / 2, pill_cy, pages_txt, f_stat, _auto_ink_rgb(gold_accent))

    # Body: 69% left clean oak wood hero area + 31% right 3-panel vertical strip with callout labels
    div = 12
    body_y = hdr_h
    body_h = H - body_y
    left_w = int(W * 0.69)
    right_x = left_w + div
    right_w = W - right_x

    # Clean, uncluttered warm honey-oak wood desk background (zero messy props)
    wood_l = _clean_oak_desk(left_w, body_h, crop_shift=0.5)
    c.paste(wood_l, (0, body_y))

    # Reserve generous bottom zone of left panel for bottom-left seller brand pill
    brand_zone = int(body_h * 0.145)
    hero_h = body_h - brand_zone

    # 3 large, distinct, crisp worksheet previews with realistic soft drop shadows
    bg_w = int(min(left_w * 0.48, hero_h * 0.61))
    front_w = int(min(left_w * 0.56, hero_h * 0.71))

    _paste_page_card(
        c, pages[1 % len(pages)],
        int(left_w * 0.27), body_y + int(hero_h * 0.45),
        bg_w, angle=12, border_col=(245, 245, 245), border_w=5, shadow_alpha=130, shadow_blur=20,
    )
    _paste_page_card(
        c, pages[2 % len(pages)],
        int(left_w * 0.73), body_y + int(hero_h * 0.46),
        bg_w, angle=-11, border_col=(245, 245, 245), border_w=5, shadow_alpha=130, shadow_blur=20,
    )
    _paste_page_card(
        c, pages[0],
        int(left_w * 0.50), body_y + int(hero_h * 0.52),
        front_w, angle=0, border_col=S.accent, border_w=10, shadow_alpha=155, shadow_blur=22,
    )

    # Vibrant Seller Brand Pill anchored cleanly at BOTTOM-LEFT of left hero area
    d = ImageDraw.Draw(c)
    store_txt = (S.store or "My Store").strip().upper()
    pill_bh = int(brand_zone * 0.68)
    pill_by = H - int(brand_zone * 0.52)
    seal_r = int(pill_bh * 0.56)
    f_brand = _fit_single_line(
        store_txt,
        lambda sz: L.font(S.s["title_font"], sz, 700, S.extra),
        left_w - seal_r * 2 - 170,
        int(pill_bh * 0.52),
    )
    text_w = int(f_brand.getlength(store_txt))
    brand_pw = min(left_w - 64, text_w + seal_r * 2 + 84)
    bx0 = 32
    bx1 = bx0 + brand_pw
    by0 = pill_by - pill_bh / 2
    by1 = pill_by + pill_bh / 2

    # Subtle drop shadow + crisp white ring + vibrant crimson fill
    bpr = pill_radius(S, pill_bh)
    d.rounded_rectangle([bx0 + 4, by0 + 6, bx1 + 4, by1 + 6], radius=bpr, fill=(52, 30, 14))
    d.rounded_rectangle([bx0 - 5, by0 - 5, bx1 + 5, by1 + 5], radius=bpr + 4, fill=(255, 255, 255))
    d.rounded_rectangle([bx0, by0, bx1, by1], radius=bpr, fill=S.accent)

    # Circular monogram seal integrated on left end of pill
    scx = bx0 + seal_r + 5
    scy = pill_by
    d.ellipse([scx - seal_r, scy - seal_r, scx + seal_r, scy + seal_r], fill=(255, 255, 255), outline=S.primary, width=5)
    f_seal = L.font(S.s["title_font"], int(seal_r * 0.80), 700, S.extra)
    _draw_centered_text(d, scx, scy, _initials(S.store), f_seal, S.primary)

    # Bold store name inside pill
    text_cx = (scx + seal_r + bx1 - 14) / 2
    _draw_centered_text(d, text_cx, pill_by, store_txt, f_brand, _auto_ink_rgb(S.accent))
    maybe_overlay_scalloped_grade(c, S, grade_txt, cx=left_w - 115, cy=body_y + 115, diam=185, gold=gold_accent, plum=S.accent, ink=S.primary)

    # Right 3-panel vertical strip on matching clean oak wood + crisp explanatory use-case callout bar per card
    panel_h = (body_h - div * 2) // 3
    strip_indices = [1, 2, 3]
    callouts = _card_callouts(asset)
    accent_bars = [blue_accent, gold_accent, S.accent]
    shifts = [0.25, 0.50, 0.75]

    for i in range(3):
        py = body_y + i * (panel_h + div)
        ph = (H - py) if i == 2 else panel_h
        bar_h = max(62, int(ph * 0.205))
        card_area_h = ph - bar_h

        w_tile = _clean_oak_desk(right_w, ph, crop_shift=shifts[i])
        c.paste(w_tile, (right_x, py))

        pg = _crop_top_focus(pages[strip_indices[i] % len(pages)], frac=0.78)
        tile_w = int(min(right_w * 0.84, card_area_h * 0.90))
        _paste_page_card(
            c, pg, right_x + right_w // 2, py + card_area_h // 2 + 2,
            tile_w,
            angle=(-2.5 if i == 1 else 2.0),
            border_col=(255, 255, 255), border_w=5, shadow_alpha=130, shadow_blur=14,
        )

        # High-contrast bottom explanatory callout bar ("BEST FOR CENTERS", "MORNING WORK", "NO-PREP PRINT & GO")
        d = ImageDraw.Draw(c)
        bar_y0 = py + card_area_h
        d.rectangle([right_x, bar_y0, W, py + ph], fill=(17, 17, 17))
        d.rectangle([right_x, bar_y0, W, bar_y0 + 7], fill=accent_bars[i])
        lbl = callouts[i]
        f_lbl = _fit_single_line(
            lbl,
            lambda sz: L.font(S.s["body_font"], sz, 800, S.extra),
            right_w - 30,
            int(bar_h * 0.52),
            min_size=20,
        )
        _draw_centered_text(d, right_x + right_w / 2, bar_y0 + (bar_h + 7) / 2, lbl, f_lbl, (255, 255, 255))

    # Crisp thick black grid dividers
    d = ImageDraw.Draw(c)
    d.rectangle([0, body_y - 4, W, body_y + 4], fill=S.primary)
    d.rectangle([left_w, body_y, right_x, H], fill=S.primary)
    for i in (1, 2):
        dy = body_y + i * panel_h + (i - 1) * div
        d.rectangle([right_x, dy, W, dy + div], fill=S.primary)
    return c


# ------------------------------------------------------------------
# 2. neon-split-banner (inspired by Ref 2: Back to School Brochure)
# ------------------------------------------------------------------
def t_neon_split_banner(asset, base, S, H, right):
    from . import layouts as L

    line1, line2 = _split_two_lines(asset, S)
    pages = _collect_pages(asset, base, want=4)
    c = Image.new("RGB", (W, H), S.bg)
    d = ImageDraw.Draw(c)

    top_h = int(H * 0.255)
    rib_h = int(H * 0.068)
    bot_h = int(H * 0.072)

    d.rectangle([0, 0, W, top_h], fill=S.primary)
    f_kicker = _fit_single_line(line1.upper(), lambda sz: L.font(S.s["body_font"], sz, 700, S.extra), W - 90, int(top_h * 0.29))
    _draw_centered_text(d, W / 2, top_h * 0.25, line1.upper(), f_kicker, (255, 255, 255))

    f_hero = _fit_single_line(line2.upper(), lambda sz: L.font(S.s["title_font"], sz, 700, S.extra), W - 80, int(top_h * 0.54))
    _draw_centered_text(d, W / 2, top_h * 0.67, line2.upper(), f_hero, S.title_on_primary)

    d.rectangle([0, top_h, W, top_h + rib_h], fill=S.accent)
    _gb, _uc, _hl, _hr, _ = _editorial_marketing_copy(asset, right, S)
    _is_thumb = str(asset.get("name") or "").lower().startswith("thumb")
    _raw_sub = str(asset.get("sub") or "").strip().upper()
    if _is_thumb and _raw_sub:
        if S.s.get("show_answer_keys") is False:
            _parts = [p.strip() for p in _raw_sub.split("•") if p.strip() and "ANSWER KEY" not in p]
            sub_txt = " • ".join(_parts) if _parts else join_mkt(_hl, _hr)
        else:
            sub_txt = _raw_sub
    elif S.s.get("marketing_top") or S.s.get("show_answer_keys") is False:
        sub_txt = join_mkt(_hl, _hr)
    else:
        sub_txt = _raw_sub or join_mkt(_hl, _hr)
    f_sub = _fit_single_line(sub_txt, lambda sz: L.font(S.s["body_font"], sz, 700, S.extra), W - 72, int(rib_h * 0.56))
    _draw_centered_text(d, W / 2, top_h + rib_h / 2, sub_txt, f_sub, _auto_ink_rgb(S.accent))

    body_y = top_h + rib_h
    body_h = H - body_y - bot_h
    div = 16
    half_w = (W - div) // 2

    # Paste classroom flat-lay props directly onto the desk surface so they stay cleanly clipped inside the wood panels
    wood = _clean_light_grey_wood(W, body_h, crop_shift=0.5)
    rx_p = half_w + div
    # Top-left corner of left panel: colorful crayons tucked neatly below ribbon
    _paste_prop_sprite(wood, "prop-crayons.png", int(half_w * 0.12), int(body_h * 0.14), int(half_w * 0.26), angle=-28)
    # Top-right corner of left panel: sharpened wooden pencil angled cleanly inside left panel
    _paste_prop_sprite(wood, "prop-pencils.png", int(half_w * 0.82), int(body_h * 0.19), int(half_w * 0.10), angle=50, crop_box=(0.46, 0.0, 0.90, 1.0))
    # Top-left corner of right panel: masking tape roll tucked neatly in corner
    _paste_prop_sprite(wood, "prop-tape.png", rx_p + int(half_w * 0.15), int(body_h * 0.15), int(half_w * 0.20), angle=12)
    # Bottom-left corner of right panel: clean wooden pencil peeking nicely along bottom edge
    _paste_prop_sprite(wood, "prop-pencils.png", rx_p + int(half_w * 0.19), int(body_h * 0.91), int(half_w * 0.095), angle=-68, crop_box=(0.46, 0.0, 0.90, 1.0))
    c.paste(wood, (0, body_y))

    neon_cols = [(56, 223, 234), (236, 42, 144), (168, 240, 36), (255, 198, 41)]
    _paste_page_card(
        c, pages[0], int(half_w * 0.36), body_y + int(body_h * 0.48),
        int(half_w * 0.56), angle=11, border_col=(20, 20, 24), border_w=4,
        backing_col=neon_cols[1], backing_off=(-16, -16), shadow_alpha=115,
    )
    _paste_page_card(
        c, pages[1 % len(pages)], int(half_w * 0.68), body_y + int(body_h * 0.58),
        int(half_w * 0.56), angle=-10, border_col=(20, 20, 24), border_w=4,
        backing_col=neon_cols[2], backing_off=(16, -14), shadow_alpha=125,
    )

    rx = half_w + div
    _paste_page_card(
        c, pages[2 % len(pages)], rx + int(half_w * 0.35), body_y + int(body_h * 0.44),
        int(half_w * 0.54), angle=8, border_col=(20, 20, 24), border_w=4,
        backing_col=neon_cols[3], backing_off=(-16, -14), shadow_alpha=115,
    )
    _paste_page_card(
        c, pages[3 % len(pages)], rx + int(half_w * 0.66), body_y + int(body_h * 0.60),
        int(half_w * 0.56), angle=-8, border_col=(20, 20, 24), border_w=4,
        backing_col=neon_cols[0], backing_off=(16, -14), shadow_alpha=125,
    )

    d = ImageDraw.Draw(c)
    d.rectangle([half_w, body_y, half_w + div, H - bot_h], fill=S.primary)
    d.rectangle([0, H - bot_h, W, H], fill=S.footer_bg)

    # Black bottom footer: Grade + Page Count on LEFT, bold vibrant Store Name on RIGHT (no "Created by")
    foot_cy = H - bot_h / 2
    left_txt = (_extract_pages_label(right) if grade_badge_style(S) == "off" else (right or "KINDERGARTEN • 24 PAGES")).upper()
    maybe_overlay_scalloped_grade(c, S, _gb, cx=W - 120, cy=body_y + 115, diam=185, gold=S.accent, plum=S.primary, ink=S.footer_bg)
    store_txt = (S.store or "MY STORE").strip().upper()
    f_left = _fit_single_line(left_txt, lambda sz: L.font(S.s["body_font"], sz, 700, S.extra), int(W * 0.48), int(bot_h * 0.52))
    _draw_left_text(d, 42, foot_cy, left_txt, f_left, (255, 255, 255))

    f_store = _fit_single_line(store_txt, lambda sz: L.font(S.s["title_font"], sz, 700, S.extra), int(W * 0.44), int(bot_h * 0.54))
    bb_s = d.textbbox((0, 0), store_txt, font=f_store)
    sw = bb_s[2] - bb_s[0]
    sh = bb_s[3] - bb_s[1]
    d.text((W - 42 - sw - bb_s[0], foot_cy - sh / 2 - bb_s[1]), store_txt, font=f_store, fill=S.title_on_primary)
    return c


# ------------------------------------------------------------------
# 3. editorial-collage-grid (inspired by Ref 3: End of Year Countdown)
# ------------------------------------------------------------------
def _draw_star(d: ImageDraw.ImageDraw, cx: float, cy: float, r_out: float, r_in: float, fill):
    pts = []
    for i in range(10):
        ang = -math.pi / 2 + i * math.pi / 5
        r = r_out if i % 2 == 0 else r_in
        pts.append((cx + math.cos(ang) * r, cy + math.sin(ang) * r))
    d.polygon(pts, fill=fill)


def _grade_seal_parts(grade_full: str) -> tuple[str, str, str]:
    """Return (kicker, big_code, sub_label) for the round designer grade seal."""
    g = (grade_full or "KINDERGARTEN").upper().strip()
    if "KINDERGARTEN" in g or g == "KG":
        return "GRADE", "K", "KINDERGARTEN"
    if "PRE-K" in g or "PREK" in g:
        return "LEVEL", "PRE-K", "PRESCHOOL"
    for code, sub in (
        ("K-2", "GRADES K-2"),
        ("K-1", "GRADES K-1"),
        ("1-2", "GRADES 1-2"),
        ("2-3", "GRADES 2-3"),
        ("3-5", "GRADES 3-5"),
        ("1ST", "FIRST GRADE"),
        ("2ND", "SECOND GRADE"),
        ("3RD", "THIRD GRADE"),
        ("4TH", "FOURTH GRADE"),
        ("5TH", "FIFTH GRADE"),
    ):
        if code in g:
            return "GRADE", code, sub
    return "GRADE", g[:5], ""


def _paste_grade_seal(
    canvas: Image.Image,
    cx: int,
    cy: int,
    diameter: int,
    grade_full: str,
    S,
    gold=(247, 201, 72),
    plum=(92, 54, 152),
    ink=(20, 20, 24),
    angle: float = -6.0,
) -> None:
    """Render a 3x-supersampled, razor-sharp scalloped designer Grade seal with soft shadow."""
    from . import layouts as L

    ss = 3
    size = diameter * ss
    pad = 24 * ss
    W0 = size + pad * 2
    img = Image.new("RGBA", (W0, W0), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c0 = W0 / 2
    R = size * 0.43

    # 1. Scalloped outer seal (18 plump rounded petals) with crisp dark outline
    n_petals = 18
    petal_r = R * 0.165
    ring_r = R * 0.89
    # Dark outline pass
    for i in range(n_petals):
        a = 2 * math.pi * i / n_petals
        px = c0 + math.cos(a) * ring_r
        py = c0 + math.sin(a) * ring_r
        pr = petal_r + 3.5 * ss
        d.ellipse([px - pr, py - pr, px + pr, py + pr], fill=ink + (255,))
    # Solid gold fill pass
    for i in range(n_petals):
        a = 2 * math.pi * i / n_petals
        px = c0 + math.cos(a) * ring_r
        py = c0 + math.sin(a) * ring_r
        d.ellipse([px - petal_r, py - petal_r, px + petal_r, py + petal_r], fill=gold + (255,))
    d.ellipse([c0 - ring_r, c0 - ring_r, c0 + ring_r, c0 + ring_r], fill=gold + (255,))

    # 2. Inner crisp white medallion circle + subtle gold rim
    r_white = R * 0.80
    d.ellipse([c0 - r_white, c0 - r_white, c0 + r_white, c0 + r_white], fill=(255, 255, 255, 255), outline=ink + (255,), width=int(2.5 * ss))

    # 3. Delicate dashed plum accent ring inside white circle
    r_dash = R * 0.71
    n_dashes = 32
    for i in range(n_dashes):
        a0 = i * (360.0 / n_dashes)
        a1 = a0 + (360.0 / n_dashes) * 0.56
        d.arc([c0 - r_dash, c0 - r_dash, c0 + r_dash, c0 + r_dash], a0, a1, fill=plum + (235,), width=int(2.2 * ss))

    # 4. Tiny decorative stars at 12 o'clock and 6 o'clock (inside top/bottom of dashed ring)
    _draw_star(d, c0, c0 - R * 0.59, 6.8 * ss, 3.0 * ss, gold + (255,))
    _draw_star(d, c0, c0 + R * 0.60, 6.2 * ss, 2.8 * ss, gold + (255,))

    # 5. Stacked bold editorial typography with generous breathing room: GRADE / K / KINDERGARTEN
    kicker, big_code, sub_lbl = _grade_seal_parts(grade_full)
    f_kick = L.font(S.s["body_font"], int(diameter * 0.084 * ss), 800, S.extra)
    _draw_centered_text(d, c0, c0 - R * 0.39, kicker, f_kick, plum + (255,))

    big_max = int(diameter * (0.29 if len(big_code) <= 2 else 0.22) * ss)
    f_big = _fit_single_line(big_code, lambda sz: L.font("Fredoka", sz, 700, S.extra), int(r_dash * 1.54), big_max, min_size=18 * ss)
    _draw_centered_text(d, c0, c0 + R * 0.01, big_code, f_big, ink + (255,))

    if sub_lbl:
        f_sub = _fit_single_line(sub_lbl, lambda sz: L.font(S.s["body_font"], sz, 800, S.extra), int(r_dash * 1.42), int(diameter * 0.074 * ss), min_size=11 * ss)
        _draw_centered_text(d, c0, c0 + R * 0.40, sub_lbl, f_sub, plum + (255,))

    # Downsample 3x -> 1x with LANCZOS for silky-smooth anti-aliasing
    final_sz = W0 // ss
    seal = img.resize((final_sz, final_sz), Image.LANCZOS)
    if abs(angle) > 0.1:
        seal = seal.rotate(angle, resample=Image.BICUBIC, expand=True)

    # Soft drop shadow
    spad = 24
    lw, lh = seal.width + spad * 2, seal.height + spad * 2
    layer = Image.new("RGBA", (lw, lh), (0, 0, 0, 0))
    alpha = seal.split()[3]
    sh = Image.new("RGBA", (lw, lh), (0, 0, 0, 0))
    sh.paste(Image.new("RGBA", seal.size, (24, 18, 36, 72)), (spad + 5, spad + 8), alpha)
    sh = sh.filter(ImageFilter.GaussianBlur(9))
    layer.alpha_composite(sh)
    layer.paste(seal, (spad, spad), seal)

    c_rgba = canvas.convert("RGBA")
    c_rgba.alpha_composite(layer, (int(cx - lw / 2), int(cy - lh / 2)))
    canvas.paste(c_rgba.convert("RGB"))


def _auto_ink_rgb(bg: tuple[int, int, int]) -> tuple[int, int, int]:
    return (20, 22, 28) if (0.299 * bg[0] + 0.587 * bg[1] + 0.114 * bg[2]) > 148 else (255, 255, 255)


def pill_radius(S, height: int, default_r: int | None = None) -> int:
    shape = str((getattr(S, "s", None) or {}).get("pill_shape") or "pill").lower()
    if shape == "sharp":
        return 2
    if shape == "rounded":
        return min(12, max(6, int(height * 0.22)))
    return default_r if default_r is not None else max(1, int(height // 2))


def grade_badge_style(S) -> str:
    return str((getattr(S, "s", None) or {}).get("grade_badge_style") or "default").lower()


def join_mkt(*parts: str) -> str:
    return "  •  ".join([str(p).strip() for p in parts if str(p or "").strip()])


def format_grade_pages(S, grade_badge: str, pages_lbl: str) -> str:
    if grade_badge_style(S) == "off":
        return pages_lbl
    return f"{grade_badge}  •  {pages_lbl}"


def resolve_brand_overrides(
    S,
    *,
    primary: tuple[int, int, int],
    dark: tuple[int, int, int],
    accent: tuple[int, int, int],
    text: tuple[int, int, int] = (255, 255, 255),
    has_custom_primary: bool = False,
    has_custom_accent: bool = False,
    has_custom_footer: bool = False,
) -> dict:
    """Resolve effective cover colors for all 14 Brand Templates.

    When palette_override=True, the admin's chosen Primary / Dark / Accent / Text colors
    cleanly override the template's built-in palette. Otherwise, defaults are 100% preserved.
    """
    sig = getattr(S, "s", None) or {}
    if sig.get("palette_override") is True:
        p = S.primary
        dk = S.footer_bg
        ac = S.accent
        tx = S.colors.get("title_text") or text
        return {
            "override": True,
            "primary": p,
            "dark": dk,
            "accent": ac,
            "text": tx,
            "accent_ink": _auto_ink_rgb(ac),
            "dark_ink": _auto_ink_rgb(dk),
            "primary_ink": _auto_ink_rgb(p),
        }
    p = S.primary if has_custom_primary else primary
    ac = S.accent if has_custom_accent else accent
    dk = S.footer_bg if has_custom_footer else dark
    tx = S.title_on_primary if has_custom_primary else text
    return {
        "override": False,
        "primary": p,
        "dark": dk,
        "accent": ac,
        "text": tx,
        "accent_ink": _auto_ink_rgb(ac),
        "dark_ink": _auto_ink_rgb(dk),
        "primary_ink": _auto_ink_rgb(p),
    }


def draw_grade_seal_or_variant(
    canvas: Image.Image,
    d: ImageDraw.ImageDraw,
    S,
    cx: int,
    cy: int,
    diam: int,
    grade_badge: str,
    *,
    gold: tuple[int, int, int],
    plum: tuple[int, int, int],
    ink: tuple[int, int, int],
    angle: float = -5.0,
) -> None:
    """Draw a scalloped Grade seal, or respect grade_badge_style overrides (pill, plain, off)."""
    from . import layouts as L

    mode = grade_badge_style(S)
    if mode == "off":
        return
    if mode in ("default", "scalloped"):
        _paste_grade_seal(canvas, cx, cy, diam, grade_badge, S, gold=gold, plum=plum, ink=ink, angle=angle)
        return
    if mode == "pill":
        ph = max(46, int(diam * 0.30))
        f_p = _fit_single_line(grade_badge, lambda sz: L.font(S.s["body_font"], sz, 800, S.extra), int(diam * 1.45), int(ph * 0.56))
        pw = min(int(diam * 1.55), int(f_p.getlength(grade_badge)) + 44)
        x0 = max(14, min(W - 14 - pw, int(cx - pw / 2)))
        y0 = max(14, int(cy - ph / 2))
        d.rounded_rectangle([x0, y0, x0 + pw, y0 + ph], radius=pill_radius(S, ph), fill=gold, outline=(255, 255, 255), width=3)
        _draw_centered_text(d, x0 + pw / 2, y0 + ph / 2, grade_badge, f_p, _auto_ink_rgb(gold))
        return
    if mode == "plain":
        f_p = _fit_single_line(grade_badge, lambda sz: L.font(S.s["body_font"], sz, 900, S.extra), int(diam * 1.45), max(28, int(diam * 0.22)))
        _draw_centered_text(d, cx, cy, grade_badge, f_p, plum)


def maybe_overlay_scalloped_grade(
    canvas: Image.Image,
    S,
    grade_badge: str,
    *,
    cx: int,
    cy: int,
    diam: int,
    gold: tuple[int, int, int],
    plum: tuple[int, int, int],
    ink: tuple[int, int, int],
    angle: float = -6.0,
) -> None:
    """When admin explicitly picks grade_badge_style='scalloped' on a non-seal template, draw a crisp Grade seal."""
    if grade_badge_style(S) == "scalloped":
        _paste_grade_seal(canvas, cx, cy, diam, grade_badge, S, gold=gold, plum=plum, ink=ink, angle=angle)


def _editorial_marketing_copy(asset: dict, right: str, S=None) -> tuple[str, str, str, str, str]:
    """Return punchy, non-repetitive TpT teacher-buyer callouts:
    (grade_badge, use_cases_line, hook_bar, feature_pill, count_callout).
    """
    sig = (getattr(S, "s", None) or {}) if S is not None else {}
    grade_badge = _extract_grade_full(right)
    pages_lbl = _extract_pages_label(right)
    num = pages_lbl.split()[0] if pages_lbl and pages_lbl[0].isdigit() else "24"

    # Use-cases line (e.g. CENTERS • MORNING WORK • EARLY FINISHERS; or specific thumb callout)
    custom_sub = str(sig.get("marketing_sub") or "").strip().upper()
    is_thumb = str(asset.get("name") or "").lower().startswith("thumb")
    asset_sub = str(asset.get("sub") or "").strip().upper()
    if is_thumb and asset_sub and not custom_sub:
        if sig.get("show_answer_keys") is False:
            _parts = [p.strip() for p in asset_sub.split("•") if p.strip() and "ANSWER KEY" not in p]
            use_cases = " • ".join(_parts) if _parts else "CENTERS • MORNING WORK • EARLY FINISHERS"
        else:
            use_cases = asset_sub
    elif custom_sub:
        use_cases = custom_sub
    else:
        use_cases = "CENTERS • MORNING WORK • EARLY FINISHERS"
        for key in ("best_for", "highlights", "tags"):
            vals = asset.get(key)
            if isinstance(vals, list) and vals:
                cleaned = [str(v).strip().upper() for v in vals if str(v).strip()]
                if cleaned:
                    use_cases = " • ".join(cleaned[:3])
                    break

    # Primary selling hook bar
    custom_top = str(sig.get("marketing_top") or "").strip().upper()
    hook_bar = custom_top if custom_top else "NO PREP • JUST PRINT & GO!"

    # Secondary feature badge (toggled by show_answer_keys)
    if sig.get("show_answer_keys") is False:
        feature_pill = ""
    elif asset.get("include_answer_key") is False:
        feature_pill = "DIFFERENTIATED PAGES"
    elif isinstance(asset.get("features"), list) and asset["features"]:
        feature_pill = str(asset["features"][0]).strip().upper()
    else:
        feature_pill = "ANSWER KEYS INCLUDED"

    count_callout = f"{num} READY-TO-PRINT PAGES"
    return grade_badge, use_cases, hook_bar, feature_pill, count_callout


def t_editorial_collage_grid(asset, base, S, H, right):
    from . import layouts as L

    line1, line2 = _split_two_lines(asset, S)
    pages = _collect_pages(asset, base, want=4)
    grade_badge, use_cases, hook_bar, feature_pill, count_callout = _editorial_marketing_copy(asset, right, S)

    c = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(c)

    M = 36
    y = 26
    pal_ov = bool(S.s.get("palette_override"))
    gold = S.accent if pal_ov else (247, 201, 72)
    plum = S.footer_bg if pal_ov else (92, 54, 152)

    # Row 1 & 2: Solid black headline block + sunny gold second line on left, scalloped designer Grade seal on top-right
    b1_h = int(H * 0.110)
    b2_h = int(H * 0.076)
    seal_diam = int(min(W * 0.215, (b1_h + b2_h + 14) * 0.96))
    seal_cx = W - M - int(seal_diam * 0.50) - 8
    seal_cy = y + (b1_h + b2_h + 10) // 2

    max_b1_w = seal_cx - int(seal_diam * 0.52) - M - 24
    f1 = _fit_single_line(line1.upper(), lambda sz: L.font(S.s["title_font"], sz, 800, S.extra), max_b1_w - 56, int(b1_h * 0.74))
    tw1 = int(f1.getlength(line1.upper()))
    b1_w = min(max_b1_w, tw1 + 60)
    d.rectangle([M, y, M + b1_w, y + b1_h], fill=S.primary)
    _draw_left_text(d, M + 28, y + b1_h / 2, line1.upper(), f1, (255, 255, 255))
    y += b1_h + 10

    _l2_font = S.s["title_font"] if (S.s.get("title_font") and S.s.get("title_font") != "Poppins") else "Fredoka"
    f2 = _fit_single_line(line2.upper(), lambda sz: L.font(_l2_font, sz, 700, S.extra), max_b1_w, int(b2_h * 0.86))
    _draw_left_text(d, M + 4, y + b2_h / 2, line2.upper(), f2, gold)
    y += b2_h + 8

    # Paste 3x-supersampled scalloped designer Grade seal top-right
    draw_grade_seal_or_variant(c, d, S, seal_cx, seal_cy, seal_diam, grade_badge, gold=gold, plum=plum, ink=S.primary, angle=-6.0)
    d = ImageDraw.Draw(c)

    # Row 3: Crisp black rule + BOLD high-value teacher use-cases line
    d.rectangle([M, y, W - M, y + 4], fill=S.ink)
    y += 12
    feat_h = int(H * 0.044)
    f3 = _fit_single_line(use_cases, lambda sz: L.font(S.s["body_font"], sz, 800, S.extra), W - 2 * M - 8, int(feat_h * 0.68))
    _draw_left_text(d, M + 4, y + feat_h / 2, use_cases, f3, S.ink)
    y += feat_h + 10

    # Row 4: Dual punchy marketing callout strip — Lavender "NO PREP • JUST PRINT & GO!" + Deep Plum "ANSWER KEYS INCLUDED"
    lav_h = int(H * 0.058)
    gap_r4 = 16
    avail_r4 = W - 2 * M - gap_r4
    left_r4_w = int(avail_r4 * 0.54)
    right_r4_w = avail_r4 - left_r4_w

    r4_rad = pill_radius(S, lav_h, default_r=0)
    if feature_pill:
        d.rounded_rectangle([M, y, M + left_r4_w, y + lav_h], radius=r4_rad, fill=S.accent)
        f4l = _fit_single_line(hook_bar, lambda sz: L.font(S.s["body_font"], sz, 800, S.extra), left_r4_w - 36, int(lav_h * 0.56))
        _draw_centered_text(d, M + left_r4_w / 2, y + lav_h / 2, hook_bar, f4l, _auto_ink_rgb(S.accent))
        rx4 = M + left_r4_w + gap_r4
        d.rounded_rectangle([rx4, y, W - M, y + lav_h], radius=r4_rad, fill=plum)
        f4r = _fit_single_line(feature_pill, lambda sz: L.font(S.s["body_font"], sz, 800, S.extra), right_r4_w - 36, int(lav_h * 0.54))
        _draw_centered_text(d, rx4 + right_r4_w / 2, y + lav_h / 2, feature_pill, f4r, _auto_ink_rgb(plum))
    else:
        full_r4_w = W - 2 * M
        d.rounded_rectangle([M, y, M + full_r4_w, y + lav_h], radius=r4_rad, fill=S.accent)
        f4l = _fit_single_line(hook_bar, lambda sz: L.font(S.s["body_font"], sz, 800, S.extra), full_r4_w - 48, int(lav_h * 0.56))
        _draw_centered_text(d, M + full_r4_w / 2, y + lav_h / 2, hook_bar, f4l, _auto_ink_rgb(S.accent))
    y += lav_h + 20

    # Body: Asymmetric 3-pane light grey wood desk collage with photographed classroom props
    gutter = 18
    body_y = y
    body_h = H - body_y - 60
    left_w = int((W - 2 * M - gutter) * 0.42)
    right_x = M + left_w + gutter
    right_w = W - M - right_x
    pane_h = (body_h - gutter) // 2
    pane2_h = body_h - pane_h - gutter

    p1 = _clean_light_grey_wood(left_w, pane_h, crop_shift=0.28)
    _paste_prop_sprite(p1, "prop-crayons.png", int(left_w * 0.14), int(pane_h * 0.18), int(left_w * 0.34), angle=-28)
    c.paste(p1, (M, body_y))

    p2 = _clean_light_grey_wood(left_w, pane2_h, crop_shift=0.68)
    _paste_prop_sprite(p2, "prop-pencils.png", int(left_w * 0.18), int(pane2_h * 0.86), int(left_w * 0.14), angle=-62, crop_box=(0.46, 0.0, 0.90, 1.0))
    c.paste(p2, (M, body_y + pane_h + gutter))

    p3 = _clean_light_grey_wood(right_w, body_h, crop_shift=0.50)
    _paste_prop_sprite(p3, "prop-tape.png", int(right_w * 0.86), int(body_h * 0.11), int(right_w * 0.21), angle=15)
    _paste_prop_sprite(p3, "prop-pencils.png", int(right_w * 0.15), int(body_h * 0.13), int(right_w * 0.10), angle=48, crop_box=(0.46, 0.0, 0.90, 1.0))
    c.paste(p3, (right_x, body_y))

    _paste_page_card(
        c, pages[1 % len(pages)], M + left_w // 2, body_y + pane_h // 2,
        int(min(left_w * 0.72, pane_h * 0.68)), angle=-3,
        border_col=(30, 30, 34), border_w=4, shadow_alpha=95,
    )
    _paste_page_card(
        c, pages[2 % len(pages)], M + left_w // 2, body_y + pane_h + gutter + (body_h - pane_h - gutter) // 2,
        int(min(left_w * 0.72, pane_h * 0.68)), angle=3,
        border_col=(30, 30, 34), border_w=4, shadow_alpha=95,
    )
    _paste_page_card(
        c, pages[0], right_x + int(right_w * 0.40), body_y + int(body_h * 0.42),
        int(right_w * 0.62), angle=-4,
        border_col=(30, 30, 34), border_w=4, shadow_alpha=110,
    )
    _paste_page_card(
        c, pages[3 % len(pages)], right_x + int(right_w * 0.64), body_y + int(body_h * 0.56),
        int(right_w * 0.60), angle=5,
        border_col=(30, 30, 34), border_w=4, shadow_alpha=120,
    )

    # Bottom-right bold count callout block with sunny-gold accent stripe + © STORE NAME below on white margin
    d = ImageDraw.Draw(c)
    pill_h = int(H * 0.068)
    f_pill = _fit_single_line(count_callout, lambda sz: L.font(S.s["body_font"], sz, 800, S.extra), right_w - 54, int(pill_h * 0.54))
    pill_w = min(right_w + 30, int(f_pill.getlength(count_callout)) + 76)
    px1 = W - M
    px0 = px1 - pill_w
    py1 = H - 62
    py0 = py1 - pill_h
    d.rectangle([px0, py0, px1, py1], fill=S.primary)
    d.rectangle([px0, py0, px0 + 14, py1], fill=gold)
    _draw_centered_text(d, (px0 + 14 + px1) / 2, (py0 + py1) / 2, count_callout, f_pill, (255, 255, 255))

    copy_txt = f"© {(S.store or 'MY STORE').upper()}"
    f_cp = _fit_single_line(copy_txt, lambda sz: L.font(S.s["body_font"], sz, 700, S.extra), right_w, 30)
    bb = d.textbbox((0, 0), copy_txt, font=f_cp)
    d.text((px1 - (bb[2] - bb[0]) - 6, py1 + 12), copy_txt, font=f_cp, fill=S.ink)
    return c


# ------------------------------------------------------------------
# 4. warm-minimal-crest (inspired by Ref 4: Bulletin Board Letters)
# ------------------------------------------------------------------
def t_warm_minimal_crest(asset, base, S, H, right):
    from . import layouts as L

    line1, line2 = _split_two_lines(asset, S)
    pages = _collect_pages(asset, base, want=3)
    grade_badge, use_cases, hook_l, hook_r, _count_cta = _editorial_marketing_copy(asset, right, S)
    pages_num = _extract_pages_label(right).replace(" PAGES", "").strip()
    c = Image.new("RGB", (W, H), S.bg)
    d = ImageDraw.Draw(c)

    pal_ov = bool(S.s.get("palette_override"))
    espresso = S.footer_bg if pal_ov else (42, 33, 30)
    terracotta = S.primary if pal_ov else (198, 92, 54)
    peach = S.primary  # warm apricot/peach
    lilac = S.accent if pal_ov else (118, 84, 178)

    # 1. Generous warm cream header with BIG, bold, thumbnail-readable title + use-case strip
    hdr_h = int(H * 0.258)
    kicker = line1.upper()
    f_kick = _fit_single_line(kicker, lambda sz: L.font(S.s["title_font"], sz, 700, S.extra), W - 120, int(hdr_h * 0.24))
    _draw_centered_text(d, W / 2, hdr_h * 0.175, kicker, f_kick, terracotta)

    title_tc = line2.title()
    f_tit = _fit_single_line(title_tc, lambda sz: L.font(S.s["title_font"], sz, 700, S.extra), W - 96, int(hdr_h * 0.48))
    _draw_centered_text(d, W / 2, hdr_h * 0.515, title_tc, f_tit, espresso)

    # Crisp use-case callout strip under title: CENTERS • MORNING WORK • EARLY FINISHERS
    uc_h = int(hdr_h * 0.165)
    uc_y0 = int(hdr_h * 0.795)
    f_uc = _fit_single_line(use_cases, lambda sz: L.font(S.s["body_font"], sz, 800, S.extra), W - 140, int(uc_h * 0.64))
    uc_w = min(W - 84, int(f_uc.getlength(use_cases)) + 64)
    uc_x0 = (W - uc_w) // 2
    d.rounded_rectangle([uc_x0, uc_y0, uc_x0 + uc_w, uc_y0 + uc_h], radius=pill_radius(S, uc_h), fill=(252, 238, 224), outline=peach, width=3)
    _draw_centered_text(d, W / 2, uc_y0 + uc_h / 2, use_cases, f_uc, espresso)

    # 2. Clean warm honey-oak wood photo card with 3 crisp fanned worksheet pages
    M = 36
    bot_h = int(H * 0.168)
    card_y0 = hdr_h + 22
    card_y1 = H - bot_h + 14
    card_w = W - 2 * M
    card_h = card_y1 - card_y0

    wood = _clean_oak_desk(card_w, card_h)
    L.rounded_paste(c, wood, (M, card_y0), 34)
    d = ImageDraw.Draw(c)
    d.rounded_rectangle([M, card_y0, M + card_w, card_y0 + card_h], radius=34, outline=(228, 206, 184), width=4)

    # 3 crisp fanned worksheet previews centered cleanly below the top marketing pills
    _paste_page_card(
        c, pages[0], M + int(card_w * 0.25), card_y0 + int(card_h * 0.56),
        int(card_w * 0.355), angle=11, border_col=(255, 255, 255), border_w=10, shadow_alpha=95,
    )
    _paste_page_card(
        c, pages[1 % len(pages)], M + int(card_w * 0.50), card_y0 + int(card_h * 0.52),
        int(card_w * 0.375), angle=-1.5, border_col=(255, 255, 255), border_w=10, shadow_alpha=115,
    )
    _paste_page_card(
        c, pages[2 % len(pages)], M + int(card_w * 0.75), card_y0 + int(card_h * 0.57),
        int(card_w * 0.355), angle=-12, border_col=(255, 255, 255), border_w=10, shadow_alpha=100,
    )

    # 3. Prominent dual high-converting marketing pills straddling the top edge of the wood card
    d = ImageDraw.Draw(c)
    ph_pl = int(H * 0.048)
    py0 = card_y0 - ph_pl // 2 + 4
    gap_pl = 22
    avail_pl = card_w - 28 - gap_pl
    lw_max = int(avail_pl * 0.56)
    rw_max = avail_pl - lw_max

    wpr = pill_radius(S, ph_pl)
    f_hl = _fit_single_line(hook_l, lambda sz: L.font(S.s["body_font"], sz, 800, S.extra), lw_max - 44, int(ph_pl * 0.48))
    pw_l = min(lw_max, int(f_hl.getlength(hook_l)) + 52)
    lx0 = M + 14 if hook_r else (W - pw_l) // 2
    d.rounded_rectangle([lx0 - 3, py0 - 3, lx0 + pw_l + 3, py0 + ph_pl + 3], radius=wpr + 2, fill=(255, 255, 255))
    d.rounded_rectangle([lx0, py0, lx0 + pw_l, py0 + ph_pl], radius=wpr, fill=terracotta)
    _draw_centered_text(d, lx0 + pw_l / 2, py0 + ph_pl / 2, hook_l, f_hl, _auto_ink_rgb(terracotta))

    if hook_r:
        f_hr = _fit_single_line(hook_r, lambda sz: L.font(S.s["body_font"], sz, 800, S.extra), rw_max - 44, int(ph_pl * 0.48))
        pw_r = min(rw_max, int(f_hr.getlength(hook_r)) + 52)
        rx1 = W - M - 14
        rx0 = rx1 - pw_r
        d.rounded_rectangle([rx0 - 3, py0 - 3, rx1 + 3, py0 + ph_pl + 3], radius=wpr + 2, fill=(255, 255, 255))
        d.rounded_rectangle([rx0, py0, rx1, py0 + ph_pl], radius=wpr, fill=lilac)
        _draw_centered_text(d, (rx0 + rx1) / 2, py0 + ph_pl / 2, hook_r, f_hr, _auto_ink_rgb(lilac))

    # 4. Strong, high-contrast designer footer banner (deep espresso + warm peach accent rule)
    ban_y0 = H - bot_h
    d.rounded_rectangle([0, ban_y0 - 8, W, H + 40], radius=34, fill=peach)
    d.rounded_rectangle([0, ban_y0 + 2, W, H + 40], radius=30, fill=espresso)

    # Bottom-left 3x-supersampled scalloped Grade medallion badge harmonized to warm peach/terracotta/espresso
    seal_diam = int(min(W * 0.215, bot_h * 1.18))
    seal_cx = 36 + int(seal_diam * 0.50)
    seal_cy = ban_y0 + bot_h // 2 - 8
    draw_grade_seal_or_variant(c, d, S, seal_cx, seal_cy, seal_diam, grade_badge, gold=peach, plum=terracotta, ink=espresso, angle=-5.0)
    d = ImageDraw.Draw(c)

    # Bold prominent Store Name + crisp Page Count / Print & Go pill (no redundant grade text)
    tx0 = seal_cx + int(seal_diam * 0.52) + 34
    tx_max = W - tx0 - 44

    store_txt = (S.store or "MY STORE").upper()
    f_b1 = _fit_single_line(store_txt, lambda sz: L.font(S.s["title_font"], sz, 700, S.extra), tx_max, int(bot_h * 0.31))
    _draw_left_text(d, tx0, ban_y0 + bot_h * 0.33, store_txt, f_b1, (255, 255, 255))

    meta_pill_txt = f"{pages_num} READY-TO-PRINT PAGES  •  PRINT & GO"
    mp_h = int(bot_h * 0.32)
    mp_y0 = int(ban_y0 + bot_h * 0.57)
    f_b2 = _fit_single_line(meta_pill_txt, lambda sz: L.font(S.s["body_font"], sz, 800, S.extra), tx_max - 48, int(mp_h * 0.54))
    mp_w = min(tx_max, int(f_b2.getlength(meta_pill_txt)) + 56)
    d.rounded_rectangle([tx0, mp_y0, tx0 + mp_w, mp_y0 + mp_h], radius=pill_radius(S, mp_h), fill=peach)
    _draw_centered_text(d, tx0 + mp_w / 2, mp_y0 + mp_h / 2, meta_pill_txt, f_b2, _auto_ink_rgb(peach))

    return c


# ------------------------------------------------------------------
# 5. crimson-bookend-desk (inspired by Ref 5: December Writing)
# ------------------------------------------------------------------
def t_crimson_bookend_desk(asset, base, S, H, right):
    from . import layouts as L

    line1, line2 = _split_two_lines(asset, S)
    full_title = f"{line1} {line2}".strip().upper()
    pages = _collect_pages(asset, base, want=2)
    grade_badge, use_cases, hook_l, hook_r, _count_cta = _editorial_marketing_copy(asset, right, S)
    pages_lbl = _extract_pages_label(right)
    c = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(c)

    micro_h = int(H * 0.064)
    title_h = int(H * 0.188)
    bot_h = int(H * 0.084)

    # 1. Top crimson bookend bar: NO PREP • JUST PRINT & GO!  •  ANSWER KEYS INCLUDED
    d.rectangle([0, 0, W, micro_h], fill=S.primary)
    kicker_txt = join_mkt(hook_l, hook_r)
    f_mk = _fit_single_line(kicker_txt, lambda sz: L.font(S.s["body_font"], sz, 800, S.extra), W - 76, int(micro_h * 0.54))
    _draw_centered_text(d, W / 2, micro_h / 2, kicker_txt, f_mk, (255, 255, 255))

    # 2. Crisp white title strip with bold condensed headline + use-case line
    d.rectangle([0, micro_h, W, micro_h + title_h], fill=(255, 255, 255))
    f_ht = _fit_single_line(full_title, lambda sz: L.font(S.s["title_font"], sz, 700, S.extra), W - 84, int(title_h * 0.58))
    _draw_centered_text(d, W / 2, micro_h + title_h * 0.37, full_title, f_ht, S.ink)

    f_st = _fit_single_line(use_cases, lambda sz: L.font(S.s["body_font"], sz, 800, S.extra), W - 96, int(title_h * 0.22))
    _draw_centered_text(d, W / 2, micro_h + title_h * 0.79, use_cases, f_st, S.primary)

    # 3. Clean light grey wood desk + realistically scaled, subtle classroom flat-lay props (clipped inside desk)
    body_y = micro_h + title_h
    body_h = H - body_y - bot_h
    desk = _clean_light_grey_wood(W, body_h)

    _paste_prop_sprite(desk, "prop-crayons.png", int(W * 0.045), int(body_h * 0.11), int(W * 0.125), angle=-18, shadow_alpha=58, desat=0.80)
    _paste_prop_sprite(desk, "prop-tape.png", int(W * 0.945), int(body_h * 0.10), int(W * 0.102), angle=14, shadow_alpha=55, desat=0.84)

    # 2 large, crisp angled worksheet pages pasted onto desk canvas so the child hand can sit cleanly on top & clip at desk bottom
    _paste_page_card(
        desk, pages[0], int(W * 0.295), int(body_h * 0.515),
        int(W * 0.448), angle=4.8, border_col=(242, 242, 242), border_w=4, shadow_alpha=120,
    )
    _paste_page_card(
        desk, pages[1 % len(pages)], int(W * 0.705), int(body_h * 0.505),
        int(W * 0.448), angle=-4.2, border_col=(242, 242, 242), border_w=4, shadow_alpha=120,
    )

    # Natural top-down child's hand holding a yellow pencil entering from bottom-right edge & lightly touching right worksheet margin
    _hand_tip = _page_content_point(int(W * 0.705), int(body_h * 0.505), int(W * 0.448), -4.2)
    _paste_hand_tip(desk, _hand_tip, int(W * 0.448 * 0.79), angle=20.0, shadow_alpha=72, desat=0.93)
    c.paste(desk, (0, body_y))

    # 4. Bottom crimson bookend footer: Grade pill + Page Count pill on bottom-left, Store Name ONLY on bottom-right
    d = ImageDraw.Draw(c)
    fy0 = H - bot_h
    pad_x = 34
    d.rectangle([0, fy0, W, H], fill=S.footer_bg)

    gp_h = int(bot_h * 0.62)
    gp_y0 = fy0 + (bot_h - gp_h) // 2

    cpr = pill_radius(S, gp_h)
    gbs = grade_badge_style(S)
    gold_c = S.accent if S.s.get("palette_override") else (247, 201, 72)
    f_gp = _fit_single_line(grade_badge, lambda sz: L.font(S.s["body_font"], sz, 800, S.extra), int(W * 0.27), int(gp_h * 0.54))
    gp_w = min(int(W * 0.30), int(f_gp.getlength(grade_badge)) + 46)
    if gbs == "off":
        pp_x0 = pad_x
    elif gbs == "plain":
        _draw_left_text(d, pad_x, gp_y0 + gp_h / 2, grade_badge, f_gp, (255, 255, 255))
        pp_x0 = pad_x + int(f_gp.getlength(grade_badge)) + 24
    else:
        d.rounded_rectangle([pad_x, gp_y0, pad_x + gp_w, gp_y0 + gp_h], radius=cpr, fill=(255, 255, 255))
        _draw_centered_text(d, pad_x + gp_w / 2, gp_y0 + gp_h / 2, grade_badge, f_gp, S.footer_bg)
        pp_x0 = pad_x + gp_w + 16

    f_pp = _fit_single_line(pages_lbl, lambda sz: L.font(S.s["body_font"], sz, 800, S.extra), int(W * 0.20), int(gp_h * 0.54))
    pp_w = min(int(W * 0.22), int(f_pp.getlength(pages_lbl)) + 44)
    d.rounded_rectangle([pp_x0, gp_y0, pp_x0 + pp_w, gp_y0 + gp_h], radius=cpr, fill=gold_c)
    _draw_centered_text(d, pp_x0 + pp_w / 2, gp_y0 + gp_h / 2, pages_lbl, f_pp, _auto_ink_rgb(gold_c))
    maybe_overlay_scalloped_grade(c, S, grade_badge, cx=W - 125, cy=body_y + 115, diam=190, gold=gold_c, plum=S.primary, ink=S.footer_bg)

    # Bold pure-white Store Name on bottom-right
    store_txt = (S.store or "MY STORE").upper()
    store_max_w = W - (pp_x0 + pp_w + 36) - pad_x
    f_ft = _fit_single_line(store_txt, lambda sz: L.font(S.s["body_font"], sz, 800, S.extra), store_max_w, int(bot_h * 0.48))
    tw_s = int(f_ft.getlength(store_txt))
    _draw_left_text(d, W - pad_x - tw_s, fy0 + bot_h / 2, store_txt, f_ft, (255, 255, 255))

    return c


# ------------------------------------------------------------------
# 6. rainbow-scallop-pop (inspired by Ref 6: Back to School Morning Work)
# ------------------------------------------------------------------
def t_rainbow_scallop_pop(asset, base, S, H, right):
    from . import layouts as L

    line1, line2 = _split_two_lines(asset, S)
    pages = _collect_pages(asset, base, want=2)
    grade_badge, use_cases, hook_l, hook_r, _count_cta = _editorial_marketing_copy(asset, right, S)
    pages_lbl = _extract_pages_label(right)
    c = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(c)

    # 1. Top lime-green scalloped awning header WITH bold TpT marketing terms
    band_h = int(H * 0.056)
    d.rectangle([0, 0, W, band_h], fill=S.primary)
    sc_r = 52
    for cx in range(sc_r // 2, W + sc_r, int(sc_r * 1.56)):
        d.ellipse([cx - sc_r, band_h - int(sc_r * 0.55), cx + sc_r, band_h + int(sc_r * 0.52)], fill=S.primary)

    top_mkt = join_mkt(hook_l, hook_r)
    f_tm = _fit_single_line(top_mkt, lambda sz: L.font(S.s["body_font"], sz, 800, S.extra), W - 76, int(band_h * 0.58))
    _draw_centered_text(d, W / 2, band_h * 0.52, top_mkt, f_tm, (255, 255, 255))

    # 2. Bold kicker + multicolor rainbow rounded headline
    y = int(H * 0.128)
    f_k = _fit_single_line(line1.upper(), lambda sz: L.font(S.s["body_font"], sz, 700, S.extra), W - 160, int(H * 0.062))
    _draw_centered_text(d, W / 2, y, line1.upper(), f_k, (42, 44, 48))

    rainbow = [
        (255, 71, 157),
        (246, 198, 28),
        (20, 200, 224),
        (255, 136, 38),
        (62, 201, 40),
    ]
    hero_txt = line2.upper()
    f_h = _fit_single_line(hero_txt, lambda sz: L.font(S.s["title_font"], sz, 700, S.extra), W - 90, int(H * 0.112))
    tot_w = f_h.getlength(hero_txt)
    hx = (W - tot_w) / 2
    hy_c = int(H * 0.228)
    bb_ref = d.textbbox((0, 0), hero_txt, font=f_h)
    hy = hy_c - (bb_ref[3] - bb_ref[1]) / 2 - bb_ref[1]
    ci = 0
    for ch in hero_txt:
        col = rainbow[ci % len(rainbow)] if ch != " " else (0, 0, 0)
        if ch != " ":
            d.text((hx, hy), ch, font=f_h, fill=col)
            ci += 1
        hx += f_h.getlength(ch)

    # 3. Hot-pink subtitle ribbon with punchy teacher use-case copy
    rib_h = int(H * 0.058)
    f_s = _fit_single_line(use_cases, lambda sz: L.font(S.s["body_font"], sz, 800, S.extra), W - 180, int(rib_h * 0.56))
    rib_w = min(W - 110, int(f_s.getlength(use_cases)) + 88)
    ry0 = int(H * 0.296)
    d.rounded_rectangle([(W - rib_w) / 2, ry0, (W + rib_w) / 2, ry0 + rib_h], radius=pill_radius(S, rib_h, default_r=14), fill=S.accent)
    _draw_centered_text(d, W / 2, ry0 + rib_h / 2, use_cases, f_s, _auto_ink_rgb(S.accent))

    # 4. Crisp airy studio spread with 2 angled offset-backed worksheets (completely unobstructed, NO KG badge)
    bot_h = int(H * 0.072)
    body_y = ry0 + rib_h + 20
    body_h = H - body_y - bot_h

    _paste_page_card(
        c, pages[1 % len(pages)], int(W * 0.675), body_y + int(body_h * 0.49),
        int(W * 0.435), angle=-2.5, border_col=(210, 210, 210), border_w=3,
        backing_col=(255, 136, 38), backing_off=(-18, -18), shadow_alpha=75,
    )
    _paste_page_card(
        c, pages[0], int(W * 0.335), body_y + int(body_h * 0.535),
        int(W * 0.435), angle=3.0, border_col=(210, 210, 210), border_w=3,
        backing_col=(20, 200, 224), backing_off=(-18, -18), shadow_alpha=85,
    )

    # 5. Lime-green bottom footer: Store Name ONLY on bottom-left, Grade + Page Count pill on bottom-right
    d = ImageDraw.Draw(c)
    fy0 = H - bot_h
    pad_x = 34
    d.rectangle([0, fy0, W, H], fill=S.footer_bg)

    gp_txt = format_grade_pages(S, grade_badge, pages_lbl)
    gp_h = int(bot_h * 0.66)
    gp_y0 = fy0 + (bot_h - gp_h) // 2
    f_gp = _fit_single_line(gp_txt, lambda sz: L.font(S.s["body_font"], sz, 800, S.extra), int(W * 0.46), int(gp_h * 0.54))
    gp_w = min(int(W * 0.50), int(f_gp.getlength(gp_txt)) + 54)
    gp_x0 = W - pad_x - gp_w
    if grade_badge_style(S) == "plain":
        _draw_centered_text(d, (gp_x0 + W - pad_x) / 2, gp_y0 + gp_h / 2, gp_txt, f_gp, _auto_ink_rgb(S.footer_bg))
    else:
        d.rounded_rectangle([gp_x0, gp_y0, W - pad_x, gp_y0 + gp_h], radius=pill_radius(S, gp_h), fill=(255, 255, 255))
        _draw_centered_text(d, (gp_x0 + W - pad_x) / 2, gp_y0 + gp_h / 2, gp_txt, f_gp, (28, 34, 28))
    maybe_overlay_scalloped_grade(c, S, grade_badge, cx=W - 125, cy=ry0 + rib_h + 115, diam=185, gold=S.accent, plum=S.primary, ink=S.footer_bg)

    store_txt = (S.store or "MY STORE").upper()
    store_max_w = gp_x0 - pad_x - 32
    f_cb = _fit_single_line(store_txt, lambda sz: L.font(S.s["body_font"], sz, 800, S.extra), store_max_w, int(bot_h * 0.48))
    _draw_left_text(d, pad_x, fy0 + bot_h / 2, store_txt, f_cb, (255, 255, 255))

    return c


BRAND_RENDERERS = {
    "duo-band-mosaic": t_duo_band_mosaic,
    "neon-split-banner": t_neon_split_banner,
    "editorial-collage-grid": t_editorial_collage_grid,
    "warm-minimal-crest": t_warm_minimal_crest,
    "crimson-bookend-desk": t_crimson_bookend_desk,
    "rainbow-scallop-pop": t_rainbow_scallop_pop,
}
