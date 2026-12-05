"""Import a public TpT store's look from its storefront URL.

Fetches the public store page, picks up to N product thumbnails that represent
what the store actually ships, and hands them to the existing reference pipeline.

Nothing is copied: the thumbnails are only ever read by style_extract, which
derives colours, a font category and a layout template. Logos, banners and
artwork are deliberately not used — a store banner is a marketing image, not a
product look, and the brief is to match how the store's *products* read.

Owner-only by construction: the caller is the admin style route, which is behind
admin_guard(). This module does no auth of its own.
"""
from __future__ import annotations

import io
import re
import urllib.error
import urllib.parse
import urllib.request

from PIL import Image

STORE_HOSTS = ("teacherspayteachers.com", "www.teacherspayteachers.com")
CDN_HOST = "ecdn.teacherspayteachers.com"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36")
MAX_HTML = 8 * 1024 * 1024
MAX_IMAGE = 10 * 1024 * 1024
MIN_SIDE = 300
TIMEOUT = 25
MAX_THUMBS = 5

# a store url looks like https://www.teacherspayteachers.com/store/<slug>
_STORE_RX = re.compile(r"/store/([A-Za-z0-9][A-Za-z0-9\-_]{1,80})")
# product thumbnail, original size, one per product id
_THUMB_RX = re.compile(
    r"https://ecdn\.teacherspayteachers\.com/thumbitem/[^\"'\s<>]+?/"
    r"original-(\d+)-\d+\.(?:jpg|jpeg|png|webp)", re.I)


class StoreImportError(Exception):
    """A refusal or a failed fetch, with a message safe to show the operator."""


def parse_store_url(url: str) -> tuple[str, str]:
    """(store_url, slug) for a public TpT storefront. Anything else is refused.

    The allowlist is checked on the parsed host, not on a substring, so
    `teacherspayteachers.com.evil.tld` never passes.
    """
    raw = (url or "").strip()
    if not raw:
        raise StoreImportError("Paste a TpT store URL.")
    if "://" not in raw:
        raw = "https://" + raw
    p = urllib.parse.urlparse(raw)
    if p.scheme != "https":
        raise StoreImportError("Only https:// TpT store URLs are accepted.")
    host = (p.hostname or "").lower()
    if host not in STORE_HOSTS:
        raise StoreImportError("That is not a teacherspayteachers.com store URL.")
    m = _STORE_RX.search(p.path or "")
    if not m:
        raise StoreImportError("That URL has no /store/<name> part.")
    slug = m.group(1)
    return "https://www.teacherspayteachers.com/store/%s" % slug, slug


def _get(url: str, limit: int) -> bytes:
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,image/avif,image/webp,image/*",
        "Accept-Language": "en-US,en;q=0.9",
    })
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            if r.status != 200:
                raise StoreImportError("The store page answered HTTP %s." % r.status)
            data = r.read(limit + 1)
    except urllib.error.HTTPError as e:
        raise StoreImportError("The store page answered HTTP %s." % e.code)
    except urllib.error.URLError as e:
        raise StoreImportError("Could not reach TpT: %s" % (getattr(e, "reason", e),))
    except OSError as e:
        raise StoreImportError("Could not reach TpT: %s" % (e,))
    if len(data) > limit:
        raise StoreImportError("That response was too large to read.")
    return data


def thumb_urls(html: str, limit: int = MAX_THUMBS) -> list[str]:
    """One original-size thumbnail per product, in page order (newest first).

    Deduped by product id: a store page repeats the same product in several
    blocks, and five crops of one product describe one product, not a look.
    """
    out, seen = [], set()
    for m in _THUMB_RX.finditer(html or ""):
        pid = m.group(1)
        if pid in seen:
            continue
        seen.add(pid)
        out.append(m.group(0))
        if len(out) >= limit:
            break
    return out


def _clean_image(raw: bytes) -> bytes:
    """Decode, validate and re-encode. The stored file is ours, so nothing
    embedded (EXIF, ICC, trailing payload) survives."""
    try:
        im = Image.open(io.BytesIO(raw))
        im.load()
    except Exception:
        raise StoreImportError("A thumbnail could not be read.")
    w, h = im.size
    if min(w, h) < MIN_SIDE:
        raise StoreImportError("A thumbnail was smaller than %d px." % MIN_SIDE)
    buf = io.BytesIO()
    im.convert("RGBA" if "A" in im.getbands() else "RGB").save(buf, "PNG")
    return buf.getvalue()


def fetch_store(url: str, limit: int = MAX_THUMBS) -> dict:
    """Fetch a storefront and return validated PNG blobs for its product thumbs.

    Returns {"store_url", "slug", "thumbs": [png bytes], "skipped": [reasons]}.
    Raises StoreImportError when nothing usable came back — a partial success
    with fewer than `limit` images is fine, zero is not.
    """
    store_url, slug = parse_store_url(url)
    html = _get(store_url, MAX_HTML).decode("utf-8", "replace")
    urls = thumb_urls(html, limit)
    if not urls:
        raise StoreImportError("No product thumbnails found on that store page.")
    thumbs, skipped = [], []
    for u in urls:
        host = (urllib.parse.urlparse(u).hostname or "").lower()
        if host != CDN_HOST:
            skipped.append("unexpected image host")
            continue
        try:
            thumbs.append(_clean_image(_get(u, MAX_IMAGE)))
        except StoreImportError as e:
            skipped.append(str(e))
    if not thumbs:
        raise StoreImportError("Every thumbnail on that page was unusable.")
    return {"store_url": store_url, "slug": slug, "thumbs": thumbs, "skipped": skipped}
