"""Persistent theme sets made at build time (msautotheme) and the prohibited-holiday blocklist.

A theme set is one JSON file, shared/themes/<key>.json, in the same shape as the built-in tables:

  mstheme       PICTURES, NAMES, SIDE_ICON, LABEL, HEADER_DECOR and a detection rule in _RX
  msthemetext   WORDS, SENTENCES, FILLS, WRITING, LISTS, CODES
  mswords       STEPS, HOWTO            mspassages  PASSAGES, FALSES, SENSITIVE        msengine  THEME_MOSAIC

Each of those modules calls merge(__name__, globals()) as its last line, so a saved theme is loaded exactly like a built-in
one in every process; register() adds a theme made in THIS process to the modules already imported. A built-in key is
never overwritten, a disabled or blocked theme is never loaded, and nothing here may raise into a build.

The owner prohibits products for some holidays (BLOCKLIST). A niche that names one never gets a theme (mstheme.detect
returns "everyday"), never makes pictures, and the blueprint / batch steps refuse it.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# Owner rule (Dec 2026): never create themes or products for these holidays. Patterns run on norm(text):
# lower case, apostrophes and dots removed, every other non-letter a space ("St. Patrick's Day" -> "st patricks day").
BLOCKLIST: list[tuple[str, str]] = [
    ("Valentine's Day", r"\bval[ae]nt[iy]n(?:es?|s)?\b|\bval day\b"),
]
_BLOCK_RX = [(name, re.compile(rx)) for name, rx in BLOCKLIST]


def norm(text: str) -> str:
    t = str(text or "").lower().replace("\u2019", "").replace("'", "").replace(".", "")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", t)).strip()


def blocked(*texts: str) -> str | None:
    """The prohibited holiday a text names ("St. Patrick's Day"), else None."""
    t = norm(" ".join(str(x or "") for x in texts))
    for name, rx in _BLOCK_RX:
        if rx.search(t):
            return name
    return None


def theme_dir() -> Path:
    return Path(os.environ.get("OW_THEME_DIR") or (ROOT / "shared" / "themes"))


# ---------------------------------------------------------------- loading
_THEMES: dict[str, dict] | None = None
_BUILTIN: dict[str, set] = {}          # per table: the keys a module defined itself (never overwritten / removed)


def _usable(d: dict) -> bool:
    key = str(d.get("key") or "")
    return bool(re.fullmatch(r"[a-z][a-z0-9_]{2,40}", key)) and not d.get("disabled") \
        and not blocked(key.replace("_", " "), d.get("label", ""), " ".join(d.get("match") or []))


def themes() -> dict[str, dict]:
    """{key: theme dict} of every usable saved theme (read once per process; register() adds new ones)."""
    global _THEMES
    if _THEMES is None:
        found: dict[str, dict] = {}
        try:
            for p in sorted(theme_dir().glob("*.json")):
                if p.name.startswith("_"):
                    continue
                try:
                    d = json.loads(p.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if isinstance(d, dict) and _usable(d):
                    found[d["key"]] = d
        except OSError:
            pass
        _THEMES = found
    return _THEMES


def reload() -> None:
    """Forget the cache (tests, or after another process saved a theme) and re-merge into imported modules."""
    global _THEMES
    for k in list((_THEMES or {}).keys()):
        _remove_everywhere(k)
    _THEMES = None
    for k, d in themes().items():
        _apply_everywhere(d)


def match_regex(d: dict) -> str:
    phrases = [norm(p) for p in (d.get("match") or []) if norm(p)]
    return "|".join(r"\b" + r"\s".join(re.escape(w) for w in p.split()) + r"s?\b" for p in phrases)


# ---------------------------------------------------------------- merging into the module tables
def _tables(short: str, g: dict, d: dict) -> list[tuple[dict, object]]:
    """(table, value) pairs this theme adds to module 'short'."""
    k = d["key"]
    if short == "mstheme":
        return [(g["PICTURES"], list(d["pictures"])), (g["SIDE_ICON"], d["side_icon"]), (g["LABEL"], d["label"]),
                (g["HEADER_DECOR"], dict(d["header_decor"]))]
    if short == "msthemetext":
        return [(g["WORDS"], {b: list(v) for b, v in d["words"].items()}),
                (g["SENTENCES"], {b: list(v) for b, v in d["sentences"].items()}),
                (g["FILLS"], [(s, a, list(alts)) for s, a, alts in d["fills"]]),
                (g["WRITING"], {t: [(x[0], list(x[1]) if x[1] is not None else None) for x in v] for t, v in d["writing"].items()}),
                (g["LISTS"], list(d["lists"])),
                (g["CODES"], {b: list(v) for b, v in d["codes"].items()})]
    if short == "mswords":
        return [(g["STEPS"], [list(s) for s in d["steps"]]), (g["HOWTO"], list(d["howto"]))]
    if short == "mspassages":
        ps = json.loads(json.dumps(d["passages"]))
        for lv, f in (d.get("falses") or {}).items():          # mspassages keeps each level's false sentences on the passage too
            if lv in ps:
                ps[lv]["false"] = list(f)
        return [(g["PASSAGES"], ps), (g["FALSES"], json.loads(json.dumps(d["falses"])))]
    if short == "msengine":
        return [(g["THEME_MOSAIC"], d["mosaic"])]
    return []


_MODULES = ("mstheme", "msthemetext", "mswords", "mspassages", "msengine")
_GLOBALS: dict[str, dict] = {}


def _apply(short: str, g: dict, d: dict) -> None:
    k = d["key"]
    pairs = _tables(short, g, d)
    if any(k in _BUILTIN.get(f"{short}.{id(t)}", ()) for t, _ in pairs):
        return                                                 # a built-in theme of that key wins, untouched
    for t, v in pairs:
        t[k] = v
    if short == "mstheme":
        for pic, word in (d.get("names") or {}).items():
            g["NAMES"].setdefault(pic, word)
        rx = match_regex(d)
        rules = [r for r in g["_RX"] if r[0] != k]
        if rx:
            at = next((i for i, r in enumerate(rules) if r[0] == "christmas"), len(rules))   # after the named holidays,
            rules.insert(at, (k, rx))                                                         # before the season rules
        g["_RX"][:] = rules
    elif short == "mspassages" and d.get("sensitive"):
        g["SENSITIVE"].add(k)


def _remove(short: str, g: dict, k: str) -> None:
    if short not in _MODULES:
        return
    names = {"mstheme": ("PICTURES", "SIDE_ICON", "LABEL", "HEADER_DECOR"),
             "msthemetext": ("WORDS", "SENTENCES", "FILLS", "WRITING", "LISTS", "CODES"),
             "mswords": ("STEPS", "HOWTO"), "mspassages": ("PASSAGES", "FALSES"), "msengine": ("THEME_MOSAIC",)}[short]
    for n in names:
        t = g.get(n)
        if isinstance(t, dict) and k in t and k not in _BUILTIN.get(f"{short}.{id(t)}", ()):
            t.pop(k, None)
    if short == "mstheme":
        g["_RX"][:] = [r for r in g["_RX"] if r[0] != k or k in _BUILTIN.get("mstheme._RX", ())]
    if short == "mspassages" and k not in _BUILTIN.get("mspassages.SENSITIVE", ()):
        g["SENSITIVE"].discard(k)


def merge(module_name: str, g: dict) -> None:
    """Called as the last line of each theme-table module. Never raises."""
    short = module_name.rsplit(".", 1)[-1]
    if short not in _MODULES:
        return
    try:
        _GLOBALS[short] = g
        for n, t in g.items():
            if n.isupper() and isinstance(t, dict):
                _BUILTIN[f"{short}.{id(t)}"] = set(t.keys())
        if short == "mstheme":
            _BUILTIN["mstheme._RX"] = {r[0] for r in g["_RX"]}
        if short == "mspassages":
            _BUILTIN["mspassages.SENSITIVE"] = set(g["SENSITIVE"])
        for d in themes().values():
            try:
                _apply(short, g, d)
            except Exception as e:  # noqa: BLE001 - one bad file never breaks the import
                print(f"themestore: theme {d.get('key')} not loaded into {short}: {e}", file=sys.stderr)
    except Exception as e:  # noqa: BLE001
        print(f"themestore: merge into {short} failed: {e}", file=sys.stderr)


def _apply_everywhere(d: dict) -> None:
    for short, g in list(_GLOBALS.items()):
        _apply(short, g, d)
    try:
        msplan = sys.modules.get(_GLOBALS.get("mstheme", {}).get("__package__", "oakwonder") + ".msplan")
        if msplan is not None:
            msplan._GENERIC_ART = None                        # recomputed with the new theme's pictures
    except Exception:  # noqa: BLE001
        pass


def _remove_everywhere(k: str) -> None:
    for short, g in list(_GLOBALS.items()):
        _remove(short, g, k)


def is_builtin(key: str) -> bool:
    g = _GLOBALS.get("mstheme")
    return bool(g) and key in _BUILTIN.get(f"mstheme.{id(g['PICTURES'])}", set())


def register(d: dict, save: bool = True) -> Path | None:
    """Add a checked theme to every imported module (and save it). Returns the file written."""
    if not _usable(d) or is_builtin(d["key"]):
        raise ValueError(f"theme '{d.get('key')}' cannot be registered (blocked, disabled, built-in or a bad key)")
    path = None
    if save:
        path = theme_dir() / f"{d['key']}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    themes()[d["key"]] = d
    _apply_everywhere(d)
    return path


def unregister(key: str) -> None:
    """Take a theme out of this process (a dry run that failed). The file, if any, is left alone."""
    if _THEMES is not None:
        _THEMES.pop(key, None)
    _remove_everywhere(key)


def disable(key: str, why: str) -> None:
    """A saved theme that broke a build: mark the file disabled (kept for review) and unload it."""
    unregister(key)
    p = theme_dir() / f"{key}.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        d["disabled"] = True
        d["disabled_why"] = str(why)[:500]
        d["disabled_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        p.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    except (OSError, ValueError):
        pass


@contextlib.contextmanager
def lock(key: str, timeout: float = 3600.0):
    """One process at a time makes a given theme (two queued builds of the same niche never pay twice).
    Yields True when the lock is held, False when it could not be taken within timeout."""
    import fcntl
    d = theme_dir() / ".locks"
    d.mkdir(parents=True, exist_ok=True)
    f = open(d / f"{re.sub(r'[^a-z0-9_]', '_', key)}.lock", "a+")
    got = False
    try:
        end = time.time() + timeout
        while True:
            try:
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                got = True
                break
            except BlockingIOError:
                if time.time() >= end:
                    break
                time.sleep(2)
        yield got
    finally:
        if got:
            try:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
        f.close()


def saved(key: str) -> dict | None:
    """The theme file on disk right now (another process may have written it since this one started)."""
    try:
        d = json.loads((theme_dir() / f"{key}.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None
