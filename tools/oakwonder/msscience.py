"""Step 3 (Dec 2026): real PreK-2nd science pages on the multi-section template.

Seven NGSS-aligned early-science mechanics, each planned as 5-6 skill-true sections built from the existing
sorting / matching / yes-no / labeling / circling / ordering blocks:

  living_nonliving   sort living and nonliving things, decide yes/no, circle the living thing
  weather_seasons    match weather to clothing, sort hot / cold weather clothes, yes/no weather facts
  five_senses        match a thing to the sense we use, sort taste / smell, yes/no sense facts
  animal_habitats    match an animal to its home, sort land / water animals
  plant_parts        label the parts of a plant, match a part to its job
  sink_float         sort sink / float, predict yes/no, circle the one that floats
  plant_life_cycle   order seed -> sprout -> plant, match stages

Science sorts, matches and yes/no items carry kind "science" with their own truth tables (validated in msblocks),
so they never depend on the phonics word groupings. Pictures come from clipart that already exists.
"""
from __future__ import annotations

from pathlib import Path

from . import multisection as MS

SCIENCE_TYPES = ("living_nonliving", "weather_seasons", "five_senses", "animal_habitats", "plant_parts",
                 "sink_float", "plant_life_cycle")

SCIENCE_LEAD = {
    "living_nonliving": {"sort_cols"},
    "weather_seasons": {"match_pairs"},
    "five_senses": {"match_pairs"},
    "animal_habitats": {"match_pairs"},
    "plant_parts": {"label_pics"},
    "sink_float": {"sort_cols"},
    "plant_life_cycle": {"order_steps"},
}

SCIENCE_TITLE = {
    "living_nonliving": "Living or Nonliving", "weather_seasons": "Weather and Seasons", "five_senses": "Five Senses",
    "animal_habitats": "Animal Habitats", "plant_parts": "Plant Parts", "sink_float": "Sink or Float",
    "plant_life_cycle": "Plant Life Cycle",
}

SCIENCE_SKILL = {
    "living_nonliving": "Sort living and nonliving things and explain the difference",
    "weather_seasons": "Observe weather and choose clothing that fits the season",
    "five_senses": "Identify the five senses and the body parts we use",
    "animal_habitats": "Match animals to the habitats where they live",
    "plant_parts": "Identify the parts of a plant and what each part does",
    "sink_float": "Predict and test whether objects sink or float",
    "plant_life_cycle": "Order the stages of a plant's life cycle",
}

SCIENCE_STANDARDS = {
    "living_nonliving": {"prek": "PK.SCI.LIFE", "k": "K-LS1-1", "1": "1-LS1-1", "2": "2-LS4-1"},
    "weather_seasons": {"prek": "PK.SCI.EARTH", "k": "K-ESS2-1", "1": "1-ESS1-2", "2": "2-ESS2-3"},
    "five_senses": {"prek": "PK.SCI.SENSES", "k": "K-LS1-1", "1": "1-LS1-1", "2": "2-LS4-1"},
    "animal_habitats": {"prek": "PK.SCI.LIFE", "k": "K-ESS3-1", "1": "1-LS1-1", "2": "2-LS4-1"},
    "plant_parts": {"prek": "PK.SCI.LIFE", "k": "K-LS1-1", "1": "1-LS1-1", "2": "2-LS2-1"},
    "sink_float": {"prek": "PK.SCI.PHYS", "k": "K-PS2-1", "1": "1-PS4-1", "2": "2-PS1-1"},
    "plant_life_cycle": {"prek": "PK.SCI.LIFE", "k": "K-LS1-1", "1": "1-LS1-2", "2": "2-LS2-1"},
}

META = (["Look", "Sort", "Match", "Grow"], "Let's explore!", "Observe like a scientist!",
        "You are a science superstar!", "Little hoots \u2026 Big scientists")

# ---------------------------------------------------------------- truth tables (picture -> group)
LIVING = ["dog", "cat", "bird", "fish", "frog", "bee", "butterfly", "tree", "flower", "duck", "turtle", "squirrel",
          "penguin", "sprout", "mushroom", "owl", "bunny", "fox", "sheep", "cow", "pig", "bear", "crab", "snail", "worm"]
NONLIVING = ["rock", "chair", "ball", "car", "pencil", "book", "cup", "spoon", "key", "table", "crayon", "bus", "truck",
             "sock", "lamp", "clock", "backpack", "ruler", "coin", "mitten", "hat"]
FLOATS = ["boat", "leaf", "feather", "log", "apple", "balloon", "ball", "kite"]
SINKS = ["rock", "key", "spoon", "coin", "penny", "marble", "chair", "book"]
LAND = ["dog", "cat", "squirrel", "bunny", "fox", "sheep", "cow", "pig", "owl", "bear", "snail", "worm", "ant"]
WATER = ["fish", "duck", "turtle", "whale", "crab", "octopus", "jellyfish", "shark", "dolphin", "seal", "frog"]

# weather -> clothing that fits it
WEATHER_CLOTHES = [("sun", "sunglasses", "Sunny"), ("snowflake", "mitten", "Snowy"), ("cloud", "jacket", "Cloudy"),
                   ("duck_in_rain", "boot", "Rainy"), ("snow", "coat", "Cold"), ("snowman", "scarf", "Snowy")]
HOT_CLOTHES = ["sunglasses", "sandals", "hat"]
COLD_CLOTHES = ["mitten", "coat", "scarf", "snowboot", "jacket", "boot"]

SENSE_OF = {"drum": "hear", "bell": "hear", "piano": "hear", "trumpet": "hear", "apple": "taste", "lemon": "taste",
            "cookie": "taste", "banana": "taste", "flower": "smell", "rose": "smell", "ice": "touch", "mitten": "touch",
            "sun": "see", "moon": "see", "star": "see", "rainbow": "see"}
TASTE = ["apple", "lemon", "cookie", "banana", "grapes", "orange", "cake"]
SMELL = ["flower", "rose", "poppy", "daisy", "sunflower"]

PLANT_PARTS = [("seed", "seed"), ("sprout", "sprout"), ("stem", "stem"), ("leaf", "leaf"), ("flower", "flower"),
               ("pumpkin_seed", "seed"), ("pumpkin_sprout", "sprout"), ("pumpkin_stem", "stem")]
PART_JOB = {"seed": "It grows into a plant.", "sprout": "It is a baby plant.", "stem": "It holds the plant up.",
            "leaf": "It makes food from sunlight.", "flower": "It makes seeds.", "root": "It takes in water."}

LIFE_CYCLES = [(["pumpkin_seed", "pumpkin_sprout", "pumpkin"], ["A seed is planted.", "A sprout grows.", "The plant grows a pumpkin."]),
               (["seed", "sprout", "flower"], ["A seed is planted.", "A sprout grows.", "The plant grows a flower."]),
               (["seed", "sprout", "sunflower"], ["A seed is planted.", "A sprout grows.", "The plant grows a sunflower."])]

HABITAT_OF = {"fish": "pond", "duck": "pond", "frog": "pond", "turtle": "pond", "whale": "wave", "crab": "beach",
              "penguin": "snow", "polar_bear": "snow", "squirrel": "tree", "owl": "tree", "bird": "tree", "bee": "flower"}


def _exists(n: str) -> bool:
    return any((Path(d) / f"{n}.png").is_file() for d in MS.CLIP_DIRS)


def _avail(names) -> list[str]:
    return [n for n in dict.fromkeys(names) if _exists(n)]


def _pick(rng, names, k) -> list[str]:
    pool = _avail(names)
    if not pool:
        raise ValueError("no science pictures available")
    if len(pool) >= k:
        return rng.sample(pool, k)
    out = list(pool)
    while len(out) < k:                      # too few distinct pictures: repeat none, just use what exists
        break
    return out


def _obj(n):
    return {"obj": n}


def _shuffled_members(rng, groups: list[list[str]]) -> tuple[list, list[int]]:
    bank = [(p, j) for j, g in enumerate(groups) for p in g]
    for _ in range(30):
        rng.shuffle(bank)
        seq = [m for _, m in bank]
        if not all(seq[i] <= seq[i + 1] for i in range(len(seq) - 1)):
            break
    return [_obj(p) for p, _ in bank], [m for _, m in bank]


def science_sort(rng, title, heads, groups, mode="line") -> dict:
    bank, members = _shuffled_members(rng, groups)
    sec = {"type": "sort_cols", "kind": "science", "title": title, "heads": list(heads), "bank": bank,
           "members": members, "science_groups": [list(g) for g in groups], "mode": mode, "size": 30}
    if mode == "line":
        sec["h"] = 150
    return sec


def science_yes_no(rng, title, facts: list[tuple[str, str, bool]], k=3) -> dict:
    """facts: (picture, statement, answer). Mix yes and no."""
    yes = [f for f in facts if f[2]]
    no = [f for f in facts if not f[2]]
    rng.shuffle(yes); rng.shuffle(no)
    take = []
    while len(take) < k and (yes or no):
        src = yes if (len(take) % 2 == 0 and yes) or not no else no
        take.append(src.pop())
    rng.shuffle(take)
    if len({f[2] for f in take}) == 1 and len(take) > 2:
        raise ValueError("yes/no needs mixed answers")
    return {"type": "yes_no2", "kind": "science", "title": title, "size": 26,
            "items": [{"obj": p, "text": t, "answer": a} for p, t, a in take]}


def science_match(rng, title, pairs: list[tuple], k=3, left_w=110, right_w=110) -> dict:
    """pairs: (left token, right token, key). Left and right share a key exactly once."""
    chosen = []
    keys = set()
    pool = list(pairs)
    rng.shuffle(pool)
    for L, R, key in pool:
        if key in keys:
            continue
        chosen.append((L, R, key)); keys.add(key)
        if len(chosen) == k:
            break
    if len(chosen) < k:
        raise ValueError(f"need {k} science match pairs")
    order = list(range(k))
    for _ in range(30):
        rng.shuffle(order)
        if order != list(range(k)):
            break
    # left[i] matches right[pairs[i]]
    left = [chosen[i][0] for i in range(k)]
    right = [chosen[order[j]][1] for j in range(k)]
    pair_idx = [order.index(i) for i in range(k)]
    return {"type": "match_pairs", "kind": "science", "title": title, "left": left, "right": right,
            "pairs": pair_idx, "science_keys": {"left": [chosen[i][2] for i in range(k)],
                                                "right": [chosen[order[j]][2] for j in range(k)]},
            "row_h": 46, "size": 32, "left_w": left_w, "right_w": right_w}


def _label(title, pics, cols=2) -> dict:
    return {"type": "label_pics", "title": title, "pics": pics, "cols": cols, "size": 42}


def _circle_group(rng, title, target_pool, other_pool, group_name) -> dict:
    """Circle every picture of one science group (pic_find draws rings on the key)."""
    tgt = _pick(rng, target_pool, 3)
    oth = _pick(rng, [p for p in other_pool if p not in tgt], 3)
    pics = tgt + oth
    rng.shuffle(pics)
    return {"type": "pic_find", "kind": "science", "title": title, "pics": pics, "group": group_name,
            "science_group": list(_avail(target_pool)), "targets": [i for i, p in enumerate(pics) if p in tgt], "size": 32}


def _a(word: str) -> str:
    w = str(word)
    return ("an " if w[:1].lower() in "aeiou" else "a ") + w


def _name(p):
    from .mstheme import NAMES
    return NAMES.get(p, p.replace("_", " "))


def _living_facts():
    out = []
    for p in _avail(LIVING):
        out.append((p, f"{_a(_name(p)).capitalize()} is living.", True))
    for p in _avail(NONLIVING):
        out.append((p, f"{_a(_name(p)).capitalize()} is living.", False))
    return out


def sections_for(activity: dict, rng, band: str) -> list[dict]:
    t = str(activity.get("type") or "")
    if t == "living_nonliving":
        live = _pick(rng, LIVING, 3)
        non = _pick(rng, NONLIVING, 3)
        live2 = _pick(rng, [p for p in LIVING if p not in live], 3)
        non2 = _pick(rng, [p for p in NONLIVING if p not in non], 3)
        return [
            science_sort(rng, "<b>Sort</b> the pictures. Living or nonliving?", ["Living", "Nonliving"], [live, non]),
            science_yes_no(rng, "<b>Is it living?</b> Circle yes or no.", _living_facts()),
            _circle_group(rng, "<b>Circle</b> every living thing.", LIVING, NONLIVING, "living"),
            science_sort(rng, "<b>Sort</b> again. Which are living?", ["Living", "Nonliving"], [live2, non2], mode="line"),
            _label("<b>Label</b> each living thing.", _pick(rng, [p for p in LIVING if p in _named()], 4)),
            {"type": "draw_write", "title": "<b>Draw</b> a living thing. Tell how you know.", "line": True, "label": "It is living because"},
        ]
    if t == "weather_seasons":
        pairs = [( _obj(w), _obj(c), w) for w, c, _ in WEATHER_CLOTHES if _exists(w) and _exists(c)]
        hot = _pick(rng, HOT_CLOTHES, 2) if len(_avail(HOT_CLOTHES)) >= 2 else _pick(rng, ["sunglasses", "sun"], 2)
        cold = _pick(rng, COLD_CLOTHES, 3)
        facts = []
        for w, c, lab in WEATHER_CLOTHES:
            if _exists(w) and _exists(c):
                facts.append((w, f"Wear {_a(_name(c))} when it is {lab.lower()}.", True))
                other = "sunglasses" if c != "sunglasses" else "mitten"
                if _exists(other):
                    facts.append((w, f"Wear {_a(_name(other))} when it is {lab.lower()}.", other == c))
        return [
            science_match(rng, "<b>Match</b> the weather to the clothes we wear.", pairs, 3),
            science_sort(rng, "<b>Sort</b> the clothes. Hot weather or cold weather?", ["Hot Weather", "Cold Weather"],
                         [_pick(rng, HOT_CLOTHES, 2), cold[:3]]),
            science_yes_no(rng, "<b>Read</b> the weather. Circle yes or no.", facts),
            science_match(rng, "<b>Match</b> each season picture to what we wear.", pairs, 3),
            _label("<b>Label</b> the weather pictures.", [p for p in ["sun", "cloud", "snowflake"] if _exists(p)]),
            {"type": "draw_write", "title": "<b>Draw</b> today's weather.", "line": True, "label": "Today it is"},
        ]
    if t == "five_senses":
        pairs = [(_obj(p), s, s) for p, s in SENSE_OF.items() if _exists(p)]
        # right side is the sense word; key is the sense
        taste = _pick(rng, TASTE, 3)
        smell = _pick(rng, SMELL, 2) if len(_avail(SMELL)) >= 2 else _pick(rng, ["flower"], 1) + _pick(rng, SMELL, 1)
        facts = []
        for p, s in SENSE_OF.items():
            if _exists(p):
                facts.append((p, f"We use {_sense_verb(s)} for {_a(_name(p))}.", True))
                wrong = "taste" if s != "taste" else "hear"
                facts.append((p, f"We use {_sense_verb(wrong)} for {_a(_name(p))}.", False))
        return [
            science_match(rng, "<b>Match</b> each picture to the sense we use.", pairs, 3, left_w=90, right_w=90),
            science_sort(rng, "<b>Sort</b> the pictures. Taste or smell?", ["Taste", "Smell"], [taste, smell]),
            science_yes_no(rng, "<b>Which sense?</b> Circle yes or no.", facts),
            science_match(rng, "<b>Match</b> more pictures to a sense.", pairs, 3, left_w=90, right_w=90),
            _label("<b>Label</b> each picture.", _pick(rng, [p for p in SENSE_OF if p in _named()], 4)),
            {"type": "draw_write", "title": "<b>Draw</b> something you can smell.", "line": True, "label": "I smell"},
        ]
    if t == "animal_habitats":
        pairs = [(_obj(a), _obj(h), a) for a, h in HABITAT_OF.items() if _exists(a) and _exists(h)]
        # keys must be unique per pair for one-to-one; animals sharing a habitat would make several rights match.
        # Use habitat as key only if unique; otherwise key by animal and set right key to animal.
        pairs = []
        used_h = set()
        for a, h in HABITAT_OF.items():
            if _exists(a) and _exists(h) and h not in used_h:
                pairs.append((_obj(a), _obj(h), h)); used_h.add(h)
        land = _pick(rng, LAND, 3)
        water = _pick(rng, WATER, 3)
        facts = []
        for a, h in HABITAT_OF.items():
            if _exists(a):
                facts.append((a, f"{_a(_name(a)).capitalize()} lives in its habitat.", True))
        for a in _avail(LAND)[:4]:
            facts.append((a, f"{_a(_name(a)).capitalize()} lives in the ocean.", False))
        return [
            science_match(rng, "<b>Match</b> each animal to its habitat.", pairs, 3),
            science_sort(rng, "<b>Sort</b> the animals. Land or water?", ["Land", "Water"], [land, water]),
            science_yes_no(rng, "<b>Where do they live?</b> Circle yes or no.", facts),
            _circle_group(rng, "<b>Circle</b> every water animal.", WATER, LAND, "water"),
            science_match(rng, "<b>Match</b> more animals to their homes.", pairs, 3),
            {"type": "draw_write", "title": "<b>Draw</b> an animal in its habitat.", "line": True, "label": "It lives"},
        ]
    if t == "plant_parts":
        parts = []
        seen = set()
        for p, nm in PLANT_PARTS:
            if _exists(p) and nm not in seen:
                parts.append(p); seen.add(nm)
        if len(parts) < 4:
            raise ValueError("not enough plant part pictures")
        label = parts[:4]
        job_pairs = []
        for p, nm in PLANT_PARTS:
            if p in parts and nm in PART_JOB:
                job_pairs.append((_obj(p), PART_JOB[nm], nm))
        return [
            _label("<b>Label</b> the parts of the plant.", label),
            science_match(rng, "<b>Match</b> each plant part to its job.", job_pairs, 3, left_w=90, right_w=200),
            science_yes_no(rng, "<b>Plant parts.</b> Circle yes or no.", [
                (p, f"This is the {_part_name(p)}.", True) for p in parts
            ] + [
                (p, f"This is the {_part_name(q)}.", False) for p, q in zip(parts, parts[1:] + parts[:1]) if _part_name(p) != _part_name(q)
            ]),
            _label("<b>Label</b> these plant parts.", list(reversed(label))),
            science_match(rng, "<b>Match</b> the plant part to what it does.", job_pairs, 3, left_w=90, right_w=200),
            {"type": "draw_write", "title": "<b>Draw</b> a plant. Show its parts.", "line": True, "label": "My plant has"},
        ]
    if t == "sink_float":
        fl = _pick(rng, FLOATS, 3)
        sk = _pick(rng, SINKS, 3)
        fl2 = _pick(rng, [p for p in FLOATS if p not in fl] or FLOATS, 2)
        sk2 = _pick(rng, [p for p in SINKS if p not in sk] or SINKS, 2)
        facts = [(p, f"{_a(_name(p)).capitalize()} floats.", True) for p in _avail(FLOATS)]
        facts += [(p, f"{_a(_name(p)).capitalize()} floats.", False) for p in _avail(SINKS)]
        return [
            science_sort(rng, "<b>Sort</b> the objects. Sink or float?", ["Float", "Sink"], [fl, sk]),
            science_yes_no(rng, "<b>Will it float?</b> Circle yes or no.", facts),
            _circle_group(rng, "<b>Circle</b> every object that floats.", FLOATS, SINKS, "float"),
            science_sort(rng, "<b>Sort</b> more objects. Sink or float?", ["Float", "Sink"], [fl2 + _pick(rng, [p for p in FLOATS if p not in fl2], 1), sk2 + _pick(rng, [p for p in SINKS if p not in sk2], 1)]),
            _label("<b>Label</b> each object.", _pick(rng, [p for p in FLOATS + SINKS if p in _named()], 4)),
            {"type": "draw_write", "title": "<b>Draw</b> something that floats.", "line": True, "label": "It floats"},
        ]
    if t == "plant_life_cycle":
        cycles = [c for c in LIFE_CYCLES if all(_exists(p) for p in c[0])]
        if not cycles:
            raise ValueError("no plant life cycle pictures")
        frames, texts = rng.choice(cycles)
        def order(fr):
            items = [{"obj": p, "order": i + 1} for i, p in enumerate(fr)]
            for _ in range(30):
                rng.shuffle(items)
                if [it["order"] for it in items] != sorted(it["order"] for it in items):
                    break
            return items
        stage_pairs = [(_obj(p), txt, p) for p, txt in zip(frames, texts)]
        return [
            {"type": "order_steps", "kind": "science", "title": "<b>Number</b> the plant life cycle 1, 2, 3.",
             "items": order(frames), "science_order": list(frames), "size": 52},
            science_match(rng, "<b>Match</b> each stage to what happens.", stage_pairs, 3, left_w=90, right_w=200),
            {"type": "order_steps", "kind": "science", "title": "<b>Number</b> the stages from seed to plant.",
             "items": order(frames), "science_order": list(frames), "size": 52},
            science_yes_no(rng, "<b>Life cycle.</b> Circle yes or no.", [
                (frames[0], "A plant starts as a seed.", True),
                (frames[1], "A sprout grows from a seed.", True),
                (frames[2], "A seed comes after the plant is grown.", False),
                (frames[0], "A flower grows before the seed.", False),
            ]),
            _label("<b>Label</b> the stages.", [p for p in frames if p in _named()] or [p for p in frames]),
            {"type": "draw_write", "title": "<b>Draw</b> a seed growing into a plant.", "line": True, "label": "First"},
        ]
    raise ValueError(f"unknown science type {t}")


def _sense_verb(s):
    return {"hear": "hearing", "taste": "taste", "smell": "smell", "touch": "touch", "see": "sight"}.get(s, s)


def _part_name(p):
    for pic, nm in PLANT_PARTS:
        if pic == p:
            return nm
    return _name(p)


def _named() -> set:
    from .mstheme import NAMES
    return set(NAMES)


def pictures_in(secs: list[dict]) -> list[str]:
    found = []
    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k in ("obj", "pic") and isinstance(v, str):
                    found.append(v)
                elif k in ("pics", "pictures") and isinstance(v, list):
                    found.extend(p for p in v if isinstance(p, str))
                else:
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(secs)
    return list(dict.fromkeys(found))
