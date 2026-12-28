"""Shared paths, brand values, fonts and rendering helpers."""
from __future__ import annotations
import atexit, base64, io, json, os, sys, tempfile, threading
from pathlib import Path

ROOT = Path(os.environ.get("OAK_ROOT") or Path(__file__).resolve().parents[2]).resolve()
# OAK_ROOT lets a build run inside a tenant workspace: tools/ and shared/ are
# symlinked there, but products/, orders/ and build/ must resolve to that
# workspace, never back to the owner's tree through the tools symlink.
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path: sys.path.insert(0, str(TOOLS))

from . import brand_profile

# Brand values come from the active profile (OAK_BRAND → workspaces/<id>/brand/
# brand.json, else the Oak & Wonder defaults). Read once at import so every
# module that imports these names gets the same build identity.
BRAND = brand_profile.active()

STUDIO = BRAND["store_name"]
TEAL, YELLOW, INK, WHITE = BRAND["header_color"], BRAND["strip_color"], BRAND["ink_color"], "#FFFFFF"
STRIP_TEXT = BRAND["strip_text_color"]
MATS = {"blue": (184, 206, 232), "lavender": (205, 196, 232), "mint": (190, 222, 214)}
ANSWER = "#D62828"                                    # answer marks on key pages
PAGE_W, PAGE_H = 816, 1056                            # US Letter at 96 px/in (8.5 x 11 in)

def brand() -> dict:
    p = TOOLS / "config" / "brand.json"
    try: return json.loads(p.read_text(encoding="utf-8"))
    except Exception: return {}

def ow_cfg() -> dict:
    return brand().get("oak_wonder", {})

def font_path(name: str) -> Path:
    cands = {"anton": [ROOT / "brand-vault/fonts/Anton-Regular.ttf"],
             "andika": [TOOLS / "fonts/andika-400.woff2", ROOT / "brand-vault/fonts/Andika-Regular.ttf"],
             "andika-bold": [TOOLS / "fonts/andika-700.woff2", ROOT / "brand-vault/fonts/Andika-Bold.ttf"],
             "caveat": [TOOLS / "fonts/caveat-700.woff2"],
             "trace-dotted": [ROOT / "brand-vault/fonts/TeachingPrintDotted.otf"],
             "trace-lined": [ROOT / "brand-vault/fonts/TeachingPrintDottedLined.otf"]}[name]
    for c in cands:
        if c.is_file(): return c
    raise FileNotFoundError(f"Font {name} missing. See brand-vault/fonts/README.md")

def font_css() -> str:
    out = []
    for fam, key, wt in (("Andika", "andika", 400), ("Andika", "andika-bold", 700),
                         ("Caveat", "caveat", 700), ("Anton", "anton", 400),
                         ("TeachingPrintDotted", "trace-dotted", 400),
                         ("TeachingPrintDottedLined", "trace-lined", 400)):
        try: out.append(f"@font-face{{font-family:'{fam}';font-weight:{wt};src:url('{font_path(key).as_uri()}')}}")
        except FileNotFoundError: pass
    return "\n".join(out)

def esc(s: str) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def data_uri(path_or_img, fmt="PNG", q=90) -> str:
    from PIL import Image
    if isinstance(path_or_img, (str, Path)):
        p = Path(path_or_img); mime = "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
        return f"data:{mime};base64," + base64.b64encode(p.read_bytes()).decode()
    b = io.BytesIO(); im = path_or_img
    if fmt == "JPEG": im.convert("RGB").save(b, "JPEG", quality=q); mime = "image/jpeg"
    else: im.save(b, "PNG"); mime = "image/png"
    return f"data:{mime};base64," + base64.b64encode(b.getvalue()).decode()

_CHROMIUM_ARGS = [
    "--disable-dev-shm-usage",
    "--disable-gpu",
    "--disable-extensions",
    "--no-first-run",
    "--disable-background-networking",
]
_BROWSER_LOCAL = threading.local()
_BROWSER_POOL_LOCK = threading.Lock()
_BROWSER_HANDLES: dict[int, tuple] = {}


def img_pixels(im):
    """Return flattened pixel iterable without triggering Pillow 14 getdata deprecation."""
    return im.get_flattened_data() if hasattr(im, "get_flattened_data") else im.getdata()


def _browsers():
    local = ROOT / ".venv" / "ms-playwright"
    if local.is_dir():
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(local))


def _close_thread_browser(tid: int | None = None) -> None:
    if tid is None:
        tid = threading.get_ident()
    with _BROWSER_POOL_LOCK:
        pair = _BROWSER_HANDLES.pop(tid, None)
    if pair:
        pw, browser = pair
        for obj, method in ((browser, "close"), (pw, "stop")):
            if obj is not None:
                try:
                    getattr(obj, method)()
                except Exception:
                    pass
    if tid == threading.get_ident():
        _BROWSER_LOCAL.pw = None
        _BROWSER_LOCAL.browser = None


def close_browser() -> None:
    """Close all pooled Chromium / Playwright instances owned by this process."""
    with _BROWSER_POOL_LOCK:
        items = list(_BROWSER_HANDLES.items())
        _BROWSER_HANDLES.clear()
    for _tid, (pw, browser) in items:
        for obj, method in ((browser, "close"), (pw, "stop")):
            if obj is not None:
                try:
                    getattr(obj, method)()
                except Exception:
                    pass
    _BROWSER_LOCAL.pw = None
    _BROWSER_LOCAL.browser = None


atexit.register(close_browser)


def _get_browser():
    """Return a per-thread pooled Chromium browser instance (lazy-launched)."""
    _browsers()
    browser = getattr(_BROWSER_LOCAL, "browser", None)
    if browser is not None:
        try:
            if browser.is_connected():
                return browser
        except Exception:
            pass
        _close_thread_browser()

    from playwright.sync_api import sync_playwright

    pw = sync_playwright().start()
    try:
        browser = pw.chromium.launch(args=_CHROMIUM_ARGS)
    except Exception:
        try:
            pw.stop()
        except Exception:
            pass
        raise
    _BROWSER_LOCAL.pw = pw
    _BROWSER_LOCAL.browser = browser
    with _BROWSER_POOL_LOCK:
        _BROWSER_HANDLES[threading.get_ident()] = (pw, browser)
    return browser


def html_to_pdf(html: Path, pdf: Path) -> Path:
    """US Letter, zero margins; each page is one 8.5x11in SVG."""
    pdf.parent.mkdir(parents=True, exist_ok=True)
    uri = Path(html).resolve().as_uri()
    last_exc = None
    for _attempt in range(2):
        ctx = None
        try:
            b = _get_browser()
            ctx = b.new_context()
            pg = ctx.new_page()
            pg.goto(uri, wait_until="load", timeout=180000)
            pg.evaluate("() => document.fonts.ready")
            pg.pdf(path=str(pdf), width="8.5in", height="11in", print_background=True,
                   margin={"top": "0", "bottom": "0", "left": "0", "right": "0"}, prefer_css_page_size=True)
            return pdf
        except Exception as exc:
            last_exc = exc
            _close_thread_browser()
        finally:
            if ctx is not None:
                try:
                    ctx.close()
                except Exception:
                    pass
    raise last_exc  # type: ignore[misc]


def html_to_png(html_text: str, png: Path, w: int, h: int) -> Path:
    png.parent.mkdir(parents=True, exist_ok=True)
    tmp_file = tempfile.NamedTemporaryFile(
        "w", dir=str(png.parent), prefix=".render-", suffix=".html", delete=False, encoding="utf-8"
    )
    tmp = Path(tmp_file.name)
    try:
        tmp_file.write(html_text)
        tmp_file.close()
        uri = tmp.resolve().as_uri()
        last_exc = None
        for _attempt in range(2):
            ctx = None
            try:
                b = _get_browser()
                ctx = b.new_context(viewport={"width": w, "height": h})
                pg = ctx.new_page()
                pg.goto(uri, wait_until="load")
                pg.evaluate("() => document.fonts.ready")
                pg.screenshot(path=str(png), clip={"x": 0, "y": 0, "width": w, "height": h})
                return png
            except Exception as exc:
                last_exc = exc
                _close_thread_browser()
            finally:
                if ctx is not None:
                    try:
                        ctx.close()
                    except Exception:
                        pass
        raise last_exc  # type: ignore[misc]
    finally:
        try:
            tmp_file.close()
        except Exception:
            pass
        tmp.unlink(missing_ok=True)


def pdf_pages_to_png(pdf: Path, out_dir: Path, dpi: int = 150, prefix: str = "p", pages: list[int] | None = None) -> list[Path]:
    import pypdfium2 as pdfium
    out_dir.mkdir(parents=True, exist_ok=True)
    doc = pdfium.PdfDocument(str(pdf))
    res = []
    try:
        total = len(doc)
        if pages is None:
            targets = range(1, total + 1)
        else:
            targets = [int(n) for n in pages]
            for n in targets:
                if n < 1 or n > total:
                    raise IndexError(f"PDF page {n} out of range 1..{total}")
        scale = dpi / 72
        for n in targets:
            bm = doc[n - 1].render(scale=scale)
            try:
                im = bm.to_pil()
                f = out_dir / f"{prefix}-{n:02d}.png"
                im.save(f)
                res.append(f)
            finally:
                try:
                    bm.close()
                except Exception:
                    pass
    finally:
        try:
            doc.close()
        except Exception:
            pass
    return res

def noise_l(image_w, image_h, sigma=10, seed=1):
    """Gaussian noise as an "L" image, deterministic.

    Image.effect_noise() draws from a process-global C RNG that random.seed() cannot reach, so two
    renders of the same asset differed by up to 4/255 wherever the grain was blended in. Builds
    could not be reproduced or hash-compared. This produces the same visual grain from a seeded
    numpy generator, so the same inputs always give the same pixels.

    sigma is the Gaussian standard deviation, matching effect_noise's second argument.
    """
    import numpy as np
    from PIL import Image
    rng = np.random.default_rng(seed)
    px = rng.normal(128.0, float(sigma), (int(image_h), int(image_w)))
    return Image.fromarray(np.clip(px, 0, 255).astype("uint8"), "L")


def test_stamp(im, text="TEST PLACEHOLDER - NOT FOR SALE"):
    """Mark an image as a test placeholder (diagonal red text)."""
    from PIL import Image, ImageDraw, ImageFont
    im = im.convert("RGBA"); lay = Image.new("RGBA", im.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    try: f = ImageFont.truetype(str(font_path("anton")), max(14, im.width // 14))
    except Exception: f = ImageFont.load_default()
    d.text((im.width * 0.06, im.height * 0.44), text, fill=(214, 40, 40, 200), font=f)
    return Image.alpha_composite(im, lay.rotate(25, center=(im.width / 2, im.height / 2)))


# ---------------------------------------------------------------- store identity (Phase 1 uniqueness, Dec 2026)
# Two sellers who queue the same term, grade and page count used to get the same blueprint plans and the same
# multi-section pages, because every deterministic seed was built from the term, grade, slug and title only.
# store_identity() names the store a plan or page is made for, so each store gets its own deterministic variant.
import contextlib as _contextlib
import contextvars as _contextvars

_STORE_ID = _contextvars.ContextVar("ow_store_id", default="")


def store_identity(explicit: str | None = None) -> str:
    """The store this plan/page is for: an explicit id, the one set by use_store(), OW_STORE_ID, the tenant
    workspace id in OAK_ROOT (/opt/tpt/workspaces/<id>/project), else "owner"."""
    if explicit:
        return str(explicit)
    cur = _STORE_ID.get()
    if cur:
        return cur
    env = (os.environ.get("OW_STORE_ID") or "").strip()
    if env:
        return env
    roots = []
    if os.environ.get("OAK_ROOT"):
        roots.append(Path(os.environ["OAK_ROOT"]))
    roots.append(ROOT)
    for r in roots:
        try:
            parts = Path(r).resolve().parts
        except OSError:
            continue
        if "workspaces" in parts:
            i = len(parts) - 1 - parts[::-1].index("workspaces")
            if i + 1 < len(parts):
                return parts[i + 1]
    return "owner"


@_contextlib.contextmanager
def use_store(store_id: str | None):
    """Run blueprint planning for one store (the control center plans in its own process, not the tenant root)."""
    token = _STORE_ID.set(str(store_id or ""))
    try:
        yield
    finally:
        _STORE_ID.reset(token)


# ---------------------------------------------------------------- per-store slices (Step 2 uniqueness, Dec 2026)
# Phase 1 mixed the store into the random seeds, but every store still drew from the same full picture pools and word
# banks, so two stores building one niche kept landing on the same pictures and words. Each store now gets its own
# deterministic PRIMARY slice of every pool: the items are ranked by crc32(store | salt | item) and the first ~60%
# are the store's slice. Generators draw from the slice first and fall back to the rest of the pool only when a page
# needs more items than the slice holds. Same store -> same slice, always.
import math as _math
import zlib as _zlib

SLICE_FRACTION = 0.6
SLICE_MIN = 4


def _store_rank(item, salt: str, store: str) -> int:
    return _zlib.crc32(f"{store}|{salt}|{item}".encode())


def store_order(items, salt: str = "pool", store: str | None = None) -> list:
    """The pool in this store's own deterministic order (duplicates removed, first occurrence kept)."""
    sid = store_identity(store)
    uniq = list(dict.fromkeys(items))
    return sorted(uniq, key=lambda x: (_store_rank(x, salt, sid), str(x)))


def store_slice(items, salt: str = "pool", store: str | None = None, fraction: float = SLICE_FRACTION,
               minimum: int = SLICE_MIN) -> tuple[list, list]:
    """(primary slice, rest) of `items` for this store."""
    ordered = store_order(items, salt, store)
    if len(ordered) <= minimum:
        return ordered, []
    n = min(len(ordered), max(minimum, int(_math.ceil(len(ordered) * fraction))))
    return ordered[:n], ordered[n:]


def store_prefer(items, salt: str = "pool", store: str | None = None) -> list:
    """The store's primary slice followed by the rest of the pool."""
    primary, rest = store_slice(items, salt, store)
    return primary + rest


def store_slice_size(items, fraction: float = SLICE_FRACTION, minimum: int = SLICE_MIN) -> int:
    n = len(list(dict.fromkeys(items)))
    if n <= minimum:
        return n
    return min(n, max(minimum, int(_math.ceil(n * fraction))))


class StoreRandom:
    """random.Random proxy: sampling STRINGS (words, picture names) draws from this store's primary slice of the
    population first, and only reaches the rest of the population when the slice is smaller than the sample.
    Numbers, letters and ranges are sampled exactly as before, so grade number limits never change."""

    def __init__(self, rng, salt: str = "words"):
        self._rng = rng
        self._salt = salt

    def __getattr__(self, name):
        return getattr(self._rng, name)

    def sample(self, population, k, **kw):
        try:
            pop = list(population)
        except TypeError:
            return self._rng.sample(population, k, **kw)
        if (not kw and isinstance(k, int) and 0 < k < len(pop) and len(set(map(str, pop))) == len(pop)
                and all(isinstance(x, str) and x and not x.isdigit() and len(x) > 1
                        and " " not in x and "{" not in x for x in pop)):
            # single tokens only (words, picture names). Sentence templates and phrases keep their own rules,
            # e.g. sentence_build accepts 3-6 words and a store slice must not force a 7-word template.:
            pref = store_prefer(pop, self._salt)
            size = store_slice_size(pop)
            primary = pref[:size]
            if len(primary) >= k:
                return self._rng.sample(primary, k)
        return self._rng.sample(population, k, **kw)


_VOICE_ANGLES = [
    ("a cozy family morning at home", ["Mia", "Ben", "Grandma", "Leo"], ["the kitchen", "the living room", "the garden"]),
    ("a busy day at school with friends", ["Nora", "Sam", "Ms. Lee", "Omar"], ["the classroom", "the playground", "the school library"]),
    ("an outdoor adventure with a pet", ["Lily", "Max", "Theo", "Ruby"], ["the park", "the pond", "the backyard"]),
    ("helping and sharing in the neighborhood", ["Zoe", "Eli", "Mr. Kim", "Ana"], ["the corner shop", "the neighbor's yard", "the town square"]),
    ("a curious child discovering how things work", ["Ivy", "Finn", "Dad", "Jade"], ["the workshop", "the farm", "the museum"]),
    ("a weekend trip with family", ["Ava", "Noah", "Grandpa", "Lila"], ["the lake", "the campsite", "the train station"]),
]


def store_voice(store: str | None = None) -> dict:
    """This store's deterministic story angle, character names and settings (for draft prompts)."""
    sid = store_identity(store)
    angle, names, places = _VOICE_ANGLES[_zlib.crc32(f"voice|{sid}".encode()) % len(_VOICE_ANGLES)]
    names = store_order(names, "voice-names", sid)
    places = store_order(places, "voice-places", sid)
    return {"store": sid, "angle": angle, "names": names, "settings": places}
