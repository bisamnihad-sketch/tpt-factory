"""Blueprint -> page plan: every activity page becomes ONE skill practiced in 5-6 sections (multi-section page spec).

  tools/ow msplan build/<slug>/content.json [--out build/<slug>/pages] [--render]

For each activity in content.json (or a blueprint's activity list) plan() picks a skill FAMILY from the
activity type (count_and_write -> counting, clock_time -> time, letter_sound_write -> beginning sounds ...),
then fills 5-6 sections from the block library (multisection.BLOCKS) with numbers / words sized for the grade
and pictures that fit the product theme (mstheme). The spec is validated (maths, words, theme) before it is
returned; a seed that produces a bad spec is retried, never drawn.
Dec 2026: every activity type has a skill. The ten families below are presets of the activities engine (msengine.SKILLS)
whose sections come from their recipe; every other type (rhyme, maze, word search, graphs, writing ...) is a declarative
preset there, built from generic blocks (msblocks). See docs/activities-renderer.md.
Reading (reading_comprehension) plans one full-width passage (the activity's own params.passage, else mspassages for the
theme) and five ways to show understanding: questions, yes/no, story order, missing words, draw and write.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import zlib
from pathlib import Path

from . import multisection as MS
from . import mstheme as TH
from . import mspassages as PS
from . import msengine as E

# activity type -> skill family. Anything missing keeps the classic one-activity renderer.
SCIENCE_TYPES = ("living_nonliving", "weather_seasons", "five_senses", "animal_habitats", "plant_parts",
                 "sink_float", "plant_life_cycle")

FAMILY = {
    "count_and_circle": "counting", "count_and_write": "counting", "ten_frames": "counting", "compare_quantities": "counting",
    "missing_numbers": "counting", "bigger_smaller": "counting", "number_order": "counting",
    "addition_pictures": "addition", "number_bonds": "addition", "number_line_jumps": "addition",
    "subtraction_crossout": "subtraction",
    "tens_ones": "place_value",
    "clock_time": "time",
    "letter_sound_write": "beginning_sounds", "beginning_sound": "beginning_sounds",
    "read_and_match": "cvc", "label_picture": "cvc",
    "trace_words": "sight_words", "trace_and_copy_words": "sight_words",
    "trace_sentences": "sentences", "sentence_starter": "sentences", "picture_sentence": "sentences", "fix_sentence": "sentences",
    "fill_in_the_blank": "sentences",
    "reading_comprehension": "reading", "story_retell": "reading",
}
# recipe families a band may use for types its catalog (blueprints.BAND_TYPES) does not list
# (PreK answers by circling, colouring, matching or drawing - no written answers)
BAND_FAMILIES = {"prek": {"counting"},
                 "k": {"counting", "addition", "subtraction", "beginning_sounds", "cvc", "sight_words", "sentences", "reading"},
                 "1": {"counting", "addition", "subtraction", "place_value", "time", "cvc", "sight_words", "sentences", "beginning_sounds", "reading"},
                 "2": {"addition", "subtraction", "place_value", "time", "sentences", "sight_words", "reading"}}

META = {
    "science": (["Look", "Sort", "Match", "Grow"], "Let's explore!", "Observe like a scientist!", "You are a science superstar!", "Little hoots … Big scientists"),
    "counting": (["Count", "Compare", "Match", "Grow"], "Let's count!", "How many?", "You are a counting superstar!", "Little hoots … Big counters"),
    "addition": (["Count", "Add", "Solve", "Grow"], "Let's add!", "Put them together!", "You are an adding superstar!", "Little hoots … Big thinkers"),
    "subtraction": (["Count", "Take Away", "Solve", "Grow"], "Let's take away!", "How many are left?", "You are a subtraction superstar!", "Little hoots … Big thinkers"),
    "place_value": (["Tens", "Ones", "Compare", "Grow"], "Tens and ones!", "10 ones = 1 ten", "You are a place value superstar!", "Little hoots … Big thinkers"),
    "time": (["Read", "Draw", "Tell Time", "Grow"], "What time is it?", "Short hand = hour!", "You are a time-telling superstar!", "Little hoots … Big thinkers"),
    "beginning_sounds": (["Listen", "Say", "Write", "Grow"], "Say it slowly!", "What sound first?", "You are a sounds superstar!", "Little hoots … Big readers"),
    "cvc": (["Read", "Blend", "Write", "Grow"], "Let's blend and read!", "3 sounds = 1 word!", "You are a CVC word superstar!", "Little hoots … Big readers"),
    "sight_words": (["Find", "Trace", "Write", "Grow"], "Read it fast!", "I know this word!", "You are a sight word superstar!", "Little hoots … Big readers"),
    "sentences": (["Read", "Build", "Write", "Grow"], "Let's build sentences!", "Capital, space, period!", "You are a sentence superstar!", "Little hoots … Big writers"),
    "reading": (["Read", "Think", "Answer", "Grow"], "Let's read a story!", "Read it two times!", "You are a reading superstar!", "Little hoots … Big readers"),
}

SIGHT_K = ["the", "see", "and", "can", "I", "a", "is", "it", "we", "to", "go", "my", "like", "up", "look", "in", "you", "me", "play", "big", "little", "here", "for", "at", "on", "am", "come", "down", "run", "jump", "not", "said", "was", "are", "he", "she", "red", "blue", "help", "make", "find"]
SIGHT_1 = ["was", "said", "they", "have", "what", "with", "this", "that", "there", "want", "went", "who", "will", "saw", "please", "come", "under", "good", "said", "her", "him", "from", "when", "were", "could", "every", "after", "again", "know", "some", "then", "once", "old"]
SIGHT_2 = ["because", "always", "around", "before", "been", "both", "found", "first", "goes", "does", "very", "which", "would", "write", "their", "these", "those", "upon", "many", "right", "sleep", "work", "wash"]


def band_of(grade) -> str:
    g = str(grade[0] if isinstance(grade, (list, tuple)) and grade else grade or "K").lower()
    if "pre" in g or g in ("pk", "tk"):
        return "prek"
    if g.startswith("1") or "first" in g:
        return "1"
    if g.startswith(("2", "3")) or "second" in g:
        return "2"
    return "k"


def family_for(activity: dict, band: str) -> str | None:
    if str(activity.get("type") or "") in SCIENCE_TYPES:
        return "science"
    """The skill preset for this activity: the engine's table first (it also holds per-band choices, e.g. PreK word pages),
    then the recipe families. Every catalog type has one for every band; None only for an unknown type."""
    sk = E.skill_for(activity, band)
    if sk is not None:
        return sk
    t = str(activity.get("type") or "")
    fam = FAMILY.get(t)
    if fam == "addition" and re.search(r"\bsubtract|take away|minus|fewer left", str(activity.get("skill", "")) + str(activity.get("title", "")), re.I):
        fam = "subtraction"
    from .blueprints import BAND_TYPES
    # a recipe family plans any type the band's catalog lists; off-catalog combinations keep the old band rule
    # (PreK writes no clock times or sentences)
    if t == "number_order" and fam == "counting":
        return fam                                   # Step 3: number order is an early-number skill in every band
    if fam is not None and fam not in BAND_FAMILIES.get(band, set()) and t not in BAND_TYPES.get(band, []):
        return None
    return fam


def _unique_drawings(names: list[str]) -> list[str]:
    """One name per drawing: "books" is dropped when "book" (byte-identical file) is already in the list."""
    out, seen = [], set()
    for n in names:
        h = MS.pic_hash(n) or n
        if h not in seen: out.append(n); seen.add(h)
    return out


def _decor(theme: str, subject, side: str) -> dict:
    """The header's decoration, never the header's own side picture (or a twin of it): Presidents' Day drew the flag twice."""
    d = TH.header_decor(theme, subject)
    keep = [p for p in d["pics"] if p.startswith("svg:") or not (MS.same_picture(p, side) or TH.NAMES.get(p, p) == TH.NAMES.get(side, side))]
    for p in TH.GENERIC_DECOR["pics"]:
        if len(keep) >= len(d["pics"]): break
        if p not in keep and (p.startswith("svg:") or not MS.same_picture(p, side)): keep.append(p)
    d["pics"] = keep
    return d


class _Pics:
    """Hands out on-theme pictures, each once before any repeats."""

    def __init__(self, pool: list[str], rng: random.Random, neutral: list[str] | None = None, first: list[str] | None = None):
        pool, neutral = _unique_drawings(list(first or []) + list(pool)), _unique_drawings(neutral or [])
        self.pool = [p for p in pool if p not in (first or [])]; rng.shuffle(self.pool); self.i = 0
        # Step 2: this store's primary slice of the theme pictures comes first; the rest of the pool is only reached
        # when a page needs more pictures than the slice holds.
        from .common import store_slice
        _prim, _rest = store_slice(self.pool, salt="pictures")
        _ps = set(_prim)
        self.pool = [p for p in self.pool if p in _ps] + [p for p in self.pool if p not in _ps]
        self.slice_size = len(_prim)
        self.pool = list(first or []) + self.pool          # the activity's own picture leads (a "Count the Mittens" page shows mittens)
        self.neutral = [p for p in (neutral or []) if p not in self.pool]; rng.shuffle(self.neutral)
        self.used_neutral: list[str] = []        # season-neutral pictures that had to be used (logged in qa/notes.json)

    def cvc(self, want: int = 5) -> list[str]:
        """Picture words, on-theme first (one picture per word); neutral ones only when the theme has fewer than want."""
        out, seen = [], set()
        for p in self.pool:
            if p in MS.PICTURE_WORDS and MS.PICTURE_WORDS[p] not in seen:
                out.append(p); seen.add(MS.PICTURE_WORDS[p])
        # last resort: a CVC page needs 3 different short vowels (else every answer is a guess) and four pictures
        vowels = {MS.PICTURE_WORDS[p][1] for p in out}
        for p in self.neutral:
            w = MS.PICTURE_WORDS.get(p)
            if w and w not in seen and w[1] not in vowels and len(vowels) < 3:
                out.append(p); seen.add(w); vowels.add(w[1]); self.used_neutral.append(p)
        for p in self.neutral:
            w = MS.PICTURE_WORDS.get(p)
            if len(out) >= want: break
            if w and w not in seen:
                out.append(p); seen.add(w); self.used_neutral.append(p)
        return out

    def compact(self, k: int = 1) -> list[str]:
        """Pictures that stay readable when counted in a small group (not too wide or tall)."""
        return self.take(k, lambda p: 0.6 <= MS.icon(p)[1] <= 1.6)

    def take(self, k: int = 1, where=None) -> list[str]:
        src = [p for p in self.pool if where is None or where(p)]
        if len(src) < k:
            raise ValueError(f"only {len(src)} suitable pictures for this theme")
        out = []
        for _ in range(k):
            src_left = [p for p in src if p not in out]
            p = src_left[self.i % len(src_left)]; self.i += 1; out.append(p)
        return out


def _choices(rng, ans, lo, hi, k=3):
    opts = {ans}
    while len(opts) < k:
        opts.add(rng.randint(lo, hi))
    out = list(opts); rng.shuffle(out)
    return out


def _vary_positions(rng, items, key):
    """Re-shuffle choice lists until the answer is not always in the same slot."""
    for _ in range(20):
        if len({it["choices"].index(key(it)) for it in items}) > 1 or len(items) < 2:
            return
        for it in items:
            rng.shuffle(it["choices"])


def _gap_pair(rng, lo, hi):
    while True:
        a, b = rng.randint(lo, hi), rng.randint(lo, hi)
        if abs(a - b) >= 2:
            return a, b


# ---------------------------------------------------------------- recipes: list of (block dict) in reading order
def r_counting(rng, band, P):
    mx = 5 if band == "prek" else 10
    secs = []
    if band == "prek":
        its = [{"obj": o, "n": n} for o, n in zip(P.compact(2), rng.sample(range(2, 6), 2))]
        for it in its: it["choices"] = _choices(rng, it["n"], 1, 6)
        _vary_positions(rng, its, lambda it: it["n"])
        secs.append({"type": "count_circle", "title": "<b>Count.</b> Circle the number.", "items": its, "size": 32, "cap": 5})
    else:
        secs.append({"type": "count_write", "title": "<b>Count</b> the objects. <b>Write</b> the number.", "size": 30, "cap": 3,
                     "items": [{"obj": o, "n": n} for o, n in zip(P.compact(3), rng.sample(range(2, 7), 3))]})
    pairs = []
    for o, ask in zip(P.compact(2), rng.sample(["more", "fewer"], 2)):
        a, b = _gap_pair(rng, 1, 5 if band == "prek" else 7)
        pairs.append({"obj": o, "left": a, "right": b, "ask": ask})
    _balance_more_sides(pairs)
    secs.append({"type": "circle_more", "title": "<b>Circle</b> the group that matches the word.", "size": 27, "pairs": pairs})
    nums = rng.sample(range(2, 6 if band == "prek" else 8), 3)
    sets = [{"obj": o, "n": n} for o, n in zip(P.compact(3), nums)]
    while [x["n"] for x in sets] == nums: rng.shuffle(sets)
    secs.append({"type": "match_sets", "title": "<b>Draw a line</b> from each number to its set.", "numbers": nums, "sets": sets,
                 "size": 27, "row_h": 60, "right_w": 176, "cap": 5})
    if band == "prek":
        secs.append({"type": "ten_frame", "title": "<b>Color</b> the circles to show the number.",
                     "rows": [{"n": n, "mode": "fill"} for n in rng.sample(range(2, 6), 2)]})
    else:
        a, b, c = rng.sample(range(3, 10), 3)
        secs.append({"type": "ten_frame", "title": "<b>Color</b> the circles to show the number.",
                     "rows": [{"n": a, "mode": "fill"}, {"n": b, "mode": "fill"}, {"n": c, "mode": "read"}]})
    prs = []
    while len(prs) < 4:
        a, b = _gap_pair(rng, 1, mx)
        if [a, b] not in prs and [b, a] not in prs: prs.append([a, b])
    if sum(a > b for a, b in prs) in (0, 4): prs[0].reverse()
    secs.append({"type": "compare_numbers", "title": "<b>Circle</b> the bigger number.", "pairs": prs, "max": mx})
    n = rng.randint(3, 5) if band == "prek" else rng.randint(5, 9)
    o = P.compact(1)[0]
    secs.append({"type": "draw_n", "title": f"<b>Challenge!</b> Draw {n} {_plural(o)}.", "obj": o, "n": n})
    return secs


def _plural(obj: str) -> str:
    w = TH.NAMES.get(obj, obj.replace("_", " "))
    if w.endswith(("s", "x", "ch", "sh")): return w + "es"
    if w.endswith("y") and w[-2:-1] not in "aeiou": return w[:-1] + "ies"
    if w.endswith("f"): return w[:-1] + "ves"
    return w + "s"


def r_addition(rng, band, P):
    mx = 10 if band == "k" else 20 if band == "1" else 100
    secs = []
    its = []
    for o in P.compact(2):
        while True:
            a, b = rng.randint(1, 5), rng.randint(1, 5)
            if (a, b) not in [(x["a"], x["b"]) for x in its] and a + b <= 10: break
        its.append({"obj": o, "a": a, "b": b})
    secs.append({"type": "add_pictures", "title": "<b>Count</b> both groups. <b>Add.</b>", "items": its, "size": 34, "cap": 3})
    bonds = []
    for blank in rng.sample(["whole", "0", "1"], 2):
        w = rng.randint(4, min(mx, 10 if band == "k" else 18)); a = rng.randint(1, w - 1)
        bonds.append({"whole": w, "parts": [a, w - a], "blank": blank if blank == "whole" else int(blank)})
    secs.append({"type": "number_bond", "title": "<b>Fill in</b> the missing number.", "items": bonds, "max": mx})
    eqs = []
    hi = {"k": 5, "1": 10, "2": 50}[band]
    while len(eqs) < 4:
        a, b = rng.randint(1, hi), rng.randint(1, hi)
        if band == "2":                 # 2nd grade: two-digit sums, half of them regroup (2.NBT.B.5)
            a, b = rng.randint(11, 59), rng.randint(10, 39)
            if ((a % 10 + b % 10) >= 10) != (len(eqs) % 2 == 0): continue
        if a + b <= mx and [a, "+", b] not in eqs: eqs.append([a, "+", b])
    secs.append({"type": "number_sentence", "title": "<b>Solve</b> each problem.", "items": eqs, "max": mx})
    its2 = []
    for o in P.compact(2):
        while True:
            a, b = rng.randint(2, 6), rng.randint(1, 4)
            if a + b <= 10 and (a, b) not in [(x["a"], x["b"]) for x in its + its2]: break
        its2.append({"obj": o, "a": a, "b": b})
    secs.append({"type": "add_pictures", "title": "<b>Add</b> the pictures. Write the total.", "items": its2, "size": 34, "cap": 3})
    a, b = rng.randint(2, 5), rng.randint(1, 4)
    o = P.compact(1)[0]
    secs.append({"type": "draw_n", "title": f"<b>Draw</b> {a} {_plural(o)}. Draw {b} more.", "obj": o, "n": a + b, "ask": "How many in all?"})
    return secs


def r_subtraction(rng, band, P):
    mx = 10 if band == "k" else 20 if band == "1" else 100
    secs = []
    its = []
    for o in P.compact(2):
        while True:
            n = rng.randint(4, 8); k = rng.randint(1, n - 1)
            if (n, k) not in [(x["n"], x["k"]) for x in its]: break
        its.append({"obj": o, "n": n, "k": k})
    secs.append({"type": "take_away", "title": "<b>Cross out.</b> How many are left?", "items": its, "size": 30, "cap": 4})
    bonds = []
    for blank in rng.sample(["0", "1"], 2):
        w = rng.randint(4, min(mx, 10 if band == "k" else 18)); a = rng.randint(1, w - 1)
        bonds.append({"whole": w, "parts": [a, w - a], "blank": int(blank)})
    secs.append({"type": "number_bond", "title": "<b>Find</b> the missing part.", "items": bonds, "max": mx})
    hi = {"k": 10, "1": 20, "2": 99}[band]
    eqs = []
    while len(eqs) < 4:
        a = rng.randint(3, hi); b = rng.randint(1, a)
        if band == "2":                 # two-digit minus two-digit, half of them need regrouping (borrowing)
            a = rng.randint(31, 99); b = rng.randint(10, a - 5)
            if ((a % 10) < (b % 10)) != (len(eqs) % 2 == 0): continue
        if [a, "-", b] not in eqs: eqs.append([a, "-", b])
    secs.append({"type": "number_sentence", "title": "<b>Subtract.</b> Write the answer.", "items": eqs, "max": mx})
    prs = []
    while len(prs) < 4:
        a, b = _gap_pair(rng, 0, 10)
        if a and b and [a, b] not in prs: prs.append([a, b])
    if sum(a > b for a, b in prs) in (0, 4): prs[0].reverse()
    secs.append({"type": "compare_numbers", "title": "<b>Circle</b> the bigger number.", "pairs": prs, "max": 10})
    n = rng.randint(6, 9); k = rng.randint(2, n - 2); o = P.compact(1)[0]
    secs.append({"type": "draw_n", "title": f"<b>Draw</b> {n} {_plural(o)}. Cross out {k}.", "obj": o, "n": n, "cross": k, "ask": "How many are left?"})
    return secs


def r_place_value(rng, band, P):
    tens = rng.sample(range(1, 10), 2)
    nums = [t * 10 + rng.randint(1, 9) for t in tens]
    secs = [{"type": "place_value", "title": "<b>Count</b> the tens and ones.", "numbers": nums}]
    prs = []
    while len(prs) < 4:
        a, b = rng.randint(11, 99), rng.randint(11, 99)
        if abs(a - b) >= 3 and [a, b] not in prs: prs.append([a, b])
    if sum(a > b for a, b in prs) in (0, 4): prs[0].reverse()
    secs.append({"type": "compare_numbers", "title": "<b>Circle</b> the bigger number.", "pairs": prs, "max": 99})
    eqs = []
    while len(eqs) < 4:
        t, o = rng.randint(1, 8) * 10, rng.randint(1, 9)
        if [t, "+", o] not in eqs: eqs.append([t, "+", o])
    secs.append({"type": "number_sentence", "title": "<b>Add</b> the tens and ones.", "items": eqs, "max": 99})
    s1 = rng.randint(1, 4) * 10
    secs.append({"type": "missing_number", "title": "<b>Fill in</b> the missing numbers.",
                 "rows": [{"start": s1, "step": 10, "n": 5, "blanks": sorted(rng.sample([2, 3, 4], 2))},
                          {"start": rng.randint(20, 80), "step": 1, "n": 5, "blanks": sorted(rng.sample([1, 2, 3, 4], 2))}], "max": 99})
    s5 = rng.choice([5, 10, 15, 20])
    secs.append({"type": "missing_number", "title": "<b>Skip count</b> by fives and twos.", "cols": 2,
                 "rows": [{"start": s5, "step": 5, "n": 6, "blanks": sorted(rng.sample([2, 3, 4, 5], 2))},
                          {"start": rng.choice([2, 4, 6, 10]), "step": 2, "n": 6, "blanks": sorted(rng.sample([2, 3, 4, 5], 2))}], "max": 99})
    return secs


def _times(rng, step, k):
    out = []
    while len(out) < k:
        t = (rng.randint(1, 12), rng.choice(range(0, 60, step)))
        if t not in out: out.append(t)
    return out


def r_time(rng, band, P):
    step = 30 if band == "1" else 5
    T = _times(rng, step if band == "2" else 60, 3)
    secs = [{"type": "clock_read", "title": "<b>Write</b> the time.", "items": [{"h": h, "m": m} for h, m in T], "step": 60 if band == "1" else step}]
    ch = []
    for h, m in _times(rng, step, 2):
        ans = MS._tstr(h, m); opts = {ans}
        while len(opts) < 3:
            opts.add(MS._tstr(rng.randint(1, 12), rng.choice(range(0, 60, step))))
        c = list(opts); rng.shuffle(c); ch.append({"h": h, "m": m, "choices": c})
    _vary_positions(rng, ch, lambda it: MS._tstr(it["h"], it["m"]))
    secs.append({"type": "clock_read", "mode": "choose", "title": "<b>Circle</b> the time on the clock.", "items": ch, "step": step, "size": 66})
    secs.append({"type": "clock_draw", "title": "<b>Draw</b> the hands.", "items": [{"h": h, "m": m} for h, m in _times(rng, step, 3)], "step": step})
    half = _times(rng, 30, 6)
    half = [t for t in half if t[1] == 30][:3] or [(rng.randint(1, 12), 30)]
    while len(half) < 3:
        t = (rng.randint(1, 12), 30)
        if t not in half: half.append(t)
    secs.append({"type": "clock_read", "title": "<b>Half past!</b> Write the time.", "items": [{"h": h, "m": m} for h, m in half], "step": 30})
    secs.append({"type": "clock_draw", "title": "<b>Show</b> each time on the clock.", "items": [{"h": h, "m": m} for h, m in _times(rng, step, 4)], "step": step})
    return secs


def _named(p):  # a picture with a clear first sound
    return p in TH.NAMES and TH.first_sound_ok(TH.NAMES[p])


def r_beginning_sounds(rng, band, P):
    secs = []
    its = []
    for p in P.take(3, _named):
        a = TH.NAMES[p][0]
        pool = [c for c in "bdfghjlmnprstw" if c != a and not ({a, c} <= {"c", "k"})]
        ch = [a] + rng.sample(pool, 2); rng.shuffle(ch)
        its.append({"obj": p, "choices": ch, "answer": a})
    _vary_positions(rng, its, lambda it: it["answer"])
    secs.append({"type": "beginning_sound", "title": "<b>Circle</b> the beginning sound.", "items": its, "size": 48 if len(its) < 3 else 42})
    used = {TH.NAMES[i["obj"]][0] for i in its}
    pics = []
    for p in P.pool:
        if _named(p) and TH.NAMES[p][0] not in {TH.NAMES[q][0] for q in pics} and p not in [i["obj"] for i in its]:
            pics.append(p)
        if len(pics) == 3: break
    if len(pics) < 3: raise ValueError("not enough pictures with different first sounds")
    letters = [TH.NAMES[p][0] for p in pics]
    while [TH.NAMES[p][0] for p in pics] == letters: rng.shuffle(pics)
    secs.append({"type": "match_letter", "title": "<b>Match</b> each letter to its picture.", "letters": letters, "pictures": pics, "size": 46, "row_h": 50})
    wr = []
    for p in P.pool:
        if _named(p) and TH.NAMES[p][0] not in {TH.NAMES[q][0] for q in wr}: wr.append(p)
        if len(wr) == 4: break
    if len(wr) < 4: raise ValueError("not enough pictures for the write section")
    rng.shuffle(wr)
    secs.append({"type": "beginning_sound", "mode": "write", "title": "<b>Write</b> the first letter.", "items": [{"obj": p} for p in wr], "size": 54})
    from .common import store_prefer
    k = rng.choice(store_prefer(SIGHT_K, salt="sight")[:12])
    secs.append(_sight_find(rng, k, SIGHT_K))
    noun_pic = P.take(1, lambda p: p in TH.NAMES and " " not in TH.NAMES[p])[0]
    TS = getattr(P, "theme_sents", None)
    smp = (_theme_picture_sentence(P.theme, band, noun_pic) if TS else None) or MS.a_an(f"I see a {TH.NAMES[noun_pic]}.")
    secs.append({"type": "picture_sentence", "title": "<b>Write</b> about the picture.", "obj": noun_pic, "sample": smp})
    return secs


def _sight_find(rng, target, pool):
    others = [w for w in pool if w != target]
    k = rng.choice([3, 4])
    words = [target] * k + rng.sample(others, 9 - k)
    rng.shuffle(words)
    return {"type": "sight_word_find", "title": f"<b>Color</b> every <b>{target}</b>.", "target": target, "words": words}


def r_cvc(rng, band, P):
    cvc = P.cvc(4)      # on-theme CVC pictures; season-neutral ones only as a last resort
    if len(cvc) < 4: raise ValueError("fewer than 4 CVC pictures for this theme")
    secs = []
    ml = []                     # one picture per vowel first (the page must not be all one vowel), then fill up to four
    for p in cvc:
        if MS.PICTURE_WORDS[p][1] not in [MS.PICTURE_WORDS[q][1] for q in ml]:
            ml.append(p)
    for p in cvc:
        if p not in ml and len(ml) < 4: ml.append(p)
    ml = ml[:4]
    secs.append({"type": "missing_letter", "title": "<b>Write</b> the missing vowel.", "size": 46,
                 "items": [{"obj": p, "word": MS.PICTURE_WORDS[p], "blank": 1} for p in ml]})
    mw = [p for p in cvc if p not in ml][:3] or cvc[:3]
    if len(mw) < 3: mw = cvc[-3:]
    words = [MS.PICTURE_WORDS[p] for p in mw]
    pics = list(mw)
    while [MS.PICTURE_WORDS[p] for p in pics] == words: rng.shuffle(pics)
    secs.append({"type": "match_words", "title": "<b>Match</b> each word to its picture.", "words": words, "pictures": pics, "size": 44, "row_h": 48})
    cw = []
    for p in rng.sample(cvc, 3):
        w = MS.PICTURE_WORDS[p]
        alts = [w[0] + v + w[2] for v in "aeiou" if v != w[1] and (w[0] + v + w[2]) in MS.REAL_WORDS]
        if len(alts) < 2:
            alts += [c + w[1:] for c in "bcdfhmprst" if c != w[0] and (c + w[1:]) in MS.REAL_WORDS and c + w[1:] not in alts]
        if len(alts) < 2: continue
        ch = [w] + alts[:2]; rng.shuffle(ch); cw.append({"obj": p, "choices": ch, "answer": w})
    _vary_positions(rng, cw, lambda it: it["answer"])
    if len(cw) < 2: raise ValueError("no circle-the-word items")
    secs.append({"type": "circle_word", "title": "<b>Circle</b> the word that names the picture.", "items": cw[:3], "size": 40})
    used = set(MS.PICTURE_WORDS[p] for p in cvc)
    blend = rng.sample([w for w in ("mop", "bug", "jet", "sit", "map", "hop", "net", "pup", "rug", "tub", "wig", "van", "lid", "hug") if w not in used], 3)
    secs.append({"type": "sound_boxes", "title": "<b>Blend</b> the sounds. Write the word.", "words": blend})
    fams = rng.choice([("at", "ot", "ug"), ("an", "ig", "op"), ("et", "in", "ug"), ("at", "en", "op")])
    bank = []
    for f in fams:
        bank += rng.sample([w for w in MS.REAL_WORDS if w.endswith(f) and w not in bank], 2)
    for _ in range(50):
        rng.shuffle(bank)
        seq = [next(f for f in fams if w.endswith(f)) for w in bank]
        if sum(1 for i, f in enumerate(seq) if i == 0 or f != seq[i - 1]) > len(fams): break
    secs.append({"type": "word_sort", "title": "<b>Sort</b> the words into word families.", "bank": bank, "families": list(fams), "lines": 2})
    smp = cvc[0]
    secs.append({"type": "write_draw", "title": "<b>Write</b> a CVC word. <b>Draw</b> it!", "sample": MS.PICTURE_WORDS[smp], "sample_obj": smp})
    return secs


SENT_K = ["I see a {N}.", "I like the {N}.", "Look at my {N}.", "Here is a big {N}.", "We can see the {N}.", "I can make a {N}."]
SENT_1 = ["I can see the big {N}.", "Look at the little {N}.", "We like to play with the {N}.", "They saw a {N} there.", "Please help me find my {N}."]


def _nouns(P, k):
    return P.take(k, lambda p: p in TH.NAMES and " " not in TH.NAMES[p] and TH.NAMES[p][0].islower())


def _build(rng, tpl, noun):
    s = MS.a_an(tpl.replace("{N}", noun)); words = s.split(); tiles = list(words)
    while tiles == words: rng.shuffle(tiles)
    return {"sentence": s, "tiles": tiles}


class _ThemeSents:
    """Theme sentences for a themed page (msthemetext), handed out without repeats; empty for everyday pages."""

    def __init__(self, theme, band, rng):
        from . import msthemetext as TT
        self.pool = TT.sentences(theme, band); rng.shuffle(self.pool); self.i = 0; self.rng = rng

    def __bool__(self):
        return bool(self.pool)

    def take(self, k=1):
        out = []
        for _ in range(k):
            out.append(self.pool[self.i % len(self.pool)]); self.i += 1
        return out

    def item(self, s):
        words = s.split(); tiles = list(words)
        while tiles == words: self.rng.shuffle(tiles)
        return {"sentence": s, "tiles": tiles}


def _theme_fill(rng, theme):
    """A fill-the-blank section of three theme sentences whose answers are all different, or None."""
    from . import msthemetext as TT
    fl = TT.fills(theme)
    if len(fl) < 3:
        return None
    for _ in range(60):
        pick = rng.sample(fl, 3)
        answers = [a for _, a, _ in pick]
        if len(set(answers)) < 3:
            continue
        if any(o in answers for _, a, alts in pick for o in alts):
            continue
        bank = list(answers); rng.shuffle(bank)
        return {"type": "fill_sentence", "title": "<b>Use</b> the word bank to finish each sentence.",
                "items": [{"text": t, "answer": a, "alts": list(alts)} for t, a, alts in pick], "bank": bank}
    return None


def _theme_picture_sentence(theme, band, pic):
    """A theme sample sentence that names this picture, or None."""
    from . import msthemetext as TT
    nm = TH.NAMES.get(pic, "")
    for s in TT.sentences(theme, band):
        if nm and nm.lower() in s.lower():
            return s
    return None


def _fill(rng, nouns):
    for _ in range(200):
        tpls = rng.sample(range(len(MS.FILL_TPL)), 3)
        items = [{"tpl": t, "noun": TH.NAMES[n]} for t, n in zip(tpls, nouns)]
        bank = [MS.FILL_TPL[t][1] for t in tpls]
        if len(set(bank)) < 3: continue
        if all(not [w for w in bank if w != MS.FILL_TPL[it["tpl"]][1] and w in MS.FILL_TPL[it["tpl"]][2]] for it in items):
            b = list(bank); rng.shuffle(b)
            return {"type": "fill_sentence", "title": "<b>Use</b> the word bank to finish each sentence.", "items": items, "bank": b}
    raise ValueError("no unambiguous fill-the-blank set")


def r_sight_words(rng, band, P):
    pool = SIGHT_K if band == "k" else SIGHT_1 if band == "1" else SIGHT_2
    pool = [w for w in dict.fromkeys(pool) if w in MS.SIGHT_WORDS]
    from .common import store_prefer
    pool = store_prefer(pool, salt="sight")          # Step 2: this store's sight-word slice leads
    t1, t2 = rng.sample(pool[:14], 2)
    secs = [_sight_find(rng, t1, pool), {"type": "trace_write", "title": "<b>Trace</b> it. <b>Write</b> it.", "words": rng.sample([w for w in pool if w not in (t1, t2)], 3)}]
    n = _nouns(P, 3)
    tp = SENT_K if band == "k" else SENT_1
    TS = getattr(P, "theme_sents", None)
    if TS:
        secs.append({"type": "sentence_build", "title": "<b>Build</b> the sentence. Write it.", "items": [TS.item(s) for s in TS.take(2)]})
        secs.append(_theme_fill(rng, P.theme) or _fill(rng, n))
    else:
        secs.append({"type": "sentence_build", "title": "<b>Build</b> the sentence. Write it.", "items": [_build(rng, t, TH.NAMES[x]) for t, x in zip(rng.sample(tp, 2), n[:2])]})
        secs.append(_fill(rng, n))
    secs.append(_sight_find(rng, t2, pool))
    smp = (_theme_picture_sentence(P.theme, P.band, n[2]) if TS else None) or MS.a_an(f"I see a {TH.NAMES[n[2]]}.")
    secs.append({"type": "picture_sentence", "title": "<b>Write</b> a sentence about the picture.", "obj": n[2], "sample": smp})
    return secs


def r_sentences(rng, band, P):
    n = _nouns(P, 4)
    tp = SENT_K if band == "k" else SENT_1
    t = rng.sample(tp, 4)
    TS = getattr(P, "theme_sents", None)
    if TS:      # themed packet: the sentences are about the theme ("I have a dream."), not "Look at my book."
        a, b, c, d = TS.take(4)
        first = [TS.item(a), TS.item(b)]
        fix = [TS.item(c), TS.item(d)]
        fill = _theme_fill(rng, P.theme) or _fill(rng, n[:3])
        smp = _theme_picture_sentence(P.theme, band, n[3]) or MS.a_an(f"I see a {TH.NAMES[n[3]]}.")
    else:
        first = [_build(rng, t[0], TH.NAMES[n[0]]), _build(rng, t[1], TH.NAMES[n[1]])]
        fix = [_build(rng, t[2], TH.NAMES[n[2]]), _build(rng, t[3], TH.NAMES[n[3]])]
        fill = _fill(rng, n[:3])
        smp = MS.a_an(f"I see a {TH.NAMES[n[3]]}.")
    secs = [{"type": "sentence_build", "title": "<b>Build</b> the sentence. Write it.", "items": first},
            fill,
            {"type": "sentence_build", "title": "<b>Fix</b> the order. Write the sentence.", "items": fix},
            {"type": "trace_write", "title": "<b>Trace</b> it. <b>Write</b> it.", "words": rng.sample([w for w in (SIGHT_K if band == "k" else SIGHT_1) if w in MS.SIGHT_WORDS and w != "I"], 3)},
            {"type": "picture_sentence", "title": "<b>Write</b> a sentence about the picture.", "obj": n[3], "sample": smp}]
    return secs


# ---------------------------------------------------------------- reading: one passage, five ways to show understanding
# "No" sentences: a hand-written false fact of the passage, or a story sentence with one word swapped for a word of the
# same kind (mspassages.swap_false). The old noun swaps and silly-noun fallback made nonsense (a school trip turned into a zoo trip) - gone.
DISTRACT = ["apple", "boat", "drum", "fish", "kite", "lamp", "sock", "bell", "cup"]   # story-word hunt: words not in the story


def _swap_false(sentence: str, story: str, theme: str = "") -> str | None:
    return PS.swap_false(sentence, story, theme)


def _falses(ps: dict, theme: str, rng) -> list[str]:
    lines, story = ps["lines"], " ".join(ps["lines"])
    hand = list(ps.get("false") or []); rng.shuffle(hand)
    short = sorted(range(len(lines)), key=lambda i: len(lines[i]))
    out = []
    for f in hand + [PS.swap_false(lines[i], story, theme) for i in short[2:] + short[:2]]:
        if f and f not in out and not MS.in_story(f, story) and (PS.false_problem(f, lines, theme) is None
                                                              or (f in hand and ps.get("own_false") and PS.story_false_ok(f, lines))):
            out.append(f)
    if not out and ps.get("source") == "activity":
        out = _negated_false(lines, story)          # keep the activity's own story instead of the theme fallback
    return out



_TRAIT = {"brave", "kind", "good", "great", "strong", "fair", "nice", "proud", "smart", "wise", "honest", "calm", "loving",
          "helpful", "special", "leader", "hero"}
_IRREG = {"went": "go", "kept": "keep", "made": "make", "gave": "give", "came": "come", "saw": "see", "took": "take", "said": "say",
          "wrote": "write", "spoke": "speak", "stood": "stand", "led": "lead", "read": "read", "ran": "run", "got": "get",
          "won": "win", "built": "build", "taught": "teach", "brought": "bring", "fought": "fight", "sat": "sit", "met": "meet",
          "sang": "sing", "grew": "grow", "knew": "know", "found": "find", "told": "tell", "held": "hold", "rode": "ride",
          "drove": "drive", "flew": "fly", "began": "begin", "became": "become", "chose": "choose", "wore": "wear", "sent": "send",
          "felt": "feel", "left": "leave", "heard": "hear", "paid": "pay", "spent": "spend", "thought": "think"}


def _negated_false(lines: list[str], story: str) -> list[str]:
    """A plain factual falsehood made by negating one action sentence ("Ruby walked to school each day." ->
    "Ruby did not walk to school each day."). Never negates who someone was or a good trait."""
    out = []
    for line in sorted(lines, key=len):
        w = line.split()
        if len(w) < 3 or len(w) > 8 or not line.endswith("."): continue
        low = [x.strip(".,!?;:\"'").lower() for x in w]
        if any(x in _TRAIT for x in low) or any(x in ("not", "no", "never") for x in low): continue
        v = low[1]
        if v in ("was", "were", "is", "are", "had", "has", "have", "could", "would", "can", "will", "did", "do", "does"): continue
        if v in _IRREG: base = _IRREG[v]
        elif v.endswith("ied"): base = v[:-3] + "y"
        elif v.endswith("ed") and len(v) > 3:
            stem = v[:-2]
            base = v[:-1] if stem.endswith("e") else (stem[:-1] if len(stem) > 2 and stem[-1] == stem[-2] and stem[-1] not in "lsz" else stem)
        else:
            continue
        f = f"{w[0]} did not {base} " + " ".join(w[2:])
        if f.split()[0] in ("He", "She", "They", "We", "I", "It", "The", "Some", "People", "Many") or f[0].isupper():
            if not MS.in_story(f, story): out.append(f)
    return out[:2]


def _cloze_word(sentence: str, used: set) -> str | None:
    """The last content word of a sentence (usually its noun): lower case, 3+ letters, not a sight word, once in the sentence."""
    words = [w.strip(".,!?") for w in sentence.split()]
    for i in range(len(words) - 1, 0, -1):
        w = words[i]
        if w.isalpha() and w.islower() and len(w) >= 3 and w not in MS.SIGHT_WORDS and words.count(w) == 1 and w not in used:
            return w
    return None


def _questions(raw, story: str) -> list[dict]:
    """The activity's own questions ([{q, choices, answer}] like the classic page) that the page can check."""
    out = []
    for q in raw or []:
        if not isinstance(q, dict): continue
        ch = [str(c).strip() for c in (q.get("choices") or [])][:3]
        ans = q.get("answer")
        if isinstance(ans, int) and 0 <= ans < len(ch): ans = ch[ans]
        ans = str(ans or "").strip()
        text = str(q.get("q") or q.get("question") or "").strip()
        if (text and len(ch) == 3 and len(set(ch)) == 3 and ans in ch and MS.in_story(ans, story)
                and not any(MS.in_story(c, story) for c in ch if c != ans) and len(text) <= 60 and max(map(len, ch)) <= 22):
            out.append({"q": text, "choices": ch, "answer": ans})
    return out


def passage(activity: dict, theme: str, band: str) -> dict:
    """The page's story: the activity's own passage when it fits a page, else the theme's fallback passage."""
    p = activity.get("params") or {}
    maxw = 10 if band in ("k", "prek") else 14
    lines = MS.sentences_of(p.get("passage") or p.get("lines") or p.get("story") or [])
    if 3 <= len(lines) <= 6 and all(len(x.split()) <= maxw for x in lines) and sum(map(len, lines)) <= 420:
        story = " ".join(lines)
        # the activity's own false Yes/No statements ({"q": ..., "yes": false}) are hand-written false facts of this story
        own_false = [str(q.get("q")).strip() for q in (p.get("questions") or []) if isinstance(q, dict) and q.get("yes") is False
                     and str(q.get("q") or "").strip()]
        return {"heading": str(p.get("heading") or "").strip()[:40], "lines": lines, "questions": _questions(p.get("questions"), story),
                "source": "activity", "max_words": maxw, "false": own_false, "own_false": True}
    bank = PS.passage_for(theme, band)
    if bank:
        return dict(bank, questions=_questions(bank["questions"], " ".join(bank["lines"])), source="fallback", max_words=maxw)
    raise ValueError(f"no reading passage for the {theme} theme (params.passage missing or too long for one page)")


def r_reading(rng, band, P, activity: dict, theme: str):
    ps = passage(activity, theme, band)
    falses = _falses(ps, theme, rng)
    if not falses and band == 'k' and ps['source'] == 'activity':
        raise ValueError('K passage needs a checkable false statement; do not substitute a different story')
    if not falses and ps["source"] == "activity" and PS.passage_for(theme, band):   # its own story has nothing to swap
        bank = PS.passage_for(theme, band)
        ps = dict(bank, questions=_questions(bank["questions"], " ".join(bank["lines"])), source="fallback", max_words=ps["max_words"])
        falses = _falses(ps, theme, rng)
    if not falses: raise ValueError("could not make a sensible false sentence from the passage")
    lines, story = ps["lines"], " ".join(ps["lines"])
    own = activity.get("params", {}).get("art") if isinstance(activity.get("params"), dict) else None
    pic = None
    if P.pool and (theme != "everyday" or own):    # a theme picture the story names beats the first one in the set
        named = [n for n in P.pool if MS.in_story(TH.NAMES.get(n, n.replace("_", " ")), story)
                 or MS.in_story(TH.NAMES.get(n, n.replace("_", " ")) + "s", story)]
        pic = (named or P.pool)[0]
    secs = [{"type": "read_passage", "wide": True, "title": "<b>Read</b> the story. Read it again!", "heading": ps["heading"],
             "lines": lines, "max_words": ps["max_words"], **({"obj": pic} if pic else {})}]
    qs = ps["questions"][:2]
    if len(qs) == 2:
        for q in qs: rng.shuffle(q["choices"])
        _vary_positions(rng, qs, lambda it: it["answer"])
        secs.append({"type": "story_choice", "title": "<b>Circle</b> the answer.", "items": qs})
    else:                                   # no checkable questions: find the story's words instead
        found = []
        for x in lines:
            w = _cloze_word(x, set(found))
            if w: found.append(w)
        found = found[:3]
        if len(found) < 2: raise ValueError("passage has too few story words for a word hunt")
        others = [w for w in DISTRACT if not MS.in_story(w, story)][:6 - len(found)]
        words = found + others; rng.shuffle(words)
        secs.append({"type": "story_words", "title": "<b>Circle</b> the words from the story.", "words": words, "answers": found})
    short = sorted(range(len(lines)), key=lambda i: len(lines[i]))
    yes = sorted(short[:2])
    no = falses
    n_yes = rng.choice((1, 2)) if len(no) >= 2 else 2     # three sentences fit a half-width box; one or two of them are true
    own_false = set(ps.get("false") or []) if ps.get("own_false") else set()
    yn = [{"s": lines[i], "answer": "yes"} for i in yes[:n_yes]] + [dict({"s": f, "answer": "no"}, **({"own_false": True} if f in own_false else {}))
                                                                     for f in no[:3 - n_yes]]
    rng.shuffle(yn)
    secs.append({"type": "yes_no", "title": "<b>Read</b> it. Circle <b>Yes</b> or <b>No</b>.", "items": yn})
    pick = [0, len(lines) // 2, len(lines) - 1]
    shown = list(pick)
    while shown == pick: rng.shuffle(shown)
    secs.append({"type": "story_order", "title": "<b>Number</b> the sentences in story order.",
                 "sentences": [lines[i] for i in shown], "order": [pick.index(i) + 1 for i in shown]})
    items, used = [], set()
    for i in sorted(range(len(lines)), key=lambda i: len(lines[i])):
        w = _cloze_word(lines[i], used)
        if not w: continue
        words = lines[i].split()
        k = max(j for j, x in enumerate(words) if x.strip(".,!?") == w)
        items.append((i, {"text": " ".join(words[:k] + [words[k].replace(w, "___")] + words[k + 1:]), "answer": w})); used.add(w)
        if len(items) == 3: break
    if len(items) < 3: raise ValueError("passage has too few words to blank")
    items = [it for _, it in sorted(items)]
    bank = [it["answer"] for it in items]
    while bank == [it["answer"] for it in items]: rng.shuffle(bank)
    secs.append({"type": "story_cloze", "title": "<b>Fill in</b> the missing words.", "items": items, "bank": bank})
    secs.append({"type": "story_draw", "wide": True, "title": "<b>Draw</b> your favorite part. <b>Write</b> about it.", "lines": 2})
    return secs


FAMILY_TITLE = {"science": "Science", "counting": "Count and Compare", "addition": "Addition", "subtraction": "Subtraction", "place_value": "Tens and Ones",
                "time": "Telling Time", "beginning_sounds": "Beginning Sounds", "cvc": "CVC Words", "sight_words": "Sight Words",
                "sentences": "Sentence Building", "reading": "Reading Comprehension"}
# a page keeps the activity's own title only when that title names what the page practices
FAMILY_RX = {"science": r"science|living|weather|season|sense|habitat|plant|sink|float|life cycle", "counting": r"count|number|compare|more|fewer|ten.?frame|how many", "addition": r"add|sum|plus|bond|in all|total|together",
             "subtraction": r"subtract|take away|minus|left|cross", "place_value": r"tens|ones|place value", "time": r"time|clock|o.clock|hour",
             "beginning_sounds": r"sound|letter|phonics|first", "cvc": r"cvc|word|read|blend|vowel", "sight_words": r"sight|word|read",
             "sentences": r"sentence|write|writing|build", "reading": r"read|story|passage|comprehension"}


# words that name ANOTHER skill than the page practices ("Add the Cocoa Cups" must not head a page of sentences)
SKILL_WORDS = r"count|add|subtract|minus|plus|tens|ones|place value|clock|time|sound|letter|phonics|cvc|sight|sentence|number|compare|bond|ten.?frame"


TRACING_LEAD_TYPES = {"trace_words", "trace_and_copy_words", "trace_sentences", "trace_numbers", "trace_shapes"}


def page_title(activity: dict, family: str, theme: str) -> str:
    """The activity's own name heads the page (themed, as the blueprint wrote it). Only a name that is empty, a tracing
    title (the page is not tracing) or names a different skill is replaced by theme + skill ("Winter CVC Words")."""
    t = TH.pretty_title(activity.get("title") or "")
    generic = f"{TH.LABEL.get(theme, '')} {FAMILY_TITLE[family]}".strip()
    if t and len(t) <= 60 and str(activity.get("type") or "") in TRACING_LEAD_TYPES and re.search(r"\btrac", t, re.I):
        return t                                  # this page leads with tracing (task_lead), so its approved title holds
    if re.search(r"^trac(e|ing)\b", t, re.I) and family == "sentences":       # "Trace the Mitten Sentence" -> the page builds it
        t = re.sub(r"^trac(e|ing)( and \w+)?", "Build", t, flags=re.I)
    # "Trace" inside a science title ("Flower Roots: Trace the Water Path") is not a tracing worksheet.
    tracing_title = bool(re.search(r"\btrac", t, re.I)) and family != "science"
    if not t or tracing_title or len(t) > 60:
        return generic
    # The activity's own specific title is the name the seller approved in the blueprint ("Fish Sentence-to-Picture
    # Match", "Teddy Bear Story Order: Read and Retell"). Keep it even when it is a little over 38 characters or does
    # not repeat the family's skill word; replacing it made the delivered pages differ from the approved plan
    # (d17298d9). Only empty, tracing or very long names fall back to the generic theme + skill title.
    return t


def _focus(atype: str, rng, band, P, secs: list[dict]) -> list[dict]:
    """Two pages of one family must not look the same: the activity type decides which block leads the page and
    gets the extra practice (ten_frames -> frames first, missing_numbers -> number lines, number_bonds -> bonds)."""
    def idx(t):
        return next((i for i, s in enumerate(secs) if s["type"] == t), None)
    mx = 5 if band == "prek" else 10
    if atype == "ten_frames":
        reads = rng.sample(range(2, mx + 1), 2)
        lead = {"type": "ten_frame", "title": "<b>How many?</b> Count the dots. Write the number.", "rows": [{"n": n, "mode": "read"} for n in reads]}
        if band == "prek":
            return secs          # PreK writes no numbers
        i = idx("count_write"); secs[i] = lead
        secs.insert(0, secs.pop(i))
        j = next(k for k, s in enumerate(secs) if k > 0 and s["type"] == "ten_frame")
        secs.insert(1, secs.pop(j))
    elif atype == "missing_numbers" and band != "prek":
        def row():
            st = rng.randint(1, mx - 4)
            return {"start": st, "step": 1, "n": 5, "blanks": sorted(rng.sample([1, 2, 3, 4], 2))}
        lead = {"type": "missing_number", "title": "<b>Fill in</b> the missing numbers.", "rows": [row(), row()], "max": 20}
        i = idx("circle_more"); secs[i] = lead; secs.insert(0, secs.pop(i))
    elif atype == "count_and_circle" and band != "prek":
        its = [{"obj": o, "n": n} for o, n in zip(P.compact(2), rng.sample(range(3, 9), 2))]
        for it in its: it["choices"] = _choices(rng, it["n"], 1, 10)
        _vary_positions(rng, its, lambda it: it["n"])
        i = idx("count_write"); secs[i] = {"type": "count_circle", "title": "<b>Count.</b> Circle the number.", "items": its, "size": 30, "cap": 5}
    elif atype == "compare_quantities":
        i = idx("circle_more"); secs.insert(0, secs.pop(i))
        j = idx("compare_numbers"); secs.insert(1, secs.pop(j))
    elif atype == "number_bonds":
        i = idx("number_bond"); secs.insert(0, secs.pop(i))
        bonds = []
        for blank in rng.sample(["whole", "0", "1"], 2):
            w = rng.randint(5, 10); a = rng.randint(1, w - 1)
            bonds.append({"whole": w, "parts": [a, w - a], "blank": blank if blank == "whole" else int(blank)})
        k = [n for n, s in enumerate(secs) if s["type"] == "add_pictures"][-1]
        secs[k] = {"type": "number_bond", "title": "<b>Complete</b> each number bond.", "items": bonds, "max": 10}
        secs.insert(1, secs.pop(k))
    elif atype == "number_line_jumps" and band != "prek":
        pics = [n for n, s in enumerate(secs) if s["type"] == "add_pictures"]
        if pics:                         # addition family: the number line takes the last picture-addition block
            k = pics[-1]
        else:                            # subtraction family (a "subtract / take away" number line page) has no
            # add_pictures block: the number line takes the picture take-away block instead
            k = next((n for n, s in enumerate(secs) if s["type"] == "take_away"), None)
            if k is None:
                return secs
        st = rng.randint(0, 5)
        verb = "Count back" if not pics else "Count on"
        secs[k] = {"type": "missing_number", "title": f"<b>{verb}.</b> Fill in the number line.", "max": 20,
                   "rows": [{"start": st, "step": 1, "n": 5, "blanks": sorted(rng.sample([1, 2, 3, 4], 2))},
                            {"start": st + rng.randint(4, 8), "step": 1, "n": 5, "blanks": sorted(rng.sample([1, 2, 3, 4], 2))}]}
    return secs


RECIPES = {"counting": r_counting, "addition": r_addition, "subtraction": r_subtraction, "place_value": r_place_value, "time": r_time,
           "beginning_sounds": r_beginning_sounds, "cvc": r_cvc, "sight_words": r_sight_words, "sentences": r_sentences,
           "reading": r_reading}
# per-row flex weights when a row holds a taller block
TALL = {"match_sets": 1.16, "ten_frame": 1.16, "clock_read": 1.05, "clock_draw": 1.05, "sentence_build": 1.05, "fill_sentence": 1.05,
        "read_passage": 1.05, "yes_no": 1.1, "story_order": 1.1, "story_cloze": 1.1, "story_choice": 1.1, "story_draw": 0.66}


def _rows(secs: list[dict]) -> list[dict]:
    rows = []
    i = 0
    while i < len(secs):
        if secs[i].pop("wide", False):        # a full-width block (the reading passage) gets its own row
            secs[i]["span"] = 12
            weight = 1.0 if secs[i].get('kind') == 'sentence' else TALL.get(secs[i]["type"], 0.8)
            rows.append({"flex": weight, "sections": [secs[i]]}); i += 1
        elif len(secs) - i == 1:
            secs[i]["span"] = 12; rows.append({"flex": 0.8, "sections": [secs[i]]}); i += 1
        else:
            a, b = secs[i], secs[i + 1]; a["span"] = b["span"] = 6
            rows.append({"flex": max(TALL.get(a["type"], 1), TALL.get(b["type"], 1)), "sections": [a, b]}); i += 2
    for k, s in enumerate([s for r in rows for s in r["sections"]], 1):
        s["num"] = k
    return rows


def _rows_single(secs: list[dict]) -> list[dict]:
    """The single layout: ONE section, full width, taking all the height between the header and the Well Done strip."""
    sec = secs[0]; sec.pop("wide", None)
    sec.update(span=12, num=1, single=True)
    return [{"flex": 1, "sections": [sec]}]


def _rows_preview(secs: list[dict]) -> list[dict]:
    return [{"sections": secs}]


def _art_names(x) -> list[str]:
    """Picture names an activity's params declare (art, left_art, items[].art ...)."""
    out: list[str] = []
    if isinstance(x, dict):
        for k, v in x.items():
            if isinstance(v, str) and (k == "art" or k.endswith("_art")):
                out.append(v.strip())
            elif isinstance(v, (dict, list)):
                out += _art_names(v)
    elif isinstance(x, list):
        for v in x:
            out += _art_names(v)
    return [n for n in dict.fromkeys(out) if n]


def _exists(n: str) -> bool:
    return any((Path(d) / f"{n}.png").is_file() for d in MS.CLIP_DIRS)


def _from_shared(n: str) -> bool:
    """True when the picture would come from the shared clipart cache (not this build's own art folder)."""
    for d in MS.CLIP_DIRS:
        if (Path(d) / f"{n}.png").is_file():
            return "shared" in Path(d).parts
    return False


_GENERIC_ART: set | None = None


def _theme_fit(n: str, theme: str) -> bool:
    """False when picture n is a generic / other-theme picture that does not belong to this theme."""
    global _GENERIC_ART
    if n in TH.PICTURES.get(theme, []):
        return True
    if _GENERIC_ART is None:
        _GENERIC_ART = set(TH.NEUTRAL) | set(TH.PARTNER_NEUTRAL) | {p for t, ps in TH.PICTURES.items() if t != "everyday" for p in ps} \
            | set(TH.PICTURES["everyday"]) | set(TH.MISLABELED) | {"moon", "sun", "bird", "cloud", "bear", "doll", "mitt", "ball", "kite"}
    return n not in _GENERIC_ART


def section_override(sections) -> list | None:
    """The activity's own section list when it is a real override, else None.

    Blueprints store a page plan on each activity as "sections": a list of section TYPE NAMES (strings) shown to the
    seller before the build. Drafts sometimes copy that list into content.json. Those names are a preview, not an
    override: build_sections expects dicts ({"block": ...} or a complete section with "type"), and dict("match_pairs")
    crashed every such page with "dictionary update sequence element #0 has length 1". A list of names therefore means
    "use the preset"; only a list holding dicts is passed on as the activity's own sections."""
    if not isinstance(sections, list) or not sections:
        return None
    dicts = [s for s in sections if isinstance(s, dict)]
    return dicts or None



def _pic_ok(n) -> bool:
    return bool(n) and _exists(str(n))



# ---------------------------------------------------------------- Step 3: dedicated counting / early-number layouts
# Six early-number types used to share one counting recipe (and, on PreK and grade 2, even the same lead block).
# Each type now leads with, and gives most of the page to, the block that practices ITS skill.
COUNTING_SKILL_TYPES = ("trace_numbers", "count_and_circle", "count_and_write", "ten_frames", "compare_quantities",
                        "missing_numbers", "number_order", "bigger_smaller")


def _cc_items(rng, P, k, lo, hi, top):
    its = [{"obj": o, "n": n} for o, n in zip(P.compact(k), rng.sample(range(lo, hi + 1), k))]
    for it in its:
        it["choices"] = _choices(rng, it["n"], 1, top)
    _vary_positions(rng, its, lambda it: it["n"])
    return its


def _cw_items(rng, P, k, lo, hi, avoid=()):
    pool = [n for n in range(lo, hi + 1) if n not in avoid] or list(range(lo, hi + 1))
    return [{"obj": o, "n": n} for o, n in zip(P.compact(k), rng.sample(pool, min(k, len(pool))))]


def _mn_rows(rng, step, lo, hi, rows=2, n=5):
    out = []
    for _ in range(rows):
        span = (n - 1) * step
        start = rng.randint(lo, max(lo, hi - span))
        if step == 1:
            start = max(start, 1)
        out.append({"start": start, "step": step, "n": n, "blanks": sorted(rng.sample([1, 2, 3, 4][:n - 1], 2))})
    return out


def _cmp_pairs(rng, lo, hi, k=4):
    prs = []
    while len(prs) < k:
        a, b = _gap_pair(rng, lo, hi)
        if [a, b] not in prs and [b, a] not in prs:
            prs.append([a, b])
    if sum(a > b for a, b in prs) in (0, k):
        prs[0].reverse()
    return prs


def _balance_more_sides(pairs):
    """Keep a compare section from putting every answer on the same side."""
    if len(pairs) < 2:
        return pairs
    def side(p):
        left_wins = (p["left"] > p["right"]) == (p["ask"] == "more")
        return "left" if left_wins else "right"
    if len({side(p) for p in pairs}) == 1:
        pairs[-1]["left"], pairs[-1]["right"] = pairs[-1]["right"], pairs[-1]["left"]
    return pairs


def _more_pairs(rng, P, hi):
    pairs = []
    for o, ask in zip(P.compact(2), rng.sample(["more", "fewer"], 2)):
        a, b = _gap_pair(rng, 1, hi)
        pairs.append({"obj": o, "left": a, "right": b, "ask": ask})
    _balance_more_sides(pairs)
    return pairs


def _match_sets(rng, P, lo, hi):
    nums = rng.sample(range(lo, hi), 3)
    sets = [{"obj": o, "n": n} for o, n in zip(P.compact(3), nums)]
    while [x["n"] for x in sets] == nums:
        rng.shuffle(sets)
    return {"type": "match_sets", "title": "<b>Draw a line</b> from each number to its set.", "numbers": nums, "sets": sets,
            "size": 27, "row_h": 60, "right_w": 176, "cap": 5}


def skill_true_counting(atype: str, secs: list[dict], rng, band: str, P) -> list[dict]:
    """Rebuild a counting-family page around the activity type's own skill (Step 3)."""
    if atype not in COUNTING_SKILL_TYPES:
        return secs
    prek = band == "prek"
    top = 5 if prek else 10
    hi = 5 if prek else 8
    if atype == "trace_numbers":
        return secs                                   # number_writing already leads with number tracing (trace_big)
    if atype == "count_and_circle":
        return [
            {"type": "count_circle", "title": "<b>Count.</b> Circle the number.", "items": _cc_items(rng, P, 2, 2, hi, top + 2), "size": 30, "cap": 5},
            {"type": "count_circle", "title": "<b>Count</b> again. Circle how many.", "items": _cc_items(rng, P, 2, 1, hi, top + 2), "size": 30, "cap": 5},
            _match_sets(rng, P, 2, hi),
            {"type": "ten_frame", "title": "<b>Count</b> the dots. Circle the number that tells how many.", "rows": [{"n": n, "mode": "read"} for n in rng.sample(range(2, top + 1), 2)]},
            {"type": "circle_more", "title": "<b>Circle</b> the group that matches the word.", "size": 27, "pairs": _more_pairs(rng, P, hi)},
            secs[-1] if secs and secs[-1]["type"] == "draw_n" else {"type": "draw_n", "title": "<b>Challenge!</b> Draw 4.", "obj": P.compact(1)[0], "n": 4},
        ]
    if atype == "count_and_write":
        first = _cw_items(rng, P, 3, 2, hi)
        second = _cw_items(rng, P, 3, 1, hi, avoid=[x["n"] for x in first])
        return [
            {"type": "count_write", "title": "<b>Count</b> the objects. <b>Write</b> how many.", "size": 30, "cap": 3, "items": first},
            {"type": "count_write", "title": "<b>Count</b> each group. <b>Write</b> the number.", "size": 30, "cap": 3, "items": second},
            _match_sets(rng, P, 2, hi),
            {"type": "ten_frame", "title": "<b>Count</b> the dots. <b>Write</b> how many.", "rows": [{"n": n, "mode": "read"} for n in rng.sample(range(2, top + 1), 3)]},
            {"type": "count_write", "title": "<b>How many?</b> Write the number.", "size": 30, "cap": 3, "items": _cw_items(rng, P, 2, 3, hi)},
            secs[-1] if secs and secs[-1]["type"] == "draw_n" else {"type": "count_write", "title": "<b>Count</b> and write.", "size": 30, "cap": 3, "items": _cw_items(rng, P, 2, 1, hi)},
        ]
    if atype == "ten_frames":
        a, b, c = rng.sample(range(2, top + 1), 3)
        d, e = rng.sample(range(1, top + 1), 2)
        return [
            {"type": "ten_frame", "title": "<b>How many?</b> Count the dots on the ten frame. Write the number.",
             "rows": [{"n": a, "mode": "read"}, {"n": b, "mode": "read"}]},
            {"type": "ten_frame", "title": "<b>Color</b> the ten frame to show the number.",
             "rows": [{"n": c, "mode": "fill"}, {"n": d, "mode": "fill"}]},
            {"type": "ten_frame", "title": "<b>Ten frames.</b> Count, then color.",
             "rows": [{"n": e, "mode": "read"}, {"n": rng.choice([n for n in range(1, top + 1) if n != e]), "mode": "fill"}]},
            {"type": "count_write", "title": "<b>Count</b> the objects. <b>Write</b> the number.", "size": 30, "cap": 3,
             "items": _cw_items(rng, P, 2, 2, hi)} if not prek else
            {"type": "count_circle", "title": "<b>Count.</b> Circle the number.", "items": _cc_items(rng, P, 2, 2, hi, top + 2), "size": 30, "cap": 5},
            {"type": "ten_frame", "title": "<b>Show</b> the number on the ten frame.", "rows": [{"n": n, "mode": "fill"} for n in rng.sample(range(3, top + 1), 2)]},
            {"type": "ten_frame", "title": "<b>Count</b> the dots on the ten frame.", "rows": [{"n": n, "mode": "read"} for n in rng.sample(range(1, top + 1), 2)]},
        ]
    if atype in ("compare_quantities", "bigger_smaller"):
        word = "bigger" if atype == "bigger_smaller" else "more"
        return [
            {"type": "circle_more", "title": "<b>Circle</b> the group that has more. <b>Circle</b> the group that has fewer."
             if atype == "compare_quantities" else "<b>Circle</b> the bigger group.", "size": 27, "pairs": _more_pairs(rng, P, hi)},
            {"type": "compare_numbers", "title": f"<b>Circle</b> the {word} number.", "pairs": _cmp_pairs(rng, 1, top), "max": top},
            {"type": "circle_more", "title": "<b>Compare</b> the groups. Circle the one that matches the word.", "size": 27,
             "pairs": _more_pairs(rng, P, hi)},
            {"type": "compare_numbers", "title": "<b>Which is more?</b> Circle the bigger number.", "pairs": _cmp_pairs(rng, 1, top), "max": top},
            _match_sets(rng, P, 2, hi),
            {"type": "circle_more", "title": "<b>Challenge!</b> Compare again.", "size": 27, "pairs": _more_pairs(rng, P, hi)},
        ]
    if atype in ("missing_numbers", "number_order"):
        step2 = "<b>Count on.</b> Fill in the missing numbers."
        return [
            {"type": "missing_number", "title": "<b>Fill in</b> the missing numbers.", "rows": _mn_rows(rng, 1, 1, top), "max": 20},
            {"type": "missing_number", "title": "<b>What comes next?</b> Write the missing numbers in order.", "rows": _mn_rows(rng, 1, 1, top), "max": 20},
            {"type": "missing_number", "title": step2, "rows": _mn_rows(rng, 1, 0, top, rows=2), "max": 20},
            {"type": "missing_number", "title": "<b>Number order.</b> Fill in the missing numbers.", "rows": _mn_rows(rng, 1, 1, top), "max": 20},
            _match_sets(rng, P, 2, hi),
            {"type": "missing_number", "title": "<b>Challenge!</b> Fill in the missing numbers.", "rows": _mn_rows(rng, 1, 1, top, rows=2), "max": 20},
        ]
    return secs

def _one_word_label(w) -> bool:
    return bool(re.fullmatch(r"[A-Za-z]+", str(w or "").strip()))


def label_pic_label(pic, word=None) -> str | None:
    """The one-word label a label_pics picture would print, or None when v_label_pics would reject it.

    A drafted one-word label wins (cvc_hatpic drafted as "hat"); otherwise the picture's own one-word NAMES entry."""
    word = str(word or "").strip()
    if _one_word_label(word):
        return word.lower()
    name = TH.NAMES.get(pic, "")
    if pic in TH.NAMES and " " not in name and _one_word_label(name):
        return name
    return None


def section_errors(sec: dict) -> list[str]:
    """Run the block validator multisection.validate uses on one section."""
    from . import msblocks as _B  # noqa: F401  (registers VALIDATORS)
    fn = MS.VALIDATORS.get(sec.get("type"))
    if fn is None:
        return []
    bad: list[str] = []
    try:
        fn(sec, f"section ({sec.get('type')})", bad)
    except Exception as exc:  # a malformed overlay is an invalid overlay
        bad.append(f"{sec.get('type')}: {exc}")
    return bad


def _sections_errors(secs: list[dict]) -> list[str]:
    out: list[str] = []
    for sec in secs:
        if isinstance(sec, dict):
            out.extend(section_errors(sec))
    return out


def guard_drafted_overlays(activity: dict, secs: list[dict], before: list[dict], rng, band, P, theme) -> list[dict]:
    """Reject any drafted overlay that leaves a section invalid, falling back to the valid preset section.

    label_pics overlays fall back to the preset section captured before apply_drafted_lead. A sentence match_pairs
    section built from drafted pairs (msengine.g_sentence_match) is rebuilt from the preset without those pairs."""
    import copy
    for i, sec in enumerate(secs):
        if not isinstance(sec, dict) or not section_errors(sec):
            continue
        if sec.get("type") == "label_pics":
            prev = next((b for b in before if isinstance(b, dict) and b.get("type") == "label_pics"
                         and not section_errors(b)), None)
            if prev is not None:
                secs[i] = copy.deepcopy(prev)
            continue
        if sec.get("type") == "match_pairs" and sec.get("kind") == "sentence":
            clean = copy.deepcopy(activity)
            prm = dict(clean.get("params") or {}) if isinstance(clean.get("params"), dict) else {}
            for k in ("pairs", "sentences", "items"):
                prm.pop(k, None)
            clean["params"] = prm
            try:
                new = E.g_sentence_match(E.Ctx(rng, band, P, theme, clean),
                                         sec.get("title") or "<b>Read</b> each sentence. Draw a line to its picture.")
            except Exception:
                continue
            for k in ("span", "num", "wide"):
                if k in sec:
                    new[k] = sec[k]
            if not section_errors(new):
                secs[i] = new
    return secs


def apply_drafted_lead(activity: dict, secs: list[dict]) -> bool:
    """Put the drafted params into the page's lead section, so the content the draft wrote is what prints.

    Only the lead section is rewritten, and only when the drafted data fits that section's shape; anything that does not
    fit leaves the generated section as it was (the page is validated afterwards either way)."""
    prm = activity.get("params") if isinstance(activity.get("params"), dict) else {}
    if not prm or not secs:
        return False
    t = str(activity.get("type") or "")
    lead = secs[0]
    items = [x for x in (prm.get("items") or []) if isinstance(x, dict)]
    try:
        if t == "label_picture" and items:
            labels: dict[str, str] = {}
            for x in items:
                art = x.get("art")
                if not _pic_ok(art) or art in labels:
                    continue
                lab = label_pic_label(art, x.get("word") or x.get("answer"))
                if lab is None or lab in labels.values():
                    continue          # v_label_pics would refuse it: never inject it
                labels[art] = lab
            pics = list(labels)[:6]
            if len(pics) >= 2:
                idx = next((i for i, s in enumerate(secs) if s.get("type") == "label_pics"), None)
                if idx is not None:
                    secs[idx] = dict(secs[idx], pics=pics, labels={p: labels[p] for p in pics}, cols=2, size=34)
                    if idx != 0:
                        secs.insert(0, secs.pop(idx))
                    return True
        if t in ("count_and_write",) and lead.get("type") == "count_write":
            its = [{"obj": x["art"], "n": int(x["count"])} for x in items if _pic_ok(x.get("art")) and isinstance(x.get("count"), int) and 1 <= x["count"] <= 10]
            if len(its) >= 2:
                lead["items"] = its[:3]; return True
        if t == "count_and_circle" and lead.get("type") == "count_circle":
            its = []
            for x in items:
                ch = [c for c in (x.get("choices") or []) if isinstance(c, int)]
                if _pic_ok(x.get("art")) and isinstance(x.get("count"), int) and x["count"] in ch and len(ch) >= 2:
                    its.append({"obj": x["art"], "n": x["count"], "choices": ch[:3]})
            if len(its) >= 2:
                # Two rows fit the half-width lead box; a third overflows and clips the pictures.
                lead["items"] = its[:2]; return True
        if t == "subtraction_crossout" and lead.get("type") == "take_away":
            its = [{"obj": x["art"], "n": int(x["total"]), "k": int(x["take_away"])}
                   for x in items if _pic_ok(x.get("art")) and isinstance(x.get("total"), int) and isinstance(x.get("take_away"), int)
                   and 0 < x["take_away"] < x["total"] <= 10]
            if len(its) >= 2:
                # Two problems fit the half-width lead box; a third overflows the box and clips the icons.
                lead["items"] = its[:2]; return True
        if t == "addition_pictures" and lead.get("type") == "add_pictures":
            its = [{"obj": x["art"], "a": int(x["a"]), "b": int(x["b"])}
                   for x in items if _pic_ok(x.get("art")) and isinstance(x.get("a"), int) and isinstance(x.get("b"), int)
                   and x["a"] > 0 and x["b"] > 0 and x["a"] + x["b"] <= 20]
            if len(its) >= 2:
                # Two problems fit the half-width lead box; a third overflows the box and clips the icons.
                lead["items"] = its[:2]; return True
        if t == "ten_frames" and lead.get("type") == "ten_frame":
            ns = [x["count"] for x in items if isinstance(x.get("count"), int) and 1 <= x["count"] <= 10]
            if len(ns) >= 2:
                # Two frames fit the lead box. Read mode keeps the drafted count-and-write task.
                lead["rows"] = [{"n": n, "mode": "read"} for n in ns[:2]]
                return True
        if t == "number_bonds" and lead.get("type") == "number_bond":
            bonds = []
            for x in items:
                w, p1, p2 = x.get("whole"), x.get("part1"), x.get("part2")
                miss = str(x.get("missing") or "")
                if isinstance(p1, int) and isinstance(p2, int):
                    w = p1 + p2 if not isinstance(w, int) else w
                if not (isinstance(w, int) and isinstance(p1, int)) and isinstance(w, int) and isinstance(p2, int):
                    p1 = w - p2
                if isinstance(w, int) and isinstance(p1, int) and 0 < p1 < w <= 20:
                    blank = "whole" if miss == "whole" else (1 if miss == "part2" else 0)
                    bonds.append({"whole": w, "parts": [p1, w - p1], "blank": blank})
            if len(bonds) >= 2:
                lead["items"] = bonds[:2]; return True
        if t == "missing_numbers" and lead.get("type") == "missing_number":
            rows = []
            for r in prm.get("rows") or []:
                if not isinstance(r, list) or len(r) < 3:
                    continue
                known = [(i, v) for i, v in enumerate(r) if isinstance(v, int)]
                if len(known) < 2:
                    continue
                (i0, v0), (i1, v1) = known[0], known[1]
                if (v1 - v0) % (i1 - i0):
                    continue
                step = (v1 - v0) // (i1 - i0)
                start = v0 - i0 * step
                if step < 1 or any(isinstance(v, int) and v != start + i * step for i, v in enumerate(r)):
                    continue
                blanks = [i for i, v in enumerate(r) if v is None]
                if blanks:
                    rows.append({"start": start, "step": step, "n": len(r), "blanks": blanks})
            if len(rows) >= 2:
                lead["rows"] = rows[:3]; return True
        if t in ("letter_sound_write", "beginning_sound"):
            idx = next((i for i, s in enumerate(secs) if s.get("type") == "beginning_sound" and s.get("mode") == "write"), None)
            pics = [x["art"] for x in items if _pic_ok(x.get("art"))]
            pics = list(dict.fromkeys(pics))
            if idx is not None and len(pics) >= 3:
                secs[idx] = dict(secs[idx], items=[{"obj": p} for p in pics[:4]])
                return True
        if t == "syllable_clap":
            idx = next((i for i, s in enumerate(secs) if s.get("type") == "clap"), None)
            pics = [x["art"] for x in items if _pic_ok(x.get("art"))]
            pics = list(dict.fromkeys(pics))
            syl_of = {}
            for x in items:
                n_ = x.get("syllables", x.get("count", x.get("claps")))
                if isinstance(n_, int) and 1 <= n_ <= 4 and x.get("art"):
                    syl_of[x["art"]] = n_
            if idx is not None and len(pics) >= 3 and isinstance(secs[idx].get("items"), list):
                old = secs[idx]["items"]
                if old and isinstance(old[0], dict) and "obj" in old[0]:
                    new_items = []
                    for i, p in enumerate(pics[:len(old)]):
                        it_ = dict(old[i % len(old)], obj=p)
                        it_.pop("syllables", None)
                        if p in syl_of:
                            it_["syllables"] = syl_of[p]
                        new_items.append(it_)
                    secs[idx] = dict(secs[idx], items=new_items)
                    return True
    except (KeyError, TypeError, ValueError):
        return False
    return False


def _short_words(P, k: int, rng, maxlen: int = 6) -> list[str]:
    names = [TH.NAMES[p] for p in P.pool if p in TH.NAMES]
    names = list(dict.fromkeys(n for n in names if n.isalpha() and n.islower() and 3 <= len(n) <= maxlen))
    if len(names) < k:
        names += [n for n in ("cat", "sun", "hat", "cup", "dog") if n not in names]
    return rng.sample(names, k)


def _drafted_words(activity: dict, key: str, field: str, maxlen: int) -> list[str]:
    prm = activity.get("params") if isinstance(activity.get("params"), dict) else {}
    out = []
    for x in prm.get(key) or []:
        w = x.get(field) if isinstance(x, dict) else x
        w = " ".join(str(w or "").split())
        if w and len(w) <= maxlen and w not in out:
            out.append(w)
    return out


def task_lead(activity: dict, secs: list[dict], rng, band: str, P, family: str) -> list[dict]:
    """Put the section that does the activity type's own task first (task_contract.MS_LEAD).

    Several types share one preset, so find_and_color used to open with matching, shape_hunt with tracing and
    trace_and_copy_words with coloring a sight word. The approved blueprint names the type's own task."""
    t = str(activity.get("type") or "")
    if not secs or len(secs) < 2 or family in ("science", "reading", "custom"):
        return secs
    prm = activity.get("params") if isinstance(activity.get("params"), dict) else {}

    def first(pred):
        i = next((k for k, s in enumerate(secs) if pred(s)), None)
        if i:
            secs.insert(0, secs.pop(i))
        return i is not None

    def replace_lead(new, drop):
        i = next((k for k, s in enumerate(secs) if drop(s)), len(secs) - 2)
        secs.pop(i)
        secs.insert(0, new)

    is_ = lambda ty: (lambda s: s.get("type") == ty)  # noqa: E731
    if t == "find_and_color":
        first(is_("pic_find"))
        if secs[0].get("type") == "pic_find":
            secs[0]["title"] = "<b>Find and color</b> every picture that is the same as the first one."
    elif t == "shape_hunt":
        first(is_("shape_find"))
    elif t == "digraph_sort":
        first(is_("sort_cols"))
    elif t == "blends_cvce":
        first(is_("word_blank"))
    elif t == "fill_in_the_blank":
        first(is_("fill_sentence"))
    elif t == "picture_sentence":
        first(is_("picture_sentence"))
    elif t == "fix_sentence":
        first(lambda s: s.get("type") == "sentence_build" and "Fix" in str(s.get("title")))
    elif t == "letter_sound_write":
        first(lambda s: s.get("type") == "beginning_sound" and s.get("mode") == "write")
    elif t == "clock_time" and str(prm.get("mode") or "").lower() == "draw":
        first(is_("clock_draw"))
    elif t == "number_line_jumps":
        first(is_("missing_number"))
    elif t == "read_bar_graph":
        i = next((k for k, s in enumerate(secs) if s.get("type") == "bar_graph"), None)
        if i:
            secs[:] = secs[i:] + secs[:i]
    elif t == "bigger_smaller":
        ask0 = str(prm.get("ask") or "bigger").lower()
        asks = {str(it.get("ask") or ask0).lower() for it in (prm.get("items") or []) if isinstance(it, dict)} or {ask0}
        ctx = E.Ctx(rng, band, P, getattr(P, "theme", "everyday"), activity)
        if asks == {"smaller"}:
            lead = E.g_size_order(ctx, "<b>Circle</b> the smallest one.", ask="smallest", n=2)
        elif asks == {"bigger"}:
            lead = E.g_size_order(ctx, "<b>Circle</b> the biggest one.", ask="biggest", n=2)
        else:
            lead = E.g_size_order(ctx, "<b>Circle</b> the one the word asks for.", ask="either", n=2)
        other = E.g_size_order(ctx, "<b>Circle</b> the one the word asks for.", ask="either", n=2)
        secs[:] = [lead, other] + secs[2:]
    elif t == "sentence_starter":
        st = " ".join(str(prm.get("starter") or prm.get("prompt") or "").split()).rstrip("._ ")
        w = _short_words(P, 2, rng, 8)
        starters, samples = ["I like", "I can see"], [f"my {w[0]}.", MS.a_an(f"a {w[1]}.")]
        if st and len(st) <= 16:
            tails = []
            for s in prm.get("sample_sentences") or []:
                s = " ".join(str(s or "").split())
                if s.lower().startswith(st.lower() + " ") and len(s) - len(st) <= 16:
                    tails.append(s[len(st) + 1:])
            if len(tails) < 2:
                for x in prm.get("words") or []:
                    x = " ".join(str((x.get("word") if isinstance(x, dict) else x) or "").split())
                    if x and len(x) <= 14 and x + "." not in tails:
                        tails.append(x + ".")
            if len(tails) >= 2:
                starters, samples = [st, st], tails[:2]
        replace_lead({"type": "write_lines", "title": "<b>Finish</b> each sentence starter.", "lines": 2,
                      "numbered": False, "starters": starters, "samples": samples}, is_("trace_write"))
    elif t == "trace_sentences":
        words = _short_words(P, 3, rng, 7)
        drafted = _drafted_words(activity, "sentences", "sentence", 22)
        sents = drafted[:3] if len(drafted) >= 2 else [MS.a_an(f"I see a {words[0]}."), f"I like the {words[1]}.", f"Look at my {words[2]}."]
        copy_ = bool(prm.get("copy", False))
        if copy_:
            sents = sents[:2]
        lead = {"type": "trace_big", "title": "<b>Trace</b> each sentence. <b>Copy</b> it." if copy_ else "<b>Trace</b> each sentence.",
                "items": [{"text": s} for s in sents], "write": copy_, "fs": 18, "cols": 1, "rows_layout": "stack" if copy_ else True}
        replace_lead(lead, lambda s: s.get("type") in ("trace_write", "trace_big"))
    elif t in ("trace_words", "trace_and_copy_words"):
        copy_ = t == "trace_and_copy_words"
        if family == "letters" and not copy_:
            return secs
        if family not in ("letters", "prek_words", "sight_words"):
            return secs
        drafted = [w for w in _drafted_words(activity, "words", "word", 8) if w.replace(" ", "").isalpha()]
        words = drafted[:3] if len(drafted) >= 2 else _short_words(P, 3, rng)
        if family == "sight_words":
            i = next((k for k, s in enumerate(secs) if s.get("type") == "trace_write"), None)
            if i is not None and len(drafted) < 2:
                words = list(secs[i]["words"])
            drop = is_("trace_write")
        else:
            drop = is_("trace_big")
        lead = {"type": "trace_big", "title": "<b>Trace</b> each word. <b>Copy</b> it." if copy_ else "<b>Trace</b> each word.",
                "items": [{"text": w} for w in words], "write": copy_, "fs": 26 if copy_ else 30, "cols": 1, "rows_layout": True}
        replace_lead(lead, drop)
    elif t == "label_picture":
        first(is_("label_pics"))
    return secs


def spec_for(activity: dict, content: dict, index: int, family: str, seed: int, brand: str = "Oak & Wonder Studio") -> dict:
    band = band_of(content.get("grade") or content.get("grades"))
    theme = TH.detect(content.get("title", ""), content.get("term", ""), content.get("slug", ""), content.get("theme", ""))
    from .common import StoreRandom
    rng = StoreRandom(random.Random(seed))      # Step 2: word/picture samples favour this store's slice
    # pictures drawn for THIS product (its art plan) belong to its theme by construction; the activity's own come first
    def usable(names):    # generic names -> the theme's picture; shared files that show the wrong thing are dropped
        out = [TH.resolve(n, theme) if _from_shared(n) else n for n in names]
        return [n for n in dict.fromkeys(out) if _exists(n) and not (n in TH.MISLABELED and n not in TH.MISLABELED_OK and _from_shared(n))]
    own = usable(_art_names([activity.get("params") or {}, activity.get("art") or ""]))
    product = usable(_art_names([a.get("params") or {} for a in content.get("activities") or []]))
    if theme != "everyday":
        # A themed product's art plan also holds generic partner pictures (a cat or a sun drawn for a rhyme). Those are not
        # theme pictures: on a Black History / MLK page they made the activities look like any everyday packet.
        own = [n for n in own if _theme_fit(n, theme)]
        product = [n for n in product if _theme_fit(n, theme)]
    shows_wrong = lambda n: n in TH.MISLABELED and n not in TH.MISLABELED_OK and n not in product   # noqa: E731  (mstheme.check refuses these)
    P = _Pics([n for n in dict.fromkeys(TH.available(theme, MS.CLIP_DIRS) + product) if not shows_wrong(n)], rng,
              [n for n in sorted(TH.NEUTRAL | (TH.PARTNER_NEUTRAL if family not in RECIPES and family != "reading" else set()))
               if _exists(n) and not shows_wrong(n)],
              first=own)     # the legacy recipe presets keep their original picture rules
    P.theme, P.band = theme, band
    P.theme_sents = _ThemeSents(theme, band, StoreRandom(random.Random(seed ^ 0x5E47), "sentences")) or None
    if family == "custom":
        return _custom_spec(activity, theme, brand, product)
    science_pics: list[str] = []
    own_sections = section_override(activity.get("sections"))
    if family == "science":
        from . import msscience as SCI
        secs = SCI.sections_for(activity, rng, band)
        science_pics = SCI.pictures_in(secs)
    elif family == "reading":
        secs = r_reading(rng, band, P, activity, theme)
        if activity.get('type') == 'story_retell':
            order = secs.pop(3)
            order['wide'] = True
            order['title'] = '<b>Number</b> the events 1, 2, 3. Tell the story.'
            secs = [secs[0], order, secs[1], secs[2], dict(secs[-1], sample=secs[0]['lines'][-1],
                    title='<b>Draw</b> the last event. <b>Write</b> about it.')]
    elif family in RECIPES and not own_sections:
        at = str(activity.get("type") or "")
        secs = RECIPES[family](rng, band, P)
        if band == 'k' and at == 'read_and_match':
            pictures = _nouns(P, 3)
            nouns = [TH.NAMES[x] for x in pictures]
            if len(set(nouns)) != 3:
                raise ValueError('Need three distinct picture names')
            pairs = rng.choice([[1,2,0],[2,0,1],[2,1,0]])
            lead = dict(type='match_pairs', kind='sentence', wide=True, left_w=230, right_w=90,
                        title='<b>Read</b> each sentence. Draw a line to its picture.', row_h=42, size=30,
                        left=[f'I see the {n}.' for n in nouns], pairs=pairs,
                        right=[dict(obj=pictures[pairs.index(j)]) for j in range(3)])
            secs = [lead] + secs[:4]
        if band == 'k' and at == 'fill_in_the_blank':
            secs[0],secs[1] = secs[1],secs[0]
        if FAMILY.get(at) == family or (FAMILY.get(at) == "addition" and family == "subtraction"):
            secs = _focus(at, rng, band, P, secs)     # the type's own lead block (only inside its own family)
        if at in COUNTING_SKILL_TYPES and family in ("counting", "number_writing"):
            secs = skill_true_counting(at, secs, rng, band, P)   # Step 3: each early-number type gets its own layout
    else:
        secs = E.build_sections(family, E.Ctx(rng, band, P, theme, activity), own_sections)
    if not own_sections:
        secs = task_lead(activity, secs, rng, band, P, family)
        import copy
        _preset_secs = copy.deepcopy(secs)
        apply_drafted_lead(activity, secs)
        guard_drafted_overlays(activity, secs, _preset_secs, rng, band, P, theme)
    tag, bl, br, line, motto = META[family]
    if band == 'k' and activity.get('type') == 'read_and_match':
        tag, bl, br, line, motto = META['reading']
        bl, br = 'Read each line!', 'Find its picture!'
    if activity.get("type") == "bigger_smaller" and not own_sections:
        tag, bl, br, line, motto = META["size"]
    bl, br = E.bv(bl, band), E.bv(br, band)                 # a header line may differ per grade band
    layout = "single" if (family in E.SKILLS and E.layout_of(family, activity) == "single") or activity.get("layout") == "single" else "multi"
    if layout == "single" and len(secs) != 1:
        raise ValueError(f"single-puzzle layout needs exactly one section, got {len(secs)}")
    side = TH.SIDE_ICON.get(theme, "star")
    if not any((Path(d) / f"{side}.png").is_file() for d in MS.CLIP_DIRS): side = "star"
    title = page_title(activity, family, theme)
    if (band == 'k' and activity.get('type') in ('story_retell', 'reading_comprehension')
            and title == f"{TH.LABEL.get(theme, '')} {FAMILY_TITLE[family]}".strip()):
        # only a page without a usable title of its own gets the K skill title; an approved activity title is kept
        title = 'First, Next, Last' if activity['type']=='story_retell' else 'Read and Answer'
    if science_pics:
        # science content pictures are chosen for the science skill, so they belong to this product's art
        product = list(dict.fromkeys(list(product) + science_pics))
    pool = set(P.pool)
    drawn = {p for _, p in TH.spec_pictures({"rows": _rows_preview(secs)})}
    used = set(P.used_neutral) | {p for p in drawn if p not in pool and p not in TH.BRAND_ART and p not in TH.sequence_frames(theme)}
    neutral = sorted(p for p in used if theme != "everyday" or p not in TH.allowed(theme))
    return {"title": title, "brand": brand, "theme": theme, "family": family, "product_art": product, "neutral_pictures": neutral,
            "header": {"title": title, "tagline": tag, "mascot": "mascot_owl_point", "mascot_h": 122,
                       "bubble_left": bl, "bubble_right": br, "side_icon": side,
                       "decor": _decor(theme, TH.subject_for(family, str(activity.get("type") or "")), side)},
            "layout": layout,
            "rows": (_rows_single(secs) if layout == "single" else _rows(secs)) + [{"h": 44, "sections": [{"span": 12, "type": "badge", "icon": "star", "head": "Well Done!", "line": line}]}],
            "footer": {"icon": "acorn", "motto": motto}}


def _custom_spec(activity: dict, theme: str, brand: str, product: list) -> dict:
    """A custom_svg activity whose title names no skill: its own drawing in ONE box inside the same template."""
    p = activity.get("params") or {}
    tag, bl, br, line, motto = META["custom"]
    title = TH.pretty_title(activity.get("title") or "Activity")[:38]
    side = TH.SIDE_ICON.get(theme, "star")
    if not _exists(side): side = "star"
    sec = {"type": "custom_art", "title": esc_title(activity.get("instructions") or activity.get("skill") or "Do the activity."),
           "svg": p.get("base_svg", ""), "answer_svg": p.get("answer_svg", ""), "viewbox": p.get("viewbox", "40 140 736 860"), "span": 12, "num": 1}
    return {"title": title, "brand": brand, "theme": theme, "family": "custom", "custom": True, "product_art": product, "neutral_pictures": [],
            "header": {"title": title, "tagline": tag, "mascot": "mascot_owl_point", "mascot_h": 122, "bubble_left": bl, "bubble_right": br, "side_icon": side,
                       "decor": _decor(theme, TH.subject_for(None, str(activity.get("type") or "")), side)},
            "rows": [{"flex": 1, "sections": [sec]}, {"h": 44, "sections": [{"span": 12, "type": "badge", "icon": "star", "head": "Well Done!", "line": line}]}],
            "footer": {"icon": "acorn", "motto": motto}}


def esc_title(t: str) -> str:
    from .common import esc
    return esc(str(t))


AVOID_SALTS = 16          # Step 2: deterministic re-plans tried when a page repeats another store's delivered page


def plan(activity: dict, content: dict, index: int = 0, brand: str = "Oak & Wonder Studio", tries: int = 40, salt: int = 0,
         avoid_others: bool = True) -> dict | None:
    """A validated multi-section spec for this activity page, or None when no family covers its type.

    Step 2: before anything is rendered, if the page planned from `salt` repeats a page another store already
    delivered (corpus delivered-page registry), the salt advances deterministically (up to AVOID_SALTS times) to a
    section combo / item set that does not. If every attempt still collides, the first valid plan is kept and the
    rendered repeat gate decides later."""
    first = _plan_valid(activity, content, index, brand, tries, salt)
    if not first or not avoid_others:
        return first
    try:
        from . import corpus as CO
        others = CO.other_store_pages(content)
        if not others:
            return first
        exact = CO.registry_collision(activity, first, others)
        if not exact and not CO.registry_near_collision(activity, first, others):
            return first
        fallback = None          # first variant with no exact repeat, even if still "similar"
        for adv in range(1, AVOID_SALTS + 1):
            try:
                cand = _plan_valid(activity, content, index, brand, tries, salt + adv)
            except ValueError:
                continue
            if not cand or CO.registry_collision(activity, cand, others):
                continue
            if not CO.registry_near_collision(activity, cand, others):
                return cand
            if fallback is None:
                fallback = cand
        if exact and fallback is not None:
            return fallback
    except Exception:  # noqa: BLE001 - avoidance must never break planning
        return first
    return first


def _plan_valid(activity: dict, content: dict, index: int = 0, brand: str = "Oak & Wonder Studio", tries: int = 40, salt: int = 0) -> dict | None:
    """The first valid plan from this salt (the original plan() body)."""
    band = band_of(content.get("grade") or content.get("grades"))
    fam = family_for(activity, band)
    if fam is None:
        return None
    from .common import store_identity
    # the store is part of the seed: two stores building the same slug/page get different numbers, words and pictures
    store = store_identity(content.get("store_id") or None)
    base = zlib.crc32(f'{store}|{content.get("slug", "")}|{index}|{activity.get("title", "")}|'.encode()) + salt * 104729
    last = []
    for t in range(tries):
        try:
            spec = spec_for(activity, content, index, fam, base + t * 7919, brand)
        except (ValueError, IndexError, KeyError) as e:
            last = [str(e)]; continue
        last = MS.validate(spec)
        if not last:
            return spec
    raise ValueError(f"page {index + 1} ({fam}): no valid plan: " + "; ".join(last[:4]))


TALL.update({k: v for k, v in E.TALL.items() if k not in TALL})
# the recipe families are presets of the same engine; the engine's declarative presets join the title/header tables
for _f, _fn in RECIPES.items():
    E.SKILLS.setdefault(_f, {"title": FAMILY_TITLE[_f], "rx": FAMILY_RX[_f], "meta": META[_f], "recipe": _fn})
E.SKILLS.setdefault("reading", {"title": FAMILY_TITLE["reading"], "rx": FAMILY_RX["reading"], "meta": META["reading"], "recipe": "reading"})
for _sk, _d in E.SKILLS.items():
    META.setdefault(_sk, _d["meta"]); FAMILY_TITLE.setdefault(_sk, _d["title"]); FAMILY_RX.setdefault(_sk, _d["rx"])
META["custom"] = (["Look", "Think", "Do", "Grow"], "Let's do it!", "Take your time!", "You are a superstar!", "Little hoots … Big thinkers")
FAMILY_TITLE["custom"] = "Activity"; FAMILY_RX["custom"] = r"."


def summary(spec: dict) -> list[str]:
    return [f'{s["num"]}. {s["type"]}' for r in spec["rows"] for s in r["sections"] if "num" in s]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="plan multi-section page specs for a content.json")
    ap.add_argument("content"); ap.add_argument("--out"); ap.add_argument("--render", action="store_true")
    a = ap.parse_args(argv)
    cp = Path(a.content); C = json.loads(cp.read_text(encoding="utf-8"))
    MS.add_art_dir(cp.parent / C.get("art_dir", "art/clean"))
    out = Path(a.out) if a.out else cp.parent / "pages"
    out.mkdir(parents=True, exist_ok=True)
    rc = 0
    for i, act in enumerate(C["activities"]):
        try:
            spec = plan(act, C, i)
        except ValueError as e:
            print(f"p{i + 1}: REFUSED {e}"); rc = 1; continue
        if spec is None:
            print(f"p{i + 1}: {act.get('type')} keeps its own renderer"); continue
        f = out / f"a{i + 1:02d}.json"; f.write_text(json.dumps(spec, indent=1, ensure_ascii=False), encoding="utf-8")
        line = f"p{i + 1}: {spec['family']} / {spec['theme']}: " + ", ".join(summary(spec))
        if a.render:
            r = MS.build(f, out / f"a{i + 1:02d}")
            line += f"  -> problems: {r['problems']}"
            rc |= bool(r["problems"])
        print(line)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())


# ---------------------------------------------------------------- packet-level page titles
# Generic titles the planner/writer leave behind: "<Picture> Page" / "<Picture> Rhyme Page" (blueprints._retitle falls back
# to "{A} Page"), and the theme + skill fallback above ("100th Day Sight Words"). They say nothing about the activity.
_GENERIC_PAGE = re.compile(r"^(?:[\w'’-]+\s+){0,2}page$", re.I)

# Real activity titles per skill family, in order of preference ({T} = theme label such as "100th Day").
ACTIVITY_TITLES = {
    "rhyme": ["Find the Rhyming Words", "Match the Rhyming Words", "Circle the Rhyming Pairs", "Rhyme Time: {T} Words"],
    "sight_words": ["Find and Write Sight Words", "Read and Trace Sight Words", "Sight Word Hunt", "{T} Sight Word Practice"],
    "cvc": ["Read and Build CVC Words", "Blend and Match CVC Words", "CVC Word Practice", "{T} CVC Word Fun"],
    "word_search": ["{T} Word Search", "Word Search Challenge", "Find the Hidden Words"],
    "beginning_sounds": ["Circle the Beginning Sounds", "Write the Beginning Sounds", "Beginning Sound Practice"],
    "sentences": ["Build and Write Sentences", "Write About the Pictures", "Sentence Practice"],
    "category_sort": ["Sort the Pictures", "Circle and Sort", "Sorting Practice"],
    "syllables": ["Clap the Syllables", "Count the Syllables", "Syllable Practice"],
    "reading": ["Read and Answer", "Read the Story", "Story Time: Read and Think", "{T} Story Time"],
    "writing": ["Write About It", "Draw and Write", "{T} Writing Time"],
    "sudoku": ["Picture Sudoku Challenge", "Solve the Sudoku", "{T} Sudoku Fun"],
    "crossword": ["Picture Crossword", "Solve the Crossword", "{T} Crossword Fun"],
    "word_scramble": ["Unscramble the Words", "Mixed-Up Words", "{T} Word Scramble Fun"],
    "secret_code": ["Crack the Secret Code", "Decode the Message", "{T} Code Breaker"],
    "hidden_pictures": ["Find the Hidden Pictures", "Hidden Picture Hunt", "{T} Seek and Find"],
    "spot_difference": ["Spot the Differences", "Find What Changed", "{T} Look Closely"],
    "logic_puzzle": ["Solve the Logic Puzzle", "Think It Through", "{T} Thinking Puzzle"],
    "mazes": ["Find the Way Through", "Solve the Maze", "{T} Maze Adventure"],
    "color_code": ["Solve and Color", "Color by Code", "{T} Mystery Picture"],
    "dot_to_dot": ["Connect the Dots", "Dot to Dot Fun", "{T} Dot to Dot Picture"],
    "addition": ["Add It Up", "Count and Add", "{T} Addition Fun"],
    "subtraction": ["Take Away and Solve", "Count Back to Subtract", "{T} Subtraction Fun"],
    "counting": ["Count and Compare", "How Many Do You See?", "{T} Counting Fun"],
    "number_writing": ["Count and Write the Numbers", "Write the Numbers", "{T} Number Practice"],
    "patterns": ["What Comes Next?", "Finish the Pattern", "{T} Pattern Fun"],
    "shapes": ["Find and Color the Shapes", "Shape Hunt", "{T} Shape Fun"],
    "graphs": ["Count and Graph", "Read the Graph", "{T} Graphing Fun"],
    "measurement": ["Measure and Compare", "How Long Is It?", "{T} Measuring Fun"],
    "money": ["Count the Coins", "How Much Money?", "{T} Money Fun"],
    "time": ["What Time Is It?", "Read the Clocks", "{T} Clock Practice"],
    "place_value": ["Count the Tens and Ones", "Build the Number", "{T} Place Value Fun"],
    "arrays": ["Count the Rows", "Build the Arrays", "{T} Array Fun"],
    "word_problems": ["Read and Solve", "Solve the Story Problems", "{T} Story Problems"],
    "size": ["Big or Small?", "Compare the Sizes", "{T} Size Sort"],
    "position": ["Where Is It?", "Above, Below, Beside", "{T} Position Words Fun"],
    "matching": ["Find the Match", "Same or Different?", "{T} Matching Fun"],
    "sequencing": ["Put It in Order", "What Happens Next?", "{T} Story Order"],
    "labels": ["Label the Picture", "Name the Parts", "{T} Labeling Fun"],
    "prek_words": ["Read the Picture Words", "Picture Word Match", "{T} Picture Words"],
    "blends": ["Blend and Read", "Find the Blends", "{T} Blends Fun"],
    "digraphs": ["Find the Digraphs", "Read and Sort Digraphs", "{T} Digraph Fun"],
    "cvce": ["Add the Magic e", "Read Magic e Words", "{T} Magic e Fun"],
    "vowel_teams": ["Find the Vowel Teams", "Read and Sort Vowel Teams", "{T} Vowel Team Fun"],
    "compounds": ["Build Compound Words", "Put the Words Together", "{T} Compound Word Fun"],
}


def _titles_for(family: str) -> list[str]:
    """Every family has real titles: its own list, else ones built from its skill name."""
    if family in ACTIVITY_TITLES: return ACTIVITY_TITLES[family]
    ft = FAMILY_TITLE.get(family) or "Activity"
    return [f"{ft} Challenge", f"Let's Practice {ft}", f"{{T}} {ft} Fun"]


def _title_tokens(title: str, theme_label: str = "") -> frozenset:
    stop = {"the", "a", "an", "of", "and", "to", "with", "more", "my"}
    theme = set(re.findall(r"[a-z]+|\d+", theme_label.lower()))
    return frozenset(w for w in re.findall(r"[a-z]+|\d+", str(title or "").lower())
                     if w not in stop and len(w) > 1 and w not in theme)


def near_duplicate_title(a: str, b: str, theme_label: str = "") -> bool:
    """Two titles a buyer reads as the same page: the same meaningful words once the theme and 'more' are dropped, or a
    one-letter difference such as 'Circle the C ...' / 'Circle the G ...'."""
    ta, tb = _title_tokens(a, theme_label), _title_tokens(b, theme_label)
    if ta and ta == tb:
        return True
    strip = lambda t: re.sub(r"\s+", " ", re.sub(r"\b[a-z]\b", "", str(t).lower())).strip()
    return bool(a) and strip(a) == strip(b)


def is_generic_title(title: str, family: str, theme_label: str) -> bool:
    t = re.sub(r"\s+", " ", str(title or "")).strip()
    if not t or _GENERIC_PAGE.match(t):
        return True
    if theme_label and re.fullmatch(rf"{re.escape(theme_label)} (practice|activity|activities|worksheet|fun|page)", t, re.I):
        return True             # "Black History Month Practice" says nothing about the page
    if re.search(r"_|\b(black|lunar|hundredth)[-_ ](history|new|day)\b(?! month| year)", t, re.I):
        return True             # a theme key leaked into the title
    fam = FAMILY_TITLE.get(family, "")
    return bool(fam) and t.lower() in (f"{theme_label} {fam}".strip().lower(), fam.lower())


def retitle_packet(specs: dict, theme_of=None) -> list[str]:
    """Give every page of one packet a real, distinct title. `specs` is {activity index: spec}; each spec's "title" and
    header title are changed in place. Returns a note per change.

    1. A generic title ("Star Rhyme Page", "100th Day Sight Words") becomes an activity title for its skill family.
    2. A title that is a near-duplicate of an earlier page's title is replaced the same way."""
    notes = []
    order = sorted(specs)
    kept: list[str] = []
    label = ""
    for i in order:
        sp = specs[i]
        label = TH.LABEL.get(sp.get("theme", ""), "") or label
    for i in order:
        sp = specs[i]
        fam = sp.get("family", "")
        cur = sp.get("title", "")
        if TH.pretty_title(cur) != cur:
            notes.append(f"page {i + 4} '{cur}' -> '{TH.pretty_title(cur)}' (theme key in title)")
            cur = sp["title"] = TH.pretty_title(cur)
            if isinstance(sp.get("header"), dict): sp["header"]["title"] = cur
        why = ""
        if is_generic_title(cur, fam, label):
            why = "generic title"
        elif any(near_duplicate_title(cur, k, label) for k in kept):
            why = "near-duplicate title"
        if why:
            cands = [c.replace("{T}", label).replace("  ", " ").strip() for c in _titles_for(fam)]
            cands += [f"{c} Practice" for c in cands]
            new = next((c for c in cands if c and not is_generic_title(c, fam, label)
                        and not any(near_duplicate_title(c, k, label) for k in kept)), None)
            if new and new != cur:
                notes.append(f"page {i + 4} '{cur}' -> '{new}' ({why})")
                sp["title"] = new
                if isinstance(sp.get("header"), dict):
                    sp["header"]["title"] = new
        kept.append(sp.get("title", ""))
    return notes


# ---------------------------------------------------------------- Step 3: skill-vs-blueprint alignment
# Each planned activity type -> the section type(s) that prove the page delivers that skill. The lead section (section 1)
# must be one of them; a page that silently fell back to an unrelated generic layout is reported before rendering.
SKILL_SECTIONS = {
    "trace_numbers": {"trace_big"},
    "count_and_circle": {"count_circle"},
    "count_and_write": {"count_write"},
    "ten_frames": {"ten_frame"},
    "compare_quantities": {"circle_more", "compare_numbers"},
    "bigger_smaller": {"size_order"},
    "missing_numbers": {"missing_number"},
    "number_order": {"missing_number"},
    "addition_pictures": {"add_pictures"},
    "number_bonds": {"number_bond"},
    "subtraction_crossout": {"take_away"},
    "tens_ones": {"place_value"},
    "clock_time": {"clock_read", "clock_draw"},
    "label_picture": {"label_pics"},
    "read_and_match": {"match_pairs", "sentence_pick"},
    "syllable_clap": {"clap"},
    "letter_sound_write": {"beginning_sound"},
    "beginning_sound": {"beginning_sound"},
    "category_sort": {"sort_cols"},
    "reading_comprehension": {"read_passage"},
    "story_retell": {"read_passage", "story_order"},
    "sequence_123": {"order_steps"},
    "pattern_ab": {"pattern"},
    "living_nonliving": {"sort_cols"},
    "weather_seasons": {"match_pairs"},
    "five_senses": {"match_pairs"},
    "animal_habitats": {"match_pairs"},
    "plant_parts": {"label_pics"},
    "sink_float": {"sort_cols"},
    "plant_life_cycle": {"order_steps"},
}

from . import task_contract as _TC  # noqa: E402
for _t, (_leads, _d) in _TC.MS_LEAD.items():
    SKILL_SECTIONS.setdefault(_t, set(_leads))


def section_types(spec: dict) -> list[str]:
    return [s.get("type") for r in spec.get("rows") or [] for s in r.get("sections") or [] if "num" in s]


def skill_alignment_problem(activity: dict, spec: dict | None, band: str = "k") -> str:
    """'' when the rendered page leads with the skill its activity type promises, else the reason."""
    t = str((activity or {}).get("type") or "")
    need = SKILL_SECTIONS.get(t)
    if not need or not spec:
        return ""
    # PreK label_picture is a tracing/label page that still leads with label_pics; read_and_match is K/1st only.
    got = section_types(spec)
    if not got:
        return f"{t}: the page has no sections"
    if got[0] not in need:
        return (f"skill mismatch: {t} promises {', '.join(sorted(need))} but the page leads with '{got[0]}' "
                f"(sections: {', '.join(got)})")
    if not (set(got) & need):
        return f"skill mismatch: {t} has no {', '.join(sorted(need))} section"
    extra = _TC.ms_problems(activity, spec)
    if extra:
        return f"skill mismatch: {t}: " + "; ".join(extra[:3])
    return ""


def skill_alignment_problems(content: dict, specs: dict) -> list[str]:
    acts = content.get("activities") or []
    out = []
    for i, sp in sorted((specs or {}).items()):
        if i >= len(acts) or not isinstance(acts[i], dict):
            continue
        why = skill_alignment_problem(acts[i], sp)
        if why:
            out.append(f"activity #{i + 1} '{acts[i].get('title', '')}': {why}")
    return out
