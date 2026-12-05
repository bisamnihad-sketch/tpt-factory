"""No answer text may be drawn at a size chosen by habit.

Rule: every red mark that carries text sits on a line or inside a box, so its size must come from
that container (``fit_size``), never from a fixed ``int(min(...))`` picked while looking at one
short sample. A 44px "pan" fits its blank; a 44px "Story Character" runs off both ends and into the
word after it - that shipped once and the owner caught it.

The guard is structural: it walks packet.py, finds every ``A(...)`` call whose text argument is a
value pulled out of the activity data (subscript/attribute, i.e. variable-length), and fails when
that call does not size the text through ``fit_size``. Adding a new answer draw with a hard-coded
size therefore fails here instead of in a customer's PDF.
"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

import _support  # noqa: F401

from oakwonder import packet as PK

SRC = Path(PK.__file__)


def _drawn_text_calls(tree):
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        name = getattr(fn, "id", None) or getattr(fn, "attr", None)
        if name not in ("A", "AT"):
            continue
        if len(node.args) < 4:
            continue
        text, size = node.args[2], node.args[3]
        yield node, text, size


def _is_variable_text(node):
    """Text read out of the activity/answer data rather than a literal glyph or a digit."""
    if isinstance(node, ast.Subscript):
        return True
    if isinstance(node, ast.Name) and node.id in ("ans", "word", "txt", "label", "s"):
        return True
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "str":
        inner = node.args[0] if node.args else None
        return isinstance(inner, (ast.Subscript, ast.Attribute))
    return False


def _uses_fit_size(node):
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "fit_size")


class EveryVariableLengthAnswerIsFitted(unittest.TestCase):
    def test_no_hard_coded_size_on_drawn_answer_text(self):
        tree = ast.parse(SRC.read_text())
        offenders = []
        for node, text, size in _drawn_text_calls(tree):
            if _is_variable_text(text) and not _uses_fit_size(size):
                src = ast.get_source_segment(SRC.read_text(), node) or ""
                offenders.append(f"line {node.lineno}: {src.splitlines()[0][:90]}")
        self.assertEqual(offenders, [],
                         "answer text drawn at a fixed size (use fit_size(text, container_width, base)):\n"
                         + "\n".join(offenders))

    def test_fit_size_keeps_text_inside_the_container(self):
        """Measured with the renderer's own glyph widths, not an estimate."""
        for text, width in (("pan", 160), ("Story Character", 160), ("gingerbread", 264),
                            ("Kitchen Tool", 88), ("g", 52)):
            size = PK.fit_size(text, width, 44)
            need = PK._tw(text, size)
            self.assertLessEqual(need, width + 1, f"{text!r} at {size}px needs {need:.0f}px of {width}px")

    def test_fit_size_never_returns_a_stub(self):
        self.assertGreaterEqual(PK.fit_size("a very long answer indeed", 88, 44), 12)

    def test_narrow_blanks_get_the_floor_not_a_collapse(self):
        """A 52px letter blank keeps a legible floor. This is why such a blank may only ever hold a
        letter: fit_size cannot make a word fit 52px without going unreadable, so the activity data
        must be what keeps it short."""
        self.assertEqual(PK.fit_size("Gingerbread", 52, 44), 12)


if __name__ == "__main__":
    unittest.main()
