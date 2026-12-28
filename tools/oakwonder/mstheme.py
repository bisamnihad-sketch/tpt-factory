"""Theme-matched pictures for multi-section pages: which clipart fits which product theme.

  tools/ow mstheme "Winter Math Kindergarten"        # prints the detected theme and its pictures

A winter packet shows snowmen, mittens and sleds, never a sun or a pig. detect() reads the product's
title / term / slug, PICTURES[theme] lists the clipart that belongs to it (only files that really exist are
offered), and check() is the validator that refuses a page spec using an off-theme picture.
NEUTRAL pictures (a cat, a bed, a book ...) fit any season and fill word pages that need many
picture words; brand art (the owl mascot, the acorn) is always allowed.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

BRAND_ART = {"mascot_owl_point", "acorn", "owl", "star"}
# left out on purpose: "scarf" (the clipart reads as a letter S), wide scenes and multi-object pictures
NEUTRAL = {"cat", "dog", "cvc_bed", "pan", "book", "heart", "star", "pencil"}
# Season-neutral partner pictures for word skills (a rhyme or a syllable partner the theme does not draw: star -> car,
# crown -> clown). Only a page that LOGS them in spec["neutral_pictures"] (qa/notes.json) may draw them, and only when
# the theme's own pictures were not enough. No hats, mugs, caps or cups (ambiguous), nothing seasonal.
PARTNER_NEUTRAL = {"car", "fan", "mouse", "moon", "spoon", "ball", "kite", "boat", "snake", "fox", "sock", "shell", "fish", "map",
                   "chair", "key", "log", "frog", "bee", "hen", "pig", "clown", "duck", "bun", "cake", "bus", "kid", "pup", "turtle",
                   "banana", "flower", "bird", "toy_car", "drum", "book"}

_WINTER = ["snowman", "mitten", "sled", "penguin", "polar_bear", "igloo", "snowflake", "winter_hat_red", "boot",
           "hot_cocoa", "snowball", "seal", "walrus", "arctic_fox", "fox", "log", "owl", "pine_tree", "pinecone", "skate", "cooking_pot",
           "reindeer", "tree_pine", "coat", "sock", "fireplace", "penguin_scarf", "snowglobe", "candle"]
_CHRISTMAS = ["gift", "present", "bell", "candy_cane", "christmas_tree", "ornament", "stocking", "star", "santa", "santa_hat",
              "elf", "gingerbread_man", "cookie", "wreath", "holly", "sleigh", "drum", "toy_train", "teddy_bear", "lights", "candle", "ham"]
_FALL = ["leaf", "pumpkin", "apple", "acorn", "squirrel", "scarecrow", "corn", "oak_leaf", "maple_leaf", "owl", "rake", "cooking_pot", "hen", "pig",
         "basket", "mushroom", "pinecone", "apple_basket", "sunflower", "fox", "log", "boot", "pie"]
_THANKS = ["turkey", "pie", "pilgrim_hat", "ham", "pan", "cornucopia", "wishbone", "mayflower", "potato", "corn_cob", "feast_plate", "pumpkin", "corn"]
_EVERYDAY = ["cat", "dog", "ball", "kite", "book", "apple", "star", "heart", "toy_car", "toy_train", "duck", "fish", "frog", "bee",
             "flower", "sun", "hen", "pig", "bird", "boat", "train", "cupcake", "balloon", "teddy_bear", "cvc_bed", "pan", "turtle",
             "house", "cvc_hatpic"]
# 2026-12-10 holiday sets for the Niche Board's top events. Every picture was looked at: the shared envelope/letter carry a
# Christmas-tree stamp and seal, the calendar has holly, party_hat is a pilgrim hat, gummy_bear/bear are polar bears and
# house is a gingerbread house, so none of them are offered here. crowd/family/parade are wide multi-person scenes and confetti
# is a scatter (left out like the other wide scenes); share/give are gestures a page cannot count or name ("Draw 5 gives"); hug is back only as the CVC picture word "hug".
# "ribbon" is an award rosette, which is exactly what a 100th-day page wants.
# 2026-12-10 second round: dove, microphone, valentine_card, kid, bus, pup, lunch_bag and valentine_cat were drawn with the
# project's art pipeline (Magnific gpt-2-mini). kid/bus/pup/lunch_bag/valentine_cat (+ the existing hug and map) are the CVC
# picture words the short-vowel pages need: three short vowels and four pictures per theme, so no neutral picture is borrowed.
_VALENTINES = ["heart", "candy", "lollipop", "cupcake", "bow_red", "balloon", "flower", "gift", "gift_bag", "teddy_bear", "cookie",
               "cake", "flower_round", "gumdrop_red", "valentine_card", "valentine_cat", "pup", "kid", "hug"]
_HUNDREDTH = ["crown", "medal", "gumball", "balloon", "star", "cupcake", "banner", "ribbon", "cake", "star_balloon",
              "button", "pencil", "backpack", "book", "candy", "gumdrop", "trumpet", "kid", "bus", "pup", "lunch_bag"]
_MLK = ["heart", "hand", "bell", "book", "star", "flag", "pencil", "smile", "dove", "microphone", "kid", "bus", "hug", "map",
        # 2026-12-17 themed activities: existing clipart that shows the theme (looked at; no new paid art)
        "march", "marcher", "peace_sign", "podium", "mlk_bridge", "museum", "microscope", "portrait", "banner", "medal"]
# 2026-12-10 third round (February): Black History Month, Presidents' Day, Groundhog Day, Lunar New Year. Every picture was looked at.
# New art (Magnific gpt-2-mini, line art): quilt, peanut, light_bulb, rocket, paintbrush, piano, globe | white_house, top_hat, coin,
# ballot_box, log_cabin, capitol | groundhog, groundhog_peek, burrow, shadow, calendar_page | dragon, red_envelope, dumpling,
# fireworks, orange, teapot, rice_bowl. Symbols only: no real person is drawn and nothing religious. The shared calendar has holly
# (so Groundhog Day has its own calendar_page). "shadow" (a solid black groundhog silhouette) is drawn and named but kept out of the
# counting pool on purpose: ten solid-black shapes on a page is not print-friendly. groundhog_peek is a header decoration only (same word as groundhog)., crown is left out of Presidents' Day, and the crumb-sized "star" etc. stay as before.
# kid/bus/map/hug/log/pig/dog/hen/pan/sun/cvc_bed are the short-vowel CVC picture words (3+ vowels, 4+ pictures per set).
_BLACK_HISTORY = ["book", "microphone", "dove", "heart", "hand", "bell", "star", "pencil", "map", "bus", "kid", "hug", "trumpet",
                  "drum", "key", "quilt", "peanut", "light_bulb", "rocket", "paintbrush", "piano", "globe",
                  # 2026-12-17 themed activities: existing clipart (looked at; no new paid art)
                  "microscope", "museum", "bridge", "portrait", "banner", "medal", "podium"]
_PRESIDENTS = ["flag", "white_house", "top_hat", "coin", "ballot_box", "eagle", "log_cabin", "capitol", "star", "book", "pencil", "medal",
               "ribbon", "banner", "map", "log", "kid", "hand", "heart"]
_GROUNDHOG = ["groundhog", "burrow", "calendar_page", "sun", "cloud", "snowflake", "carrot", "flower", "sprout", "top_hat",
              "cvc_bed", "log"]
_LUNAR = ["lantern", "dragon", "red_envelope", "dumpling", "fireworks", "orange", "teapot", "rice_bowl", "moon", "drum", "goat", "ox",
          "mouse", "pig", "dog", "hen", "pan", "star", "banner"]
PICTURES = {
    "black_history": _BLACK_HISTORY,
    "presidents": _PRESIDENTS,
    "groundhog": _GROUNDHOG,
    "lunar_new_year": _LUNAR,
    "valentines": _VALENTINES,
    "hundredth_day": _HUNDREDTH,
    "mlk": _MLK,
    "winter": _WINTER,
    "christmas": _CHRISTMAS + _WINTER,
    "fall": _FALL,
    "thanksgiving": _THANKS + _FALL,
    "everyday": _EVERYDAY,
}
SIDE_ICON = {"winter": "snowflake", "christmas": "christmas_tree", "fall": "leaf", "thanksgiving": "turkey", "everyday": "star",
             "valentines": "heart", "hundredth_day": "crown", "mlk": "heart",
             "black_history": "book", "presidents": "flag", "groundhog": "groundhog", "lunar_new_year": "lantern"}
LABEL = {"winter": "Winter", "christmas": "Christmas", "fall": "Fall", "thanksgiving": "Thanksgiving", "everyday": "",
         "valentines": "Valentine's Day", "hundredth_day": "100th Day", "mlk": "MLK Day",
         "black_history": "Black History Month", "presidents": "Presidents' Day", "groundhog": "Groundhog Day",
         "lunar_new_year": "Lunar New Year"}

def pretty_title(text: str) -> str:
    """A title never shows a theme key or an underscore: "black_history Practice" -> "Black History Month Practice"."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    for key, label in LABEL.items():
        if label and ("_" in key):
            t = re.sub(r"\b" + key.replace("_", r"[-_]") + r"(?:[-_]month)?\b", label, t, flags=re.I)
    first = t.split(" ", 1)
    if first and first[0] in LABEL and LABEL[first[0]] and first[0].islower():
        t = LABEL[first[0]] + (" " + first[1] if len(first) > 1 else "")
    t = re.sub(r"\s+", " ", re.sub(r"(?<=\w)[_]+(?=\w)|_+", " ", t)).strip()
    return t[:1].upper() + t[1:] if t else t


# holidays first: "February Valentine" is a Valentine's page, not a winter one
_RX = [("valentines", r"valentine|cupid|\bsweetheart"),
       ("hundredth_day", r"\b100th\b|\b100 days\b|hundredth"),
       ("mlk", r"martin luther king|\bmlk\b|\bdr\.? king\b|i have a dream"),
       # February holidays (before the season rules: "February" alone is winter). A named person who is both: Carver is Black History.
       ("black_history", r"black history|\bbhm\b|african[- ]american history|george washington carver"),
       ("presidents", r"presidents?['\u2019]?s?[ -]?day|\bpresidents?\b|abraham lincoln|george washington(?! carver)"),
       ("groundhog", r"groundhog|ground hog|punxsutawney"),
       ("lunar_new_year", r"lunar new year|chinese new year|spring festival"),
       ("christmas", r"christmas|xmas|santa|gingerbread|\belf\b|reindeer|holiday|stocking|ornament"),
       ("thanksgiving", r"thanksgiving|turkey|pilgrim|feast|november"),
       ("winter", r"winter|snow|december|january|february|arctic|penguin|mitten|igloo|polar|hot cocoa|sled"),
       ("fall", r"\bfall\b|autumn|october|september|pumpkin|harvest|apple|leaf|leaves|acorn|scarecrow")]

# Picture -> the word a young child says for it (beginning sounds, picture sentences). Single nouns only.
NAMES = {"seed": "seed", "stem": "stem", "sprout": "sprout", "rock": "rock", "feather": "feather", "key": "key", "spoon": "spoon", "coin": "coin", "chair": "chair", "snow": "snow", "ice": "ice", "pond": "pond", "wave": "wave", "sunglasses": "sunglasses", "jacket": "jacket", "sandals": "sandals", "pumpkin_seed": "seed", "pumpkin_sprout": "sprout", "sunflower": "sunflower", "snowman": "snowman", "mitten": "mitten", "sled": "sled", "penguin": "penguin", "polar_bear": "bear", "igloo": "igloo",
         "snowflake": "snowflake", "scarf": "scarf", "winter_hat": "hat", "winter_hat_red": "hat", "boot": "boot", "hot_cocoa": "cocoa", "snowball": "snowball",
         "seal": "seal", "walrus": "walrus", "fox": "fox", "log": "log", "owl": "owl", "pinecone": "pinecone", "reindeer": "reindeer",
         "coat": "coat", "sock": "sock", "gift": "gift", "bell": "bell", "candy_cane": "candy cane", "ornament": "ornament",
         "stocking": "stocking", "star": "star", "santa": "Santa", "elf": "elf", "gingerbread_man": "gingerbread man",
         "cookie": "cookie", "wreath": "wreath", "holly": "holly", "sleigh": "sleigh", "drum": "drum", "teddy_bear": "teddy bear",
         "candle": "candle", "leaf": "leaf", "pumpkin": "pumpkin", "apple": "apple", "acorn": "acorn", "squirrel": "squirrel",
         "scarecrow": "scarecrow", "corn": "corn", "rake": "rake", "basket": "basket", "mushroom": "mushroom", "pie": "pie",
         "turkey": "turkey", "potato": "potato", "cat": "cat", "dog": "dog", "ball": "ball", "kite": "kite", "book": "book",
         "duck": "duck", "fish": "fish", "frog": "frog", "bee": "bee", "sun": "sun", "hen": "hen", "pig": "pig", "boat": "boat",
         "cupcake": "cupcake", "balloon": "balloon", "turtle": "turtle", "house": "house", "cvc_bed": "bed", "pan": "pan",
         "heart": "heart", "toy_train": "train", "train": "train", "toy_car": "car", "bird": "bird", "christmas_tree": "tree",
         "tree_pine": "tree", "pine_tree": "tree", "skate": "skate", "present": "present", "lights": "lights",
         "santa_hat": "hat", "pilgrim_hat": "hat", "arctic_fox": "fox", "cooking_pot": "pot", "ham": "ham",
         # valentines / 100th day / MLK
         "candy": "candy", "lollipop": "lollipop", "bow_red": "bow", "gift_bag": "bag", "cake": "cake", "flower": "flower",
         "crown": "crown", "medal": "medal", "gumball": "gumball", "banner": "banner", "button": "button", "pencil": "pencil",
         "backpack": "backpack", "trumpet": "trumpet", "hand": "hand", "flag": "flag", "flower_round": "flower", "gumdrop_red": "gumdrop",
         "gumdrop": "gumdrop", "ribbon": "ribbon", "star_balloon": "balloon",
         "dove": "dove", "microphone": "microphone", "valentine_card": "card", "valentine_cat": "cat", "pup": "pup", "kid": "kid",
         "bus": "bus", "lunch_bag": "bag", "hug": "hug", "map": "map",
         # partner pictures (PARTNER_NEUTRAL) and product art with plain names
         "car": "car", "fan": "fan", "mouse": "mouse", "moon": "moon", "spoon": "spoon", "chair": "chair", "key": "key", "shell": "shell",
         "clown": "clown", "bun": "bun", "snake": "snake", "banana": "banana", "tree": "tree", "carrot": "carrot", "lemon": "lemon",
         # February themes
         "books": "books", "quilt": "quilt", "peanut": "peanut", "light_bulb": "light bulb", "rocket": "rocket", "paintbrush": "paintbrush",
         "piano": "piano", "globe": "globe", "white_house": "White House", "top_hat": "hat", "coin": "coin", "ballot_box": "ballot box",
         "eagle": "eagle", "log_cabin": "log cabin", "capitol": "Capitol", "groundhog": "groundhog", "groundhog_peek": "groundhog",
         "burrow": "burrow", "shadow": "shadow", "calendar_page": "calendar", "cloud": "cloud", "sprout": "sprout", "dragon": "dragon",
         "red_envelope": "red envelope", "dumpling": "dumpling", "fireworks": "fireworks", "orange": "orange", "teapot": "teapot",
         "rice_bowl": "rice bowl", "lantern": "lantern", "goat": "goat", "ox": "ox",
         # 2026-12-17 themed activities
         "march": "march", "marcher": "marcher", "peace_sign": "peace sign", "podium": "podium", "mlk_bridge": "bridge",
         "bridge": "bridge", "museum": "museum", "microscope": "microscope", "portrait": "portrait"}
# One-word clipart keys that had no NAMES entry, so label_pics refused them ("has no one-word name").
for _k in ("glove", "hoop", "net", "cone", "bag", "box"):
    NAMES.setdefault(_k, _k)
del _k
# Words whose first SOUND is its first letter's short/hard sound (vowel starts must be short vowels).
SHORT_VOWEL_START = {"igloo", "apple", "elf"}


def first_sound_ok(word: str) -> bool:
    """True when a Kindergartner hears word[0] at the start: one consonant before a vowel (no sn/sl/st/ch/sh blends or
    digraphs), hard c/g only, or a listed short-vowel word."""
    w = word.lower()
    if " " in w or len(w) < 3:
        return False
    if w[0] in "aeiou":
        return w in SHORT_VOWEL_START
    if w[0] in "qxy" or w[1] not in "aeiou":
        return False
    if w[0] in "cg" and w[1] in "eiy":
        return False
    return True


def detect(*texts: str) -> str:
    t = re.sub(r"[-_]+", " ", " ".join(str(x or "") for x in texts).lower())     # "black-history", "black_history", "black history"
    from . import themestore as _ts
    if _ts.blocked(t):
        return "everyday"           # owner rule: a prohibited holiday never gets a theme (themestore.BLOCKLIST)
    for theme, rx in _RX:
        if re.search(rx, t):
            return theme
    return "everyday"


# generic clipart names whose shared-cache picture is a specific (often off-season) object: "hat" is a pilgrim hat
# (the cached winter_hat.png is also a pilgrim hat; winter_hat_red.png is the beanie)
ALIAS = {"winter_hat": {"_": "winter_hat_red"}, "hat": {"winter": "winter_hat_red", "christmas": "santa_hat", "thanksgiving": "pilgrim_hat", "_": "cvc_hatpic"}}


# Audited by looking at every picture: shared clipart whose NAME does not match what is drawn. They are never drawn on a
# multi-section page (a build's own art of that name is fine). The file is not edited - the map below is the fix.
MISLABELED = {"hat": "pilgrim hat", "winter_hat": "pilgrim hat", "chimney_hat": "pilgrim hat", "party_hat": "pilgrim hat",
              "scarf": "a letter S shape", "house": "gingerbread house", "train": "train in a snow scene", "pin": "rolling pin on dough",
              "pump": "air pump", "toy": "robot toy", "tin": "pie tin", "shoe": "stocking boot", "yam": "mango-like fruit",
              "hay": "woven blob", "cvc_hatpic": "sun hat with a bow"}
MISLABELED_OK = {"cvc_hatpic"}      # fine as a plain hat on everyday pages (aliased below)


def resolve(name: str, theme: str) -> str:
    """The unambiguous picture to draw for a generic name in this theme (hat -> winter_hat on a Winter page)."""
    a = ALIAS.get(name)
    return (a.get(theme) or a["_"]) if a else name


def sequence_frames(theme: str) -> set[str]:
    """Picture frames of the step sequences that belong to this theme (mswords.SEQUENCES)."""
    from .mswords import SEQUENCES
    return {f for frames, themes, _ in SEQUENCES.values() if theme in themes for f in frames}


def allowed(theme: str) -> set[str]:
    return set(PICTURES.get(theme, PICTURES["everyday"])) | NEUTRAL | BRAND_ART | sequence_frames(theme)


def available(theme: str, dirs: list[Path]) -> list[str]:
    """On-theme pictures that exist as clipart, in theme order (most typical first)."""
    out = []
    for n in PICTURES.get(theme, PICTURES["everyday"]):
        if n not in out and any((Path(d) / f"{n}.png").is_file() for d in dirs):
            out.append(n)
    return out


def spec_pictures(spec: dict) -> list[tuple[str, str]]:
    """(where, picture) for every picture a page spec draws."""
    found: list[tuple[str, str]] = []

    def walk(x, where):
        if isinstance(x, dict):
            for k, v in x.items():
                if k == "decor":
                    continue                     # header decorations are checked by header_problems (they may be drawn glyphs)
                if k in ("obj", "sample_obj", "side_icon", "icon", "mascot", "pic", "start", "goal") and isinstance(v, str):
                    found.append((where, v))
                elif k in ("pictures", "pics") and isinstance(v, list):
                    found.extend((where, p) for p in v if isinstance(p, str))
                else:
                    walk(v, where if k != "sections" else where)
        elif isinstance(x, list):
            for i in x:
                walk(i, f'section {i.get("num", "-")}' if isinstance(i, dict) and "type" in i else where)

    walk(spec, "page")
    return found


def check(spec: dict) -> list[str]:
    """Refuse pictures that do not belong to the spec's theme (spec["theme"])."""
    theme = spec.get("theme")
    if not theme:
        return []
    ok = allowed(theme) | set(spec.get("product_art") or [])      # the product's own art plan was drawn for its theme
    from .mswords import SEQUENCES
    neutral_seq = {f for frames, themes, _ in SEQUENCES.values() if not themes for f in frames}
    ok |= set(spec.get("neutral_pictures") or []) & (PARTNER_NEUTRAL | neutral_seq)   # logged last-resort pictures
    own = set(spec.get("product_art") or [])
    out = [f"{w}: picture '{p}' does not fit the {theme} theme" for w, p in spec_pictures(spec) if p not in ok]
    out += [f"{w}: picture '{p}' shows a {MISLABELED[p]}, not what its name says" for w, p in spec_pictures(spec)
            if p in MISLABELED and p not in MISLABELED_OK and p not in own]
    return out


if __name__ == "__main__":
    th = detect(" ".join(sys.argv[1:]))
    from .multisection import CLIP_DIRS
    print(th, available(th, CLIP_DIRS))


# ================================================================ header decorations (Dec 2026)
# The header of every activity page (multi-section and single big-puzzle) can carry small theme decorations: two or three
# small pictures flanking the title cloud and in the free strip above the side picture, a light accent colour on the title
# cloud and page frame outlines, and an optional faint drawn pattern in the header band. All of it is DATA:
#   HEADER_DECOR[theme]     the theme's decorations (used when the page has a real theme)
#   SUBJECT_DECOR[subject]  used when the page has NO theme ("everyday") or a theme without its own entry
#   GENERIC_DECOR           the last resort (pencil, star, apple): a header is never left blank
# A decoration item is a picture name (existing clipart) or a drawn glyph: "svg:<glyph>" (see multisection.HEADER_GLYPHS).
HEADER_DECOR = {
    "winter":       {"pics": ["mitten", "pinecone"], "accent": "#5b8fd9", "pattern": "snowflake"},
    "christmas":    {"pics": ["ornament", "holly"], "accent": "#c9403a", "pattern": "snowflake"},
    "valentines":   {"pics": ["bow_red", "lollipop"], "accent": "#e0537f", "pattern": "heart"},
    "hundredth_day": {"pics": ["balloon", "medal"], "accent": "#8a5cc9", "pattern": "hundred"},
    "mlk":          {"pics": ["dove", "bell"], "accent": "#4a6fb5", "pattern": "star"},
    "black_history": {"pics": ["quilt", "paintbrush"], "accent": "#2f8f5b", "pattern": "book"},
    "presidents":   {"pics": ["eagle", "top_hat"], "accent": "#3b5ba5", "pattern": "star"},
    "groundhog":    {"pics": ["sun", "calendar_page"], "accent": "#a9763f", "pattern": "sun"},
    "lunar_new_year": {"pics": ["dragon", "red_envelope"], "accent": "#d1342f", "pattern": "lantern"},
    "fall":         {"pics": ["pumpkin", "acorn"], "accent": "#e08a2e", "pattern": "leaf"},
    "thanksgiving": {"pics": ["pumpkin", "pie"], "accent": "#c8762a", "pattern": "leaf"},
}
SUBJECT_DECOR = {
    "math":           {"pics": ["svg:numbers", "svg:shape_triangle"], "accent": "#3f8fd0", "pattern": "grid"},
    "literacy":       {"pics": ["book", "pencil"], "accent": "#4f9a5a", "pattern": "letters"},
    "science":        {"pics": ["svg:magnifier", "leaf"], "accent": "#3a9c8a", "pattern": "leaf"},
    "social_studies": {"pics": ["svg:globe", "map"], "accent": "#c08a3e", "pattern": "star"},
    "fine_motor":     {"pics": ["svg:crayon", "pencil"], "accent": "#e0673e", "pattern": "dots"},
    "puzzle":         {"pics": ["svg:puzzle", "star"], "accent": "#8a5cc9", "pattern": "puzzle"},
}
GENERIC_DECOR = {"pics": ["pencil", "star", "apple"], "accent": None, "pattern": None}

# skill preset -> subject (the fallback decorations when there is no theme). Puzzles come first (any skill with "layout": "single").
SKILL_SUBJECT = {
    "counting": "math", "addition": "math", "subtraction": "math", "place_value": "math", "time": "math", "number_writing": "math",
    "patterns": "math", "size": "math", "shapes": "math", "graphs": "math", "measurement": "math", "money": "math", "arrays": "math",
    "word_problems": "math", "position": "math",
    "beginning_sounds": "literacy", "cvc": "literacy", "sight_words": "literacy", "sentences": "literacy", "reading": "literacy",
    "rhyme": "literacy", "syllables": "literacy", "blends": "literacy", "cvce": "literacy", "vowel_teams": "literacy", "digraphs": "literacy",
    "compounds": "literacy", "writing": "literacy", "prek_words": "literacy", "labels": "literacy", "category_sort": "literacy",
    "matching": "literacy", "sequencing": "literacy",
}


def subject_for(skill: str | None, activity_type: str = "") -> str | None:
    """The subject of a page for its header decorations: puzzles first, then fine-motor tracing, then the skill's subject, else None."""
    from . import msengine as E
    if skill and E.SKILLS.get(skill, {}).get("layout") == "single":
        return "puzzle"
    if activity_type == "trace_shapes":
        return "fine_motor"
    return SKILL_SUBJECT.get(skill or "")


def header_decor(theme: str, subject: str | None) -> dict:
    """{"pics", "accent", "pattern", "source"}: theme data, else subject data, else the generic school set."""
    if theme and theme != "everyday" and theme in HEADER_DECOR:
        d, src = HEADER_DECOR[theme], "theme"
    elif subject and subject in SUBJECT_DECOR:
        d, src = SUBJECT_DECOR[subject], "subject"
    else:
        d, src = GENERIC_DECOR, "generic"
    return {"pics": list(d["pics"]), "accent": d.get("accent"), "pattern": d.get("pattern"), "source": src}


# saved automatic theme sets (shared/themes/*.json, made by msautotheme) join the tables above
try:
    from . import themestore as _TS
    _TS.merge(__name__, globals())
except Exception as _e:  # noqa: BLE001 - a broken theme file never breaks an import
    print("themestore:", _e)
