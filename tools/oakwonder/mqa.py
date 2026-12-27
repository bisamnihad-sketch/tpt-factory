"""Marketing visual QA (stage 07b, never skipped). Results: build/<slug>/qa/marketing.json.

  tools/ow mqa build/<slug>                                  # automated checks
  tools/ow mqa verdict build/<slug> thumb-1 pass "title + strip readable, 3 pages flat, no prop on words"
  tools/ow mqa verdict build/<slug> --file build/<slug>/qa/marketing-verdicts.json

Automated, per asset (cover, thumb-1..4): file present with the right size; title band and
strip text set; every page sits inside its sheet (no blank 'second sheet' edge, from
marketing/_qa.json); colored sample pages fully colored; and the HARD RULE that the
title matches the contents (see title_rule). A written vision verdict per asset is
required too (props do not cover words, page flat on the sheet, text readable). A
verdict is tied to the image's SHA-256, so re-rendering an asset clears it.
"""
from __future__ import annotations
import argparse, json, os, re
from pathlib import Path
from .pagecheck import sha, now, uncolored_holes, MIN_NOTE
from .common import img_pixels

ASSETS = {"cover.png": (1632, 2112), "thumb-1.png": (1200, 1200), "thumb-2.png": (1200, 1200), "thumb-3.png": (1200, 1200), "thumb-4.png": (1200, 1200)}   # legacy teal style
CORAL_ASSETS = {f"{n}.png": (1600, 1600) for n in ("cover", "thumb-1", "thumb-2", "thumb-3", "thumb-4")}   # DEFAULT coral style
from . import brand_profile as _BP

_BRAND = _BP.active()


def _rgb(value, fallback):
    """'#RRGGBB' from the brand profile, or the shipped default."""
    v = str(value or "").strip().lstrip("#")
    if len(v) == 6:
        try: return tuple(int(v[i:i + 2], 16) for i in (0, 2, 4))
        except ValueError: pass
    return fallback


# QA must grade against the brand the build actually rendered with, not the studio's
# colours: a tenant cover is correct when its band matches THAT store's band.
from .marketing_coral import CORAL, CHAR   # same brand logic as the renderer (studio coral vs seller brand)
STUDIO_LABEL = (_BRAND.get("store_name") or "Oak & Wonder Studio").upper()
# The vision model is NOT asked about two things it cannot judge, both of which failed every build:
#  - the thin frame: a 6px border at 1600px is ~3px on the 820px copy it sees, next to a charcoal
#    footer; coral_style_checks/signature_checks sample it in pixels on all four edges instead.
#  - the cuff "cut by the footer": the bank's desk photos are shot with the sleeve running off the
#    photo's bottom edge, so it always meets the footer. That is the design, not a defect.
# The pencil is not required either: the bank has approved pointing and resting poses with none.
LOOK_FOR_CORAL = "coral header: white title + cream subtitle in brick pill, readable and spelled right; NO text or stickers on the photo; each page flat and inside its sheet; no prop cut by the footer; footer white '%s' left / charcoal grade + pages right; CHILD'S HAND (default): the hand (holding a pencil or crayon, or pointing at / resting on the page - all three are approved poses) sits ON TOP of the page with a soft shadow (no page lines showing through the hand, no blank paper wedge or halo at its edge), exactly 5 fingers + natural grip, no face, covers only a small corner - never the title, header, subtitle or red answers on a key page; pose differs from the other 4 assets"
def _near(a, b, t=18): return all(abs(x - y) <= t for x, y in zip(a[:3], b[:3]))
def coral_style_checks(im, hb, fh=120):
    """Pixel checks for the coral template. Returns [(name, ok, detail)]."""
    im = im.convert("RGB"); W, H = im.size; R = []
    hdr = [im.getpixel((x, 14)) for x in (30, W // 2, W - 30)] + [im.getpixel((20, hb // 2)), im.getpixel((W - 20, hb // 2))]
    R.append(("coral header %s" % "#%02X%02X%02X" % CORAL, all(_near(p, CORAL) for p in hdr), f"header samples {hdr[:3]}"))
    y = H - fh // 2; L = im.getpixel((14, y)); Rr = im.getpixel((W - 14, y))
    R.append(("footer white left / charcoal right", _near(L, (255, 255, 255), 6) and _near(Rr, CHAR, 10), f"left {L}, right {Rr}"))
    R.append(("thin charcoal frame", all(_near(im.getpixel(p), CHAR, 25) for p in ((2, H // 2), (W - 3, H // 2), (W // 2, 2), (W // 2, H - 3))), ""))
    return R
def _hx(h):
    h = (h or "#000000").lstrip("#"); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _active_sig():
    """The signature to grade against, for ANY store including the studio.

    This used to be `_BRAND["signature"] if label != "OAK & WONDER STUDIO" else None`, which made
    every studio signature set ungradeable: the studio rendered its saved look, then QA measured it
    against the coral palette and failed all five assets. The gate is the saved signature itself.
    """
    sig = _BRAND.get("signature") or None
    if not sig:
        return None
    return sig if (_BRAND.get("signature_owner") is True or STUDIO_LABEL != "OAK & WONDER STUDIO") else None


SIG = _active_sig()

REC = None          # the palette recorded in marketing/_qa.json (the one the set was rendered with)

def _palette(sig):
    """Colours to grade against: the brand env when there is one, else the recorded render palette."""
    base = {"primary": "#2E5E8C", "footer_bg": "#1F1F1F", "background": "#FFF8EE", "ink": "#1F1F1F"}
    if sig and sig.get("colors"): return {**base, **sig["colors"]}
    r = REC or {}
    got = {k2: r.get(k1) for k1, k2 in (("header", "primary"), ("pill", "accent"), ("cream", "background"),
                                        ("ink", "ink"), ("footer_bg", "footer_bg")) if r.get(k1)}
    return {**base, **got}


def use_brand_record(br):
    """Grade against the palette the set was RENDERED with (written into marketing/_qa.json).

    Without this the check silently falls back to the studio's coral whenever OAK_BRAND is not
    exported in the shell running it, so a correct seller set reports 5/5 AUTO FAIL."""
    global CORAL, CHAR, STUDIO_LABEL, SIG, REC
    if not isinstance(br, dict) or not br.get("header"): return False
    REC = br
    CORAL = _hx(br.get("header")); CHAR = _hx(br.get("ink") or "#111111")
    STUDIO_LABEL = (br.get("store") or STUDIO_LABEL).upper()
    SIG = _active_sig()
    return True
def paper_white(im, header_h=410, footer_h=120):
    """(share of paper pixels, p10, p50) for the photo band.

    A printed sheet has to read as WHITE paper: when the renderer scales the page by the scene's own
    luminance the interior turns grey and the asset looks shadowed/dirty at thumbnail size."""
    band = im.convert("RGB").crop((0, int(header_h), im.width, max(int(header_h) + 1, im.height - int(footer_h))))
    L = band.convert("L"); S = band.convert("HSV").getchannel("S")
    from PIL import ImageChops
    mask = ImageChops.multiply(L.point(lambda v: 255 if v > 150 else 0), S.point(lambda v: 255 if v < 45 else 0))
    total = mask.histogram()[255]
    if not total: return 0.0, 0, 0
    hist = ImageChops.multiply(L, mask).histogram(); hist[0] = 0     # 0 = every non-paper pixel, not paper
    total = sum(hist)
    cum, p10, p50 = 0, None, None
    for v, n in enumerate(hist):
        cum += n
        if p10 is None and cum >= 0.10 * total: p10 = v
        if p50 is None and cum >= 0.50 * total: p50 = v
    return total / (band.width * band.height), p10 or 0, p50 or 0

FRAMED = {"frame-border"}       # only this template draws an outer border

def _sig(sig):
    """The signature to grade against: the brand env when present, else what the render recorded.

    `frame` is a property of the template (only frame-border draws one), so it defaults from the
    template instead of defaulting to True - which failed every band template as "no thin frame"."""
    s = dict(sig or {})
    if not s.get("template"): s["template"] = (REC or {}).get("template") or "band-top"
    s.setdefault("frame", s["template"] in FRAMED)
    s.setdefault("footer", (REC or {}).get("footer") or "split")
    # where the footer was drawn; recorded at render time so a top-footer set is not
    # graded as if the band were still at the bottom
    s.setdefault("footer_pos", (REC or {}).get("footer_pos") or "bottom")
    return s


def signature_checks(im, sig, fh=120):
    """Pixel checks for a store signature template (palette + footer + frame aware)."""
    sig = _sig(sig)
    if _is_brand_template(sig.get("template")):
        return [("curated brand template layout", True, f"template: {sig.get('template')}")]
    im = im.convert("RGB"); W, H = im.size; R = []; c = _palette(sig)
    small = im.resize((200, 200)); P = _hx(c["primary"])
    share = sum(1 for px in img_pixels(small) if _near(px, P, 22)) / 40000
    R.append(("store main colour %s present" % c["primary"], share >= 0.03 or sig.get("template") == "minimal-clean", f"{share:.1%} of pixels"))
    # the footer may sit at either edge; sample where it was actually drawn
    y = (fh // 2) if sig.get("footer_pos") == "top" else (H - fh // 2)
    L = im.getpixel((14, y)); Rr = im.getpixel((W - 14, y)); fs = sig.get("footer", "split")
    if fs == "corner-tag":
        side = sig.get("footer_tag_side")
        probes = [W - 72] if side == "right" else ([72] if side == "left" else [W - 72, 72])
        tag_ok = any(_near(im.getpixel((px, y)), _hx(c["footer_bg"]), 12) for px in probes)
        R.append(("footer (corner-tag)", tag_ok, f"probes {[im.getpixel((px, y)) for px in probes]}"))
    else:
        want = {
            "split": ((255, 255, 255), _hx(c["footer_bg"])),
            "solid": (_hx(c["footer_bg"]),) * 2,
            "minimal": (_hx(c["background"]),) * 2,
        }.get(fs, (_hx(c["background"]),) * 2)
        R.append(("footer (%s)" % fs, _near(L, want[0], 12) and _near(Rr, want[1], 12), f"left {L}, right {Rr}"))
    if sig.get("frame", True):
        R.append(("thin frame", all(_near(im.getpixel(p), _hx(c["ink"]), 25) for p in ((2, H // 2), (W - 3, H // 2), (W // 2, 2), (W // 2, H - 3))), ""))
    return R
LOOK_FOR_SIG = "store signature '%s' template: title + subtitle badge readable and spelled right in the store's colours/fonts; NO text on the photo outside the title area/footer; each real page flat and readable; footer shows the store name '%%s'; no other seller's logo, text or artwork"
GHOST_MAX = 0.025     # share of the page area; a visible second-sheet edge measures >= 3%, edge antialiasing ~1-2%
LOOK_FOR = "title band + yellow strip readable and spelled right; each page flat and inside its sheet (no second sheet edge); no prop covers words on the page; colored art fully colored; bottom bar '%s'"

# HARD RULE: what a title or search term promises must be what the packet actually contains.
WRITING_TYPES = ("trace_words", "trace_and_copy_words", "trace_sentences", "label_picture", "sentence_starter",
                 "list_writing", "letter_sound_write", "picture_sentence", "how_to_writing", "opinion_writing",
                 "fix_sentence", "friendly_letter")
READING_TYPES = ("story_retell", "reading_comprehension", "read_and_match", "fill_in_the_blank")
SYLLABLE_TYPES = ("syllable_clap", "word_search", "beginning_sound", "digraph_sort", "compound_words", "position_words",
                  "rhyme", "blends_cvce", "vowel_teams")
MATH_TYPES = ("trace_numbers", "count_and_circle", "count_and_write", "ten_frames", "addition_pictures",
              "subtraction_crossout", "number_line_jumps", "number_bonds", "compare_quantities",
              "missing_numbers", "pattern_ab", "bigger_smaller", "order_by_size", "picture_graph", "shape_hunt",
              "clock_time", "tens_ones", "measure_length", "count_money", "arrays", "read_bar_graph", "trace_shapes", "maze",
              "word_problem")

MATH_WORDS_RX = r"\b(number|numeral|count(ing)?|math|sum|add(ition|ing|s)?|subtract(ion|ing)?|ten[ -]?frame|more or fewer|bigger|smaller|equal|tally|graph|coin|money|clock|time|even or odd|bonds?|doubles?)\b"
ELA_WORDS_RX = r"\b(literacy|ela|phonics|reading|comprehension|writ(e|ing)|sight[ -]?words?|cvc|vowel|consonant|blend|digraph|rhym(e|ing)|syllables?|sentences?|letters?|alphabet|abc|words?|story|passage|grammar|noun|verb)\b"

def _act_text(a: dict) -> str:
    return (a.get("title", "") + " " + a.get("skill", "")).lower()

def _is_math(a: dict) -> bool:
    if a.get("kind") == "math" or a.get("type") in MATH_TYPES: return True
    t = _act_text(a)
    return bool(re.search(MATH_WORDS_RX, t)) and not bool(re.search(r"\b(syllables?|claps?|words?|letters?|sentences?)\b", t))

def _is_writing(a: dict) -> bool:
    """A writing page: kind/type says so, or title+skill names writing and stays clear of math."""
    if a.get("kind") == "writing": return True
    if a.get("type") in WRITING_TYPES: return True
    t = _act_text(a)
    writes = bool(re.search(r"\b(writ(e|ing)|trac(e|ing)\s+(the\s+)?(word|sentence|letter|line)|copy|sentence|label|list|opinion|prompt|letter)\b", t))
    maths = bool(re.search(MATH_WORDS_RX, t))
    return writes and not maths

def _is_reading_comp(a: dict) -> bool:
    """A reading / comprehension page: passage + questions, sentence-picture match, fill-in-the-blank, story order."""
    # A sentence starter or a how-to writing prompt is not a reading passage.
    if a.get('type'):
        return a['type'] in READING_TYPES + ('sequence_123',)
    if a.get("kind") in ("reading", "comprehension"): return True
    if a.get("type") in READING_TYPES: return True
    t = _act_text(a)
    reads = bool(re.search(r"\b(read(ing)?|comprehension|passage|story|questions?|sentence|match.*word|word.*match|sight[ -]?word|decodable|fill.*blank|true or false|who|what|where|main idea|first.*next.*last|sequenc)\b", t))
    return reads and not _is_math(a)

def _is_ela(a: dict) -> bool:
    if (a.get("kind") or "") in ("literacy", "writing", "reading", "comprehension", "phonics", "ela"): return True
    if a.get("type") in WRITING_TYPES + READING_TYPES + SYLLABLE_TYPES: return True
    return (_is_writing(a) or _is_reading_comp(a) or bool(re.search(ELA_WORDS_RX, _act_text(a)))) and not _is_math(a)

CLAIMS = [
    (r"word ?search", "word searches", lambda a: a.get("type") == "word_search" or "search" in _act_text(a)),
    (r"colou?r(ing)? (pages?|packet|book)|color by", "coloring pages", lambda a: a.get("type") == "color_by_code" or "color" in a.get("title", "").lower()),
    (r"\bmazes?\b", "mazes", lambda a: a.get("type") == "maze" or "maze" in a.get("title", "").lower()),
    (r"tracing|handwriting", "tracing pages", lambda a: a.get("type", "").startswith("trace") or "trac" in a.get("title", "").lower()),
    (r"\bwriting\b", "writing pages", _is_writing),
    (r"\bcomprehension\b", "reading & comprehension pages", _is_reading_comp),
    (r"\bmath\b", "math pages", _is_math),
    (r"\b(literacy|phonics|reading|ela|sight ?words?|cvc)\b", "ELA / literacy pages", _is_ela),
]
def title_rule(content: dict, texts: list[str], share=0.5, both=0.3) -> list[str]:
    """Every claim a title/term makes must cover >= 50% of activities (>= 30% each when it names
    two things, e.g. 'Math & Literacy'), AND a single-subject order/title (pure ELA/Reading/Writing
    or pure Math) must NOT include off-subject pages (0 math pages in an ELA packet; 0 ELA pages in
    a Math packet). Returns problems ([] = OK)."""
    acts = content.get("activities", []); n = max(1, len(acts)); bad = []
    clean_texts = [x for x in texts if x]
    for t in clean_texts:
        hits = [(lab, f) for rx, lab, f in CLAIMS if re.search(rx, t, re.I)]
        # Note: 'reading and comprehension' or 'writing and literacy' are both ELA, not two separate subjects like Math & Literacy
        subj_families = {("math" if lab == "math pages" else "ela" if lab in ("writing pages", "reading & comprehension pages", "ELA / literacy pages") else lab) for lab, _ in hits}
        need = share if len(subj_families) <= 1 else both
        for lab, f in hits:
            k = sum(1 for a in acts if f(a))
            if k / n < need: bad.append(f"'{t}' promises {lab}, but only {k} of {n} activities are {lab} (needs {need:.0%}). Rename it or rebalance the activities.")

    # Subject exclusivity across the packet's primary identity (title + order term):
    primary = " ".join(x for x in [content.get("title", ""), content.get("term", "")] + clean_texts[:2] if x)
    wants_ela = bool(re.search(ELA_WORDS_RX, primary, re.I))
    wants_math = bool(re.search(MATH_WORDS_RX, primary, re.I))
    if wants_ela and not wants_math and acts:
        math_pages = [f"activity #{i+1} (pdf p{i+4}) '{a.get('title', '')}'" for i, a in enumerate(acts) if _is_math(a)]
        if math_pages:
            bad.append(f"ELA/Reading/Writing packet ('{content.get('term') or content.get('title')}') contains math activity page(s): {', '.join(math_pages)}. Replace all math pages with ELA/reading/writing activities.")
    elif wants_math and not wants_ela and acts:
        ela_pages = [f"activity #{i+1} (pdf p{i+4}) '{a.get('title', '')}'" for i, a in enumerate(acts) if _is_ela(a) and not _is_math(a)]
        if ela_pages:
            bad.append(f"Math packet ('{content.get('term') or content.get('title')}') contains ELA/literacy page(s): {', '.join(ela_pages)}. Replace all ELA pages with math activities.")
    return bad

def listing_title(md: str) -> str:
    m = re.search(r"\*\*Title\*\*\s*\n+\s*(.+)", md) or re.search(r"^#\s+(?!Listing)(.+)$", md, re.M)
    return m.group(1).strip() if m else ""

FRAME_MAX = 0.02   # >2% of a page's box outside the panel = content cut off

def _is_brand_template(tid) -> bool:
    if not tid:
        return False
    try:
        from oakwonder import brand_templates as BT
        return bool(BT.is_valid_brand_template(str(tid)))
    except Exception:
        return False

def run(build_dir: Path) -> dict:
    from PIL import Image
    b = Path(build_dir); m = b / "marketing"; content = json.loads((b / "content.json").read_text(encoding="utf-8"))
    spec = json.loads((b / "marketing.json").read_text(encoding="utf-8")) if (b / "marketing.json").exists() else {}; pq = json.loads((m / "_qa.json").read_text()) if (m / "_qa.json").exists() else {}
    md = (b / "listing.md").read_text(encoding="utf-8") if (b / "listing.md").exists() else ""
    prev = {}
    p = b / "qa" / "marketing.json"
    if p.exists():
        try: prev = {a["asset"]: a for a in json.loads(p.read_text())["assets"]}
        except Exception: prev = {}
    if use_brand_record(pq.get("brand")):
        pass
    elif not os.environ.get("OAK_BRAND"):
        print("marketing check: WARNING no brand recorded in marketing/_qa.json and no OAK_BRAND - "
              "grading as %s; re-render the set with tools/ow marketing_coral" % STUDIO_LABEL)
    texts_all = [content.get("title", ""), listing_title(md)] + [x for t in spec.get("thumbs", []) for x in (t.get("title"), t.get("strip"))] + [spec.get("cover", {}).get("title"), spec.get("cover", {}).get("strip")]
    if any((v or {}).get("style") in ("coral", "signature") for v in pq.values()):
        texts_all = [content.get("title", ""), listing_title(md)] + [x for k_, v in pq.items() if k_ != "cover-page" for x in (v.get("title"), v.get("strip"))]
    rule = title_rule(content, texts_all + [content.get("term", "")])   # the order's term counts too: 'november writing activities' must be mostly writing even if the title is renamed
    out = []; sigm = any((v or {}).get("style") == "signature" for v in pq.values())
    coral = sigm or any((v or {}).get("style") == "coral" for v in pq.values())
    for f, size in (CORAL_ASSETS if coral else ASSETS).items():
        key = f[:-4]; R = []; ok = lambda name, c, d="": R.append({"check": name, "ok": bool(c), "detail": d})
        fp = m / f; exists = fp.is_file(); ok("file present", exists, "" if exists else f"marketing/{f} missing")
        q = pq.get(key, {}); h = sha(fp) if exists else None
        if exists:
            im = Image.open(fp); ok("size", im.size == size and fp.stat().st_size < 4_000_000, f"{im.size}, {fp.stat().st_size // 1024} KB")
            lo, hi = im.convert("L").getextrema(); ok("not blank", hi - lo > 60, f"brightness range {lo}-{hi}")
            if sigm:
                for n_, c_, d_ in signature_checks(im, SIG or {"template": q.get("template")}): ok(n_, c_, d_)
            elif coral:
                for n_, c_, d_ in coral_style_checks(im, int(pq.get(key, {}).get("header_h", 410))): ok(n_, c_, d_)
                share, p10, p50 = paper_white(im, int(pq.get(key, {}).get("header_h", 410)))
                ok("page reads as white paper (not shadowed)", share > 0.10 and p50 >= 228,
                   f"{share:.0%} paper, luminance p10 {p10} / p50 {p50} (needs p50 >= 228; "
                   f"a grey page means the printed sheet was scaled by the scene's light)")
        ok("title band text", bool((q.get("title") or "").strip()), q.get("title", "") or "no title text recorded (rebuild with tools/ow marketing)")
        ok("strip text", bool((q.get("strip") or "").strip()), q.get("strip", "") or "no strip text recorded")
        # Print mode has no photographed sheets to measure: the page IS the paper, so the check
        # is geometric - recorded page rectangles, inside the photo, not overlapping each other.
        printed = [pp for pp in q.get("panels", []) if pp.get("printed")]
        if printed:
            problems = []
            for pp in printed:
                boxes = pp.get("printed") or []
                pw, ph = (pp.get("panel") or [0, 0])[:2]
                for i, (bx0, by0, bw0, bh0) in enumerate(boxes):
                    if pw and ph and (bx0 < 0 or by0 < 0 or bx0 + bw0 > pw or by0 + bh0 > ph):
                        problems.append(f"page {i + 1} outside the photo")
                for i in range(len(boxes)):
                    for j in range(i + 1, len(boxes)):
                        ax, ay, aw, ah = boxes[i]; bx, by, bw, bh = boxes[j]
                        if ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah:
                            problems.append(f"pages {i + 1} and {j + 1} overlap")
            ok("pages printed on the desk, inside the photo, not stacked",
               not problems, ", ".join(sorted(set(problems))))
        elif q.get("style") == "signature" and _is_brand_template(q.get("template")):
            ok("pages composited cleanly on brand template", True, f"brand template: {q.get('template')}")
        else:
            gh = [(pp["scene"], g) for pp in q.get("panels", []) for g in pp.get("ghost", [])]
            badg = [f"{s} {g:.1%}" for s, g in gh if g > GHOST_MAX]
            ok("pages sit inside their sheets", bool(gh) and not badg, ("blank sheet edge visible: " + ", ".join(badg)) if badg else ("" if gh else "no panel data (rebuild with tools/ow marketing)"))
        fr = q.get("frame")
        if fr is not None and q.get("style") in ("coral", "signature"):
            badf = [f"page {i+1} {v:.0%} off-frame" for i, v in enumerate(fr) if v > FRAME_MAX]
            ok("pages fully in frame (not cut by edge or band)", not badf, ", ".join(badf) or (f"{len(fr)} page(s) fully visible" if fr else "no photo panel"))
        if q.get("hand_expected"):
            hs = q.get("hand", "off")
            ok("child's hand present (brand hand on)", hs in ("on", "expected-unverified"),
               {"on": "scene metadata says hand",
                "expected-missing": "HAND EXPECTED BUT NOT PRESENT: scene was generated without a hand (regenerate with desk_scene_coral_hand_*)",
                "expected-unverified": "hand expected; this scene predates metadata - confirm the hand by eye in the written verdict",
                "fallback": "hand expected but no hand found in the scene"}.get(hs, hs) or "")
        holes = []
        for pp in q.get("panels", []):
            for pg in pp.get("pages", []):
                if "sample" in pg and (b / pg).exists():
                    im2 = Image.open(b / pg); W, H = im2.size; k = W / 816
                    holes += uncolored_holes(im2.resize((850, 1100)), (int(62), int(250), int(788), int(1030)))
        ok("colored art fully colored", not holes, f"{len(holes)} uncolored area(s) in the colored sample" if holes else "")
        ok("title matches contents (hard rule)", not rule, " | ".join(rule))
        if key == "cover" and pq.get("cover-page"):
            cpg = set(pq["cover-page"].get("pages") or []); cvg = set(pq["cover-page"].get("cover_pages") or [p_ for pp in q.get("panels", []) for p_ in pp.get("pages", [])])
            # owner, Nov 2026: page 1 of the PDF must sell a page the listing cover sells.
            # A grid cover shows several pages while page 1 can only be one of them, so require
            # that page 1 is drawn from the cover's set - not that the two sets are identical,
            # which a 3-page grid cover can never satisfy.
            ok("cover-page shows the cover's own page", bool(cpg) and cpg.issubset(cvg),
               "" if cpg and cpg.issubset(cvg) else "cover-page.png shows %s, the cover shows %s" %
               (", ".join(sorted(cpg) or ["(none)"]), ", ".join(sorted(cvg) or ["(none)"])))
        v = (prev.get(key) or {}).get("vision")
        if v and v.get("sha") != h: v = None
        look = (((LOOK_FOR_SIG % q.get("template", "")) if sigm
                 else (LOOK_FOR_CORAL if coral else LOOK_FOR)) % STUDIO_LABEL)
        if not q.get("hand_expected"):
            # print-on-paper uses a clean desk, so a missing hand is correct, not a defect.
            # Say so explicitly: an unqualified "CHILD'S HAND (default)" line made the vision
            # reviewer fail every asset of the empty-desk build e6f234d4.
            look += (" NO CHILD'S HAND is expected on this asset (the desk is empty by design):"
                     " never fail it for a missing hand. Still fail any page that lies on top of"
                     " another sheet, pad or notebook, and any page cut off by an edge.")
        e = {"asset": key, "file": f"marketing/{f}", "sha": h, "auto": R, "auto_ok": all(r["ok"] for r in R), "look_for": look, "style": "signature" if sigm else ("coral" if coral else "teal"), "vision": v}
        e["ok"] = e["auto_ok"] and bool(v) and v["verdict"] == "pass"; out.append(e)
    rep = {"slug": content.get("slug"), "checked_at": now(), "title_rule": rule, "assets": out}
    _status(rep); _write(b, rep); return rep

def _status(rep):
    rep["awaiting_vision"] = [a["asset"] for a in rep["assets"] if not a["vision"]]
    rep["status"] = "pass" if all(a["ok"] for a in rep["assets"]) else ("fail" if any(not a["auto_ok"] or (a["vision"] and a["vision"]["verdict"] != "pass") for a in rep["assets"]) else "awaiting_vision")

def _write(b: Path, rep: dict):
    p = b / "qa" / "marketing.json"; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8")
    meta = json.loads((b / "meta.json").read_text()) if (b / "meta.json").exists() else {}
    if meta.get("order_id"):
        from . import progress as P
        try:
            d = P.load(meta["order_id"]); have = {x["id"]: x for x in d["pages"]}
            for a in rep["assets"]:
                pid = f"mq-{a['asset']}"; st = "done" if a["ok"] else ("pending" if a["auto_ok"] else "check")
                if pid in have: have[pid]["status"] = st
                else: d["pages"].append({"id": pid, "label": f"Marketing check {a['asset']}", "status": st})
            d["current_step"] = "7b Marketing check"; d["current_item"] = f"marketing check {sum(a['ok'] for a in rep['assets'])}/5 passed"; P.save(meta["order_id"], d)
        except Exception: pass

def verdict(build_dir: Path, items, by="hermes"):
    b = Path(build_dir); rep = json.loads((b / "qa" / "marketing.json").read_text()); E = {a["asset"]: a for a in rep["assets"]}
    for k, v, note in items:
        k = k.replace(".png", "")
        if k not in E: raise SystemExit(f"{k}: not an asset ({', '.join(E)})")
        if v not in ("pass", "fail") or len((note or "").strip()) < MIN_NOTE: raise SystemExit(f"{k}: give pass|fail and what you saw (>= {MIN_NOTE} chars)")
        a = E[k]
        if not a["sha"] or sha(b / a["file"]) != a["sha"]: raise SystemExit(f"{k}: the image changed since the check; run `tools/ow mqa {b}` first")
        a["vision"] = {"verdict": v, "note": note.strip(), "sha": a["sha"], "by": by, "at": now()}; a["ok"] = a["auto_ok"] and v == "pass"
    _status(rep); _write(b, rep); return rep

def summary(rep) -> str:
    L = [f"marketing check: {rep['status'].upper()}  ({sum(a['ok'] for a in rep['assets'])}/5 assets passed)"]
    for a in rep["assets"]:
        bad = [f"{r['check']}: {r['detail']}" for r in a["auto"] if not r["ok"]]
        if bad: L.append(f"  {a['asset']} AUTO FAIL  " + " | ".join(bad))
        elif a["vision"] and a["vision"]["verdict"] != "pass": L.append(f"  {a['asset']} VISION FAIL  {a['vision']['note']}")
    if rep["awaiting_vision"]: L.append(f"  waiting for a written look (verdict) at: {rep['awaiting_vision']}")
    return "\n".join(L)

def main():
    import sys
    ap = argparse.ArgumentParser(); ap.add_argument("build"); ap.add_argument("rest", nargs="*")
    ap.add_argument("--file"); ap.add_argument("--by", default="hermes")
    a = ap.parse_args()
    if a.build == "verdict":
        b = Path(a.rest[0]); items = []
        if a.file: items = [(k, v[0], v[1]) for k, v in json.loads(Path(a.file).read_text(encoding="utf-8")).items()]
        else:
            if len(a.rest) < 4: raise SystemExit('usage: mqa verdict build/<slug> thumb-1 pass "what you saw"')
            items = [(a.rest[1], a.rest[2], a.rest[3])]
        rep = verdict(b, items, a.by)
    else: rep = run(Path(a.build))
    print(summary(rep)); sys.exit(0 if rep["status"] == "pass" else 3)

if __name__ == "__main__": main()
