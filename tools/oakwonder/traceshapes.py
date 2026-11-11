"""Primary-print tracing strokes.

Each letter is the path a child writes: one pen line per stroke, not the
outline of a print font and not a thinned bitmap. Coordinates are em units,
baseline y=0, y grows downward.
"""
from __future__ import annotations

import math

_XH = -0.50
_CAP = -0.74
_BASE = 0.02
_DESC = 0.26


def _line(x1, y1, x2, y2):
    return [(x1, y1), (x2, y2)]


def _arc(cx, cy, r, a0, a1, n=28):
    pts = []
    for i in range(n + 1):
        t = math.radians(a0 + (a1 - a0) * i / n)
        pts.append((cx + r * math.cos(t), cy + r * math.sin(t)))
    return pts


def _d(pts) -> str:
    x0, y0 = pts[0]
    d = f"M{x0:.3f} {y0:.3f}"
    for x, y in pts[1:]:
        d += f"L{x:.3f} {y:.3f}"
    return d


def _strokes(*parts) -> tuple[str, ...]:
    return tuple(_d(p) for p in parts if p)


# bowls sit between the baseline and the x-height
def _bowl(cx=0.30, cy=-0.24, r=0.22, a0=0, a1=360):
    return _arc(cx, cy, r, a0, a1)


_LOWER = {
    "a": (0.62, _strokes(_arc(0.28, -0.24, 0.20, 40, 400), _line(0.48, _XH, 0.48, _BASE))),
    "b": (0.62, _strokes(_line(0.12, _CAP, 0.12, _BASE), _arc(0.34, -0.24, 0.20, 180, 540))),
    "c": (0.56, _strokes(_arc(0.32, -0.24, 0.20, 50, 310))),
    "d": (0.62, _strokes(_arc(0.28, -0.24, 0.20, 140, 500), _line(0.48, _CAP, 0.48, _BASE))),
    "e": (0.56, _strokes(_line(0.12, -0.24, 0.50, -0.24), _arc(0.30, -0.24, 0.20, 0, 320))),
    "f": (0.50, _strokes(_line(0.20, -0.62, 0.20, _BASE), _arc(0.36, -0.62, 0.16, 180, 20), _line(0.06, -0.34, 0.42, -0.34))),
    "g": (0.62, _strokes(_arc(0.28, -0.24, 0.20, 0, 360), _line(0.48, -0.24, 0.48, 0.16), _arc(0.32, 0.16, 0.16, 0, 140))),
    "h": (0.62, _strokes(_line(0.12, _CAP, 0.12, _BASE), _arc(0.34, -0.28, 0.20, 180, 360), _line(0.54, -0.28, 0.54, _BASE))),
    "i": (0.30, _strokes(_line(0.14, _XH, 0.14, _BASE), [(0.14, -0.66)])),
    "j": (0.36, _strokes(_arc(0.14, 0.06, 0.20, -10, 90), [(0.22, -0.66)])),
    "k": (0.58, _strokes(_line(0.12, _CAP, 0.12, _BASE), _line(0.46, _XH, 0.14, -0.22), _line(0.24, -0.32, 0.50, _BASE))),
    "l": (0.30, _strokes(_line(0.14, _CAP, 0.14, _BASE))),
    "m": (0.90, _strokes(
        _line(0.10, _XH, 0.10, _BASE),
        _arc(0.30, -0.26, 0.18, 180, 360), _line(0.48, -0.26, 0.48, _BASE),
        _arc(0.66, -0.26, 0.18, 180, 360), _line(0.84, -0.26, 0.84, _BASE),
    )),
    "n": (0.62, _strokes(_line(0.12, _XH, 0.12, _BASE), _arc(0.34, -0.26, 0.20, 180, 360), _line(0.54, -0.26, 0.54, _BASE))),
    "o": (0.58, _strokes(_arc(0.28, -0.24, 0.22, 0, 360))),
    "p": (0.62, _strokes(_line(0.12, _XH, 0.12, _DESC), _arc(0.34, -0.24, 0.20, 180, 540))),
    "q": (0.62, _strokes(_arc(0.28, -0.24, 0.20, 0, 360), _line(0.48, _XH, 0.48, _DESC), _line(0.48, _DESC, 0.36, 0.14))),
    "r": (0.46, _strokes(_line(0.12, _XH, 0.12, _BASE), _arc(0.30, -0.36, 0.16, 180, 300))),
    "s": (0.52, _strokes(_arc(0.30, -0.36, 0.14, 40, 260), _arc(0.26, -0.12, 0.14, 220, 440))),
    "t": (0.42, _strokes(_line(0.16, -0.62, 0.16, _BASE), _line(0.04, -0.36, 0.36, -0.36))),
    "u": (0.62, _strokes(_line(0.12, _XH, 0.12, -0.22), _arc(0.32, -0.22, 0.20, 180, 360), _line(0.52, -0.22, 0.52, _BASE))),
    "v": (0.56, _strokes(_line(0.06, _XH, 0.28, _BASE), _line(0.28, _BASE, 0.50, _XH))),
    "w": (0.80, _strokes(_line(0.04, _XH, 0.18, _BASE), _line(0.18, _BASE, 0.36, _XH), _line(0.36, _XH, 0.54, _BASE), _line(0.54, _BASE, 0.72, _XH))),
    "x": (0.56, _strokes(_line(0.08, _XH, 0.46, _BASE), _line(0.46, _XH, 0.08, _BASE))),
    "y": (0.56, _strokes(_line(0.08, _XH, 0.28, -0.08), _line(0.48, _XH, 0.16, _DESC))),
    "z": (0.54, _strokes(_line(0.08, _XH, 0.46, _XH), _line(0.46, _XH, 0.08, _BASE), _line(0.08, _BASE, 0.46, _BASE))),
}

_UPPER = {
    "A": (0.66, _strokes(_line(0.06, _BASE, 0.32, _CAP), _line(0.32, _CAP, 0.58, _BASE), _line(0.16, -0.28, 0.48, -0.28))),
    "B": (0.60, _strokes(_line(0.10, _CAP, 0.10, _BASE), _arc(0.28, -0.56, 0.16, -90, 90), _arc(0.28, -0.20, 0.18, -90, 90))),
    "C": (0.62, _strokes(_arc(0.34, -0.36, 0.28, 50, 310))),
    "D": (0.64, _strokes(_line(0.10, _CAP, 0.10, _BASE), _arc(0.22, -0.36, 0.32, -90, 90))),
    "E": (0.56, _strokes(_line(0.10, _CAP, 0.10, _BASE), _line(0.10, _CAP, 0.48, _CAP), _line(0.10, -0.36, 0.40, -0.36), _line(0.10, _BASE, 0.48, _BASE))),
    "F": (0.52, _strokes(_line(0.10, _CAP, 0.10, _BASE), _line(0.10, _CAP, 0.46, _CAP), _line(0.10, -0.36, 0.38, -0.36))),
    "G": (0.64, _strokes(_arc(0.34, -0.36, 0.28, 40, 320), _line(0.48, -0.20, 0.34, -0.20))),
    "H": (0.64, _strokes(_line(0.10, _CAP, 0.10, _BASE), _line(0.52, _CAP, 0.52, _BASE), _line(0.10, -0.36, 0.52, -0.36))),
    "I": (0.36, _strokes(_line(0.08, _CAP, 0.28, _CAP), _line(0.18, _CAP, 0.18, _BASE), _line(0.08, _BASE, 0.28, _BASE))),
    "J": (0.52, _strokes(_line(0.14, _CAP, 0.42, _CAP), _line(0.34, _CAP, 0.34, -0.12), _arc(0.20, -0.12, 0.14, 0, 160))),
    "K": (0.62, _strokes(_line(0.10, _CAP, 0.10, _BASE), _line(0.50, _CAP, 0.12, -0.32), _line(0.26, -0.40, 0.52, _BASE))),
    "L": (0.52, _strokes(_line(0.10, _CAP, 0.10, _BASE), _line(0.10, _BASE, 0.46, _BASE))),
    "M": (0.78, _strokes(_line(0.06, _BASE, 0.06, _CAP), _line(0.06, _CAP, 0.38, -0.08), _line(0.38, -0.08, 0.70, _CAP), _line(0.70, _CAP, 0.70, _BASE))),
    "N": (0.66, _strokes(_line(0.08, _BASE, 0.08, _CAP), _line(0.08, _CAP, 0.54, _BASE), _line(0.54, _BASE, 0.54, _CAP))),
    "O": (0.66, _strokes(_arc(0.32, -0.36, 0.28, 0, 360))),
    "P": (0.58, _strokes(_line(0.10, _CAP, 0.10, _BASE), _arc(0.26, -0.54, 0.18, -90, 90))),
    "Q": (0.66, _strokes(_arc(0.32, -0.36, 0.28, 0, 360), _line(0.38, -0.16, 0.54, _BASE))),
    "R": (0.62, _strokes(_line(0.10, _CAP, 0.10, _BASE), _arc(0.26, -0.54, 0.18, -90, 90), _line(0.28, -0.36, 0.52, _BASE))),
    "S": (0.58, _strokes(_arc(0.32, -0.54, 0.18, 40, 280), _arc(0.28, -0.18, 0.18, 220, 460))),
    "T": (0.58, _strokes(_line(0.06, _CAP, 0.52, _CAP), _line(0.29, _CAP, 0.29, _BASE))),
    "U": (0.64, _strokes(_line(0.10, _CAP, 0.10, -0.22), _arc(0.32, -0.22, 0.22, 180, 360), _line(0.54, -0.22, 0.54, _CAP))),
    "V": (0.62, _strokes(_line(0.06, _CAP, 0.30, _BASE), _line(0.30, _BASE, 0.54, _CAP))),
    "W": (0.84, _strokes(_line(0.04, _CAP, 0.18, _BASE), _line(0.18, _BASE, 0.40, _CAP), _line(0.40, _CAP, 0.58, _BASE), _line(0.58, _BASE, 0.76, _CAP))),
    "X": (0.62, _strokes(_line(0.08, _CAP, 0.52, _BASE), _line(0.52, _CAP, 0.08, _BASE))),
    "Y": (0.62, _strokes(_line(0.06, _CAP, 0.30, -0.32), _line(0.54, _CAP, 0.30, -0.32), _line(0.30, -0.32, 0.30, _BASE))),
    "Z": (0.58, _strokes(_line(0.08, _CAP, 0.50, _CAP), _line(0.50, _CAP, 0.08, _BASE), _line(0.08, _BASE, 0.50, _BASE))),
}

_DIGIT = {
    "0": (0.58, _strokes(_arc(0.28, -0.36, 0.22, 0, 360))),
    "1": (0.40, _strokes(_line(0.10, -0.56, 0.24, _CAP), _line(0.24, _CAP, 0.24, _BASE), _line(0.10, _BASE, 0.38, _BASE))),
    "2": (0.56, _strokes(_arc(0.28, -0.54, 0.18, 160, -20), _line(0.46, -0.48, 0.08, _BASE), _line(0.08, _BASE, 0.48, _BASE))),
    "3": (0.56, _strokes(_arc(0.26, -0.54, 0.16, 200, 40), _arc(0.26, -0.18, 0.16, -40, 200))),
    "4": (0.56, _strokes(_line(0.36, _CAP, 0.08, -0.28), _line(0.08, -0.28, 0.48, -0.28), _line(0.36, _CAP, 0.36, _BASE))),
    "5": (0.56, _strokes(_line(0.44, _CAP, 0.12, _CAP), _line(0.12, _CAP, 0.12, -0.36), _arc(0.28, -0.20, 0.18, 180, 450))),
    "6": (0.56, _strokes(_arc(0.30, -0.46, 0.16, 200, 80), _arc(0.28, -0.18, 0.16, 0, 360))),
    "7": (0.54, _strokes(_line(0.08, _CAP, 0.46, _CAP), _line(0.46, _CAP, 0.18, _BASE))),
    "8": (0.56, _strokes(_arc(0.28, -0.54, 0.16, 0, 360), _arc(0.28, -0.18, 0.18, 0, 360))),
    "9": (0.56, _strokes(_arc(0.28, -0.52, 0.16, 0, 360), _line(0.44, -0.52, 0.44, -0.16), _arc(0.30, -0.16, 0.14, -90, 80))),
}

_PUNCT = {
    ".": (0.28, _strokes([(0.10, -0.06)])),
    ",": (0.28, _strokes(_arc(0.12, 0.02, 0.08, -40, 120))),
    "'": (0.22, _strokes(_line(0.10, -0.70, 0.08, -0.56))),
    "?": (0.50, _strokes(_arc(0.26, -0.56, 0.16, 200, 40), _line(0.30, -0.40, 0.22, -0.22), [(0.22, -0.08)])),
    "!": (0.28, _strokes(_line(0.12, _CAP, 0.12, -0.22), [(0.12, -0.06)])),
    " ": (0.28, ()),
}


def stroke_glyph(ch: str):
    """(advance em, path strings) or None if this character has no stroke."""
    table = _LOWER if ch.islower() else _UPPER if ch.isupper() else _DIGIT if ch.isdigit() else _PUNCT
    hit = table.get(ch)
    if hit is None and ch in _PUNCT:
        hit = _PUNCT[ch]
    return hit
