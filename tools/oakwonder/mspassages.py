"""Fallback reading passages for multi-section reading pages, one per theme and reading level.

msplan.r_reading reads the activity's own passage first (params.passage + params.questions, written for the product by
the draft step). These passages are only used when an activity brings none: short, decodable, on-theme, and every
question's answer is a word or phrase of the story while its wrong choices are not (multisection.validate checks that).
"k" is Kindergarten (3-4 short sentences); "12" is 1st and 2nd grade (5 sentences).
Every theme has one (everyday added Dec 2026); an activity's own passage still comes first.
"""
from __future__ import annotations
import re

PASSAGES: dict[str, dict[str, dict]] = {
    "everyday": {
        "k": {"heading": "My Dog", "lines": ["I have a little dog.", "His name is Max.", "Max can run fast.", "He likes to play with a ball."],
              "questions": [{"q": "What is the dog's name?", "choices": ["Max", "Sam", "Rex"], "answer": "Max"},
                            {"q": "What does Max play with?", "choices": ["a box", "a ball", "a kite"], "answer": "a ball"}]},
        "12": {"heading": "The Kite", "lines": ["Ava got a new kite for her birthday.", "It was blue with a long yellow tail.",
                                                "She took it to the park with her brother.", "The wind lifted the kite high in the sky.",
                                                "Ava held the string tight and smiled."],
               "questions": [{"q": "What color was the kite?", "choices": ["red", "blue", "green"], "answer": "blue"},
                             {"q": "Who went to the park with Ava?", "choices": ["her mom", "her friend", "her brother"], "answer": "her brother"},
                             {"q": "What lifted the kite?", "choices": ["the wind", "her dad", "a bird"], "answer": "the wind"}]},
    },
    "winter": {
        "k": {"heading": "A Snowy Day", "lines": ["It is a cold day.", "We put on our hats.", "We make a big snowman.", "Then we drink hot cocoa."],
              "questions": [{"q": "What do we make?", "choices": ["snowman", "cake", "kite"], "answer": "snowman"},
                            {"q": "What do we drink?", "choices": ["milk", "cocoa", "juice"], "answer": "cocoa"}]},
        "12": {"heading": "The Snowman", "lines": ["Snow fell all night long.", "In the morning, Mia and her dad went outside.",
                                                   "They rolled three big balls of snow.", "Mia gave the snowman a red hat.",
                                                   "Then they went inside to warm up with cocoa."],
               "questions": [{"q": "Who went outside with Mia?", "choices": ["her dad", "her cat", "her aunt"], "answer": "her dad"},
                             {"q": "How many balls of snow did they roll?", "choices": ["two", "five", "three"], "answer": "three"},
                             {"q": "What color was the hat?", "choices": ["red", "blue", "green"], "answer": "red"}]},
    },
    "christmas": {
        "k": {"heading": "Our Tree", "lines": ["I see a big tree.", "We put a star on top.", "I hang a red ball.", "The tree looks so pretty."],
              "questions": [{"q": "What goes on top?", "choices": ["a hat", "a star", "a cat"], "answer": "a star"},
                            {"q": "What color is the ball?", "choices": ["red", "blue", "green"], "answer": "red"}]},
        "12": {"heading": "Cookie Day", "lines": ["Sam and his sister made gingerbread cookies.", "They cut the dough into little men.",
                                                  "Mom put the tray in the hot oven.", "When the cookies were done, they added icing.",
                                                  "They gave a plate of cookies to their neighbor."],
               "questions": [{"q": "What did they make?", "choices": ["a cake", "cookies", "a pie"], "answer": "cookies"},
                             {"q": "Who put the tray in the oven?", "choices": ["Dad", "Grandma", "Mom"], "answer": "Mom"},
                             {"q": "Who got a plate of cookies?", "choices": ["their neighbor", "their teacher", "their dog"], "answer": "their neighbor"}]},
    },
    "fall": {
        "k": {"heading": "Fall Leaves", "lines": ["The leaves are red.", "The leaves fall down.", "I rake the leaves.", "I jump in the big pile!"],
              "questions": [{"q": "What color are the leaves?", "choices": ["red", "blue", "pink"], "answer": "red"},
                            {"q": "What do I jump in?", "choices": ["a pool", "the big pile", "my bed"], "answer": "the big pile"}]},
        "12": {"heading": "The Pumpkin Patch", "lines": ["Ben and Grandpa went to the pumpkin patch.", "They looked for the biggest pumpkin.",
                                                         "Ben found an orange pumpkin by the fence.", "It was too heavy, so Grandpa helped him lift it.",
                                                         "At home, they carved a happy face on it."],
               "questions": [{"q": "Where did Ben and Grandpa go?", "choices": ["the zoo", "the beach", "the pumpkin patch"], "answer": "the pumpkin patch"},
                             {"q": "Who helped Ben lift it?", "choices": ["Grandpa", "Mom", "a friend"], "answer": "Grandpa"},
                             {"q": "What did they carve?", "choices": ["a star", "a happy face", "a cat"], "answer": "a happy face"}]},
    },
    "thanksgiving": {
        "k": {"heading": "Thanksgiving", "lines": ["We sit at the table.", "We eat turkey and pie.", "I see my family.", "I am thankful."],
              "questions": [{"q": "What do we eat?", "choices": ["turkey and pie", "pizza", "soup"], "answer": "turkey and pie"},
                            {"q": "How do I feel?", "choices": ["sad", "thankful", "mad"], "answer": "thankful"}]},
        "12": {"heading": "A Thankful Day", "lines": ["On Thanksgiving, my family comes to our house.", "Grandma brings a warm apple pie.",
                                                      "We help set the table with plates and cups.", "Before we eat, we say what we are thankful for.",
                                                      "I am thankful for my family and friends."],
               "questions": [{"q": "What does Grandma bring?", "choices": ["apple pie", "pumpkin bread", "a salad"], "answer": "apple pie"},
                             {"q": "What do we set the table with?", "choices": ["books", "plates and cups", "toys"], "answer": "plates and cups"}]},
    },
    "valentines": {
        "k": {"heading": "My Valentine", "lines": ["I make a card.", "I draw a red heart.", "I give it to my mom.", "Mom gives me a big hug."],
              "questions": [{"q": "What do I draw?", "choices": ["a red heart", "a dog", "a sun"], "answer": "a red heart"},
                            {"q": "Who gets the card?", "choices": ["my dog", "my mom", "my teacher"], "answer": "my mom"}]},
        "12": {"heading": "Kind Notes", "lines": ["Lily made a valentine for every friend in her class.", "She cut out pink and red hearts.",
                                                  "On each card, she wrote a kind note.", "At school, she put the cards in each mailbox.",
                                                  "Her friends smiled when they read their notes."],
               "questions": [{"q": "What did Lily cut out?", "choices": ["stars", "hearts", "flowers"], "answer": "hearts"},
                             {"q": "What did she write on each card?", "choices": ["a kind note", "a math problem", "a list"], "answer": "a kind note"},
                             {"q": "What did her friends do?", "choices": ["cried", "slept", "smiled"], "answer": "smiled"}]},
    },
    "hundredth_day": {
        "k": {"heading": "100 Days!", "lines": ["Today is the 100th day of school.", "We count to 100.", "I bring 100 buttons.", "We have a party!"],
              "questions": [{"q": "What do I bring?", "choices": ["100 buttons", "a ball", "a hat"], "answer": "100 buttons"},
                            {"q": "What do we have?", "choices": ["a nap", "a party", "a test"], "answer": "a party"}]},
        "12": {"heading": "100 Things", "lines": ["Our class has been in school for 100 days!", "To celebrate, each of us brought 100 small things.",
                                                  "Nora brought 100 buttons in a jar.", "Leo made a chain with 100 paper links.",
                                                  "We counted everything by tens to check."],
               "questions": [{"q": "What did Nora bring?", "choices": ["100 buttons", "100 stickers", "100 beans"], "answer": "100 buttons"},
                             {"q": "What did Leo make?", "choices": ["a hat", "a chain", "a card"], "answer": "a chain"},
                             {"q": "How did they count?", "choices": ["by twos", "by ones", "by tens"], "answer": "by tens"}]},
    },
    "mlk": {
        "k": {"heading": "Dr. King", "lines": ["Dr. King was a leader.", "He had a dream.", "He wanted all people to be kind.", "He was born in January.", "We remember him in winter."],
              "questions": [{"q": "Who was a leader?", "choices": ["Dr. King", "a pilot", "a farmer"], "answer": "Dr. King"},
                            {"q": "What did he have?", "choices": ["a hat", "a dream", "a kite"], "answer": "a dream"}]},
        "12": {"heading": "Martin Luther King Jr.", "lines": ["Martin Luther King Jr. was a great leader.", "He wanted all people to be treated fairly.",
                                                              "He gave a famous speech about his dream.", "He used kind words to help change unfair laws.",
                                                              "We remember him on a Monday in January."],
               "questions": [{"q": "What was Dr. King?", "choices": ["a singer", "a great leader", "a doctor"], "answer": "a great leader"},
                             {"q": "What did his speech tell about?", "choices": ["his dream", "his dog", "his car"], "answer": "his dream"},
                             {"q": "When do we remember him?", "choices": ["in July", "in June", "in January"], "answer": "in January"}]},
    },
    "black_history": {
        "k": {"heading": "Black History Month", "lines": ["February is Black History Month.", "We learn about brave people.", "They helped make our world fair.", "We can be fair too."],
              "questions": [{"q": "What month is it?", "choices": ["February", "May", "July"], "answer": "February"},
                            {"q": "What do we learn about?", "choices": ["brave people", "big trucks", "new toys"], "answer": "brave people"}]},
        "12": {"heading": "The Peanut Scientist", "lines": ["George Washington Carver was a scientist.", "He taught farmers to plant peanuts.", "Peanuts made the soil healthy again.",
                                                           "He found many new ways to use them.", "We remember his good ideas today."],
               "questions": [{"q": "What was George Washington Carver?", "choices": ["a scientist", "a singer", "a pilot"], "answer": "a scientist"},
                             {"q": "What did he teach farmers to plant?", "choices": ["peanuts", "apples", "beans"], "answer": "peanuts"},
                             {"q": "How did peanuts make the soil?", "choices": ["healthy", "dry", "cold"], "answer": "healthy"}]},
    },
    "presidents": {
        "k": {"heading": "Our President", "lines": ["We have a president.", "A president is a leader.", "The president lives in the White House.", "We vote to pick a president.", "Presidents' Day is in February."],
              "questions": [{"q": "Who is a leader?", "choices": ["a president", "a pilot", "a farmer"], "answer": "a president"},
                            {"q": "What do we do to pick a president?", "choices": ["vote", "nap", "hop"], "answer": "vote"}]},
        "12": {"heading": "Abraham Lincoln", "lines": ["Abraham Lincoln was our 16th president.", "He grew up in a log cabin.", "He loved to read books.",
                                                    "He wore a tall hat.", "He worked to keep our country together."],
               "questions": [{"q": "Where did Lincoln grow up?", "choices": ["a log cabin", "a castle", "a boat"], "answer": "a log cabin"},
                             {"q": "What did he love to read?", "choices": ["books", "maps", "comics"], "answer": "books"},
                             {"q": "What did he wear?", "choices": ["a tall hat", "a red coat", "big boots"], "answer": "a tall hat"}]},
    },
    "groundhog": {
        "k": {"heading": "Groundhog Day", "lines": ["It is Groundhog Day.", "The groundhog comes out.", "He sees his shadow.", "He goes back in his hole."],
              "questions": [{"q": "What does he see?", "choices": ["his shadow", "a kite", "a cake"], "answer": "his shadow"},
                            {"q": "Where does he go back?", "choices": ["in his hole", "in a car", "in a bed"], "answer": "in his hole"}]},
        "12": {"heading": "Will Spring Come?", "lines": ["On February 2, we watch a groundhog.", "A groundhog named Phil comes out of his burrow.",
                                                       "If it is sunny, he may see his shadow.", "Then winter may last six more weeks.",
                                                       "If he sees no shadow, spring may come early."],
               "questions": [{"q": "When is Groundhog Day?", "choices": ["February 2", "May 5", "July 4"], "answer": "February 2"},
                             {"q": "What is the groundhog named?", "choices": ["Phil", "Sam", "Max"], "answer": "Phil"},
                             {"q": "What may come early if he sees no shadow?", "choices": ["spring", "a storm", "a party"], "answer": "spring"}]},
    },
    "lunar_new_year": {
        "k": {"heading": "Lunar New Year", "lines": ["It is Lunar New Year.", "We hang red lanterns.", "We get red envelopes.", "We eat dumplings with our family."],
              "questions": [{"q": "What do we hang?", "choices": ["red lanterns", "big hats", "wet socks"], "answer": "red lanterns"},
                            {"q": "What do we eat?", "choices": ["dumplings", "pizza", "toast"], "answer": "dumplings"}]},
        "12": {"heading": "A Happy New Year", "lines": ["Lunar New Year is a big holiday.", "Families share a big meal.",
                                                       "Children get red envelopes.", "People watch a dragon dance.", "Red lanterns glow at night."],
               "questions": [{"q": "What do children get?", "choices": ["red envelopes", "new bikes", "big balloons"], "answer": "red envelopes"},
                             {"q": "What do people watch in the street?", "choices": ["a dragon dance", "a boat race", "a ball game"], "answer": "a dragon dance"},
                             {"q": "When do the lanterns glow?", "choices": ["at night", "at noon", "at lunch"], "answer": "at night"}]},
    },
}


def passage_for(theme: str, band: str) -> dict | None:
    level = "k" if band in ("k", "prek") else "12"
    return (PASSAGES.get(theme) or {}).get(level)


# ---------------------------------------------------------------- "No" sentences for the Yes/No box
# A false sentence must still be a sensible, grammatical sentence a child can check against the story: the same sentence
# with ONE word swapped for another word of the same kind (colour for colour, number for number, month for month), or a
# hand-written false fact below. Never a silly noun ("I see a rocket at the zoo.") and never a disrespectful word about a
# real person: for MLK Day and Black History Month only dates, days and numbers are swapped (plain factual falsehoods).
FALSES: dict[str, dict[str, list[str]]] = {
    "everyday": {"k": ["I have a big dog.", "His name is Sam."],
                 "12": ["It was red with a long yellow tail.", "She took it to the park with her sister."]},
    "winter": {"k": ["It is a hot day.", "We make a little snowman."],
               "12": ["They rolled five big balls of snow.", "Mia gave the snowman a blue hat."]},
    "christmas": {"k": ["I hang a blue ball.", "I see a little tree."],
                  "12": ["Dad put the tray in the hot oven.", "They gave a plate of cookies to their teacher."]},
    "fall": {"k": ["The leaves are green.", "I jump in the little pile!"],
             "12": ["Ben and Grandma went to the pumpkin patch.", "Ben found a green pumpkin by the fence."]},
    "thanksgiving": {"k": ["We eat ham and pie.", "I see my teacher."],
                     "12": ["Grandpa brings a warm apple pie.", "We help set the table with bowls and spoons."]},
    "valentines": {"k": ["I draw a blue heart.", "I give it to my dad."],
                   "12": ["She cut out green and yellow hearts.", "On each card, she drew a big star."]},
    "hundredth_day": {"k": ["We count to 10.", "I bring 50 buttons."],
                      "12": ["Nora brought 100 beans in a jar.", "We counted everything by twos to check."]},
    "mlk": {"k": ["He was born in July.", "We remember him in summer."],
            "12": ["We remember him on a Monday in July.", "We remember him on a Friday in January."]},
    "black_history": {"k": ["May is Black History Month.", "Black History Month is in July."],
                      "12": ["He taught farmers to plant apples.", "He found only one way to use them."]},
    "presidents": {"k": ["The president lives in a castle.", "Presidents' Day is in July."],
                   "12": ["Abraham Lincoln was our 1st president.", "He grew up in a castle."]},
    "groundhog": {"k": ["The groundhog stays in his hole.", "He does not see his shadow."],
                  "12": ["On July 4, we watch a groundhog.", "A groundhog named Max comes out of his burrow."]},
    "lunar_new_year": {"k": ["We hang blue lanterns.", "We eat soup with our family."],
                       "12": ["Children get green envelopes.", "Red lanterns glow at noon."]},
}

# one-word swaps that keep a sentence grammatical: same part of speech, same number (no "one balls")
SAME_KIND: dict[str, list[str]] = {
    "color": ["red", "blue", "green", "yellow", "pink", "purple", "brown"],
    "size": ["big", "little", "small", "tall", "tiny"],
    "number": ["two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"],
    "month": ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"],
    "day": ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"],
    "family": ["mom", "dad", "grandma", "grandpa", "sister", "brother"],
    "temperature": ["hot", "cold", "warm"],
    "time": ["morning", "night", "noon", "evening"],
    "season": ["winter", "summer"],
    "drink": ["cocoa", "milk", "juice", "tea"],
}
SENSITIVE = {"mlk", "black_history"}               # real people: only dates and numbers change
SAFE_KINDS = {"digit", "month", "day", "season", "number"}
# never in a "No" sentence: the old silly fallbacks and words that are disrespectful in a story about a real person
BANNED = {"rocket", "zebra", "robot", "pizza", "volcano", "dinosaur", "zoo", "baker", "mean", "sandcastle", "watermelon",
          "lemonade", "nap", "clown", "bad", "ugly", "lazy", "dumb", "stupid", "hate", "silly"}
_TOK = re.compile(r"^([^\w']*)([\w']+)([^\w']*)$")


def _n(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9' ]", " ", str(s).lower().replace("\u2019", "'"))).strip()


def kind_of(word: str, theme: str = "") -> str | None:
    w = word.lower()
    if re.fullmatch(r"\d+(st|nd|rd|th)?", w): return "digit"
    for k, vs in SAME_KIND.items():
        if w in vs and (theme not in SENSITIVE or k in SAFE_KINDS):
            return k
    return None


def _ordinal(n: int) -> str:
    suf = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf}"


def _alts(core: str, kind: str) -> list[str]:
    if kind == "digit":
        m = re.fullmatch(r"(\d+)(st|nd|rd|th)?", core.lower()); n = int(m[1])
        n2 = n // 2 if n >= 10 else n + 3
        return [_ordinal(n2) if m[2] else str(n2)]
    vs = SAME_KIND[kind]; i = vs.index(core.lower())
    return vs[i + 1:] + vs[:i]


def _article_ok(words: list[str], i: int, new: str) -> bool:
    if i == 0: return True
    prev = words[i - 1].strip(".,!?;:").lower()
    if prev not in ("a", "an"): return True
    return prev == ("an" if new[:1].lower() in "aeiou" or re.match(r"8|11|18", new) else "a")


def swap_false(sentence: str, story: str, theme: str = "") -> str | None:
    """The sentence with one word changed for another of the same kind, or None when it has no such word."""
    words = sentence.split()
    for i, w in enumerate(words):
        m = _TOK.match(w)
        if not m: continue
        pre, core, post = m.groups()
        k = kind_of(core, theme)
        if not k or (core[:1].isupper() and i > 0 and k not in ("month", "day")):   # "White House", "Black History"
            continue
        for alt in _alts(core, k):
            new = alt[:1].upper() + alt[1:] if core[:1].isupper() else alt
            if not _article_ok(words, i, new): continue
            out = " ".join(words[:i] + [pre + new + post] + words[i + 1:])
            if _n(out) not in _n(story): return out
    return None


def false_problem(s: str, lines: list[str], theme: str = "") -> str | None:
    """Why a "No" sentence is not acceptable, or None. Accepted: a hand-written false fact of this very passage, or a story
    sentence with exactly one word swapped for a word of the same kind (with a/an still right)."""
    bad = [t for t in re.findall(r"[a-z]+", s.lower()) if t in BANNED]
    if bad: return f"'{bad[0]}' does not belong in a false sentence"
    ns, nl = _n(s), [_n(x) for x in lines]
    for lv in PASSAGES.values():
        for p in lv.values():
            if [_n(x) for x in p["lines"]] == nl and ns in {_n(f) for f in p.get("false", [])}:
                return None
    ws = s.split()
    for line in lines:
        lw = line.split()
        if len(lw) != len(ws): continue
        diff = [i for i, (a, b) in enumerate(zip(lw, ws)) if a != b]
        if len(diff) != 1: continue
        i = diff[0]; ma, mb = _TOK.match(lw[i]), _TOK.match(ws[i])
        if not (ma and mb) or ma[1] != mb[1] or ma[3] != mb[3] or ma[2].lower() == mb[2].lower(): continue
        ka, kb = kind_of(ma[2], theme), kind_of(mb[2], theme)
        if ka and ka == kb and _article_ok(ws, i, mb[2]):
            return None
    if negated_false_ok(s, lines):
        return None
    if theme in SENSITIVE and story_false_ok(s, lines):
        return None                      # the activity author's own false statement about this story ("Ruby stayed home from school.")
    return "is not a same-kind one-word change of a story sentence (colour for colour, number for number) or a written false fact"


_NEG = re.compile(r"^(.+?) did not (.+)$")


_IRREG_PAST = {"went": "go", "kept": "keep", "made": "make", "gave": "give", "came": "come", "saw": "see", "took": "take", "said": "say",
              "wrote": "write", "spoke": "speak", "stood": "stand", "led": "lead", "read": "read", "ran": "run", "got": "get",
              "won": "win", "built": "build", "taught": "teach", "brought": "bring", "fought": "fight", "sat": "sit", "met": "meet",
              "sang": "sing", "grew": "grow", "knew": "know", "found": "find", "told": "tell", "held": "hold", "rode": "ride",
              "drove": "drive", "flew": "fly", "began": "begin", "became": "become", "chose": "choose", "wore": "wear", "sent": "send",
              "felt": "feel", "left": "leave", "heard": "hear", "paid": "pay", "spent": "spend", "thought": "think"}


def _base_of(v: str) -> str | None:
    """The base verb of a regular or known irregular past-tense verb, else None."""
    if v in _IRREG_PAST: return _IRREG_PAST[v]
    if v.endswith("ied"): return v[:-3] + "y"
    if v.endswith("ed") and len(v) > 3:
        stem = v[:-2]
        return v[:-1] if stem.endswith("e") else (stem[:-1] if len(stem) > 2 and stem[-1] == stem[-2] and stem[-1] not in "lsz" else stem)
    return None


def negated_false_ok(s: str, lines: list[str]) -> bool:
    """True for "<subject> did not <verb> <rest>." when "<subject> <verb-past> <rest>." is a story sentence (a plain
    factual falsehood: "Ruby did not go to a new school.")."""
    ns = _n(s)
    m = _NEG.match(ns)
    if not m: return False
    subj, rest = m.group(1), m.group(2).split()
    if not rest: return False
    for line in lines:
        lw = _n(line).split()
        if len(lw) < 3 or lw[1] in ("was", "were", "is", "are"): continue
        if " ".join(lw[0:1]) == subj and lw[2:] == rest[1:] and lw[1] not in ("not", "did") and _base_of(lw[1]) == rest[0]:
            return True
    return False


def story_false_ok(s: str, lines: list[str]) -> bool:
    """An activity's own hand-written false statement about its story: a short sentence that names something from the
    story, is not itself in the story, and has no silly or disrespectful word."""
    words = _n(s).split()
    if not (3 <= len(s.split()) <= 12 and s.strip()[-1:] in ".!?"): return False
    if [t for t in re.findall(r"[a-z]+", s.lower()) if t in BANNED]: return False
    story_words = {w for x in lines for w in _n(x).split() if len(w) >= 3}
    nl = {_n(x) for x in lines}
    return _n(s) not in nl and bool(set(words) & story_words)


for _t, _lv in FALSES.items():
    for _l, _f in _lv.items():
        PASSAGES[_t][_l]["false"] = list(_f)


# saved automatic theme sets (shared/themes/*.json, made by msautotheme) join the tables above
try:
    from . import themestore as _TS
    _TS.merge(__name__, globals())
except Exception as _e:  # noqa: BLE001 - a broken theme file never breaks an import
    print("themestore:", _e)
