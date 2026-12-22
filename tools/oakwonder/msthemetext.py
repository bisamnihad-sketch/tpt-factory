"""Theme TEXT for multi-section activity pages (Dec 2026): the words and sentences a themed packet is about.

A themed packet (Black History Month, MLK Day, Presidents' Day ...) used to theme only its pictures and header, so its
sentence, writing, word-search and secret-code pages read like any everyday packet ("I see a bell.", "Look at my book.").
This table gives every theme its own child-friendly words, decodable sentences, fill-in sentences, writing prompts and
secret-code messages. The generators use it only when the page has a real theme (never "everyday"), and fall back to the
old generic behaviour when a theme has no entry or cannot fill a block.

Sentences for sentence building are 3-6 words, start with a capital and end with . ! or ?.  Every word in them is a sight
word, a picture word or one of the theme's own words below (multisection.validate checks this).
Real people (Dr. King, Black history heroes) are only named with kind, true, simple facts.
"""
from __future__ import annotations

# theme words a child meets in this theme (used by word searches, list samples, sentence building)
WORDS: dict[str, dict[str, list[str]]] = {
    "mlk": {"k": ["dream", "peace", "kind", "share", "fair", "march", "dove", "hope", "love", "king"],
            "1": ["dream", "peace", "kind", "march", "leader", "speech", "fair", "share", "friend", "dove"],
            "2": ["dream", "peace", "leader", "speech", "march", "fairness", "freedom", "justice", "courage", "equal"]},
    "black_history": {"k": ["brave", "hero", "dream", "drum", "song", "kind", "proud", "king"],
                      "1": ["brave", "hero", "leader", "dream", "freedom", "proud", "music", "honor"],
                      "2": ["bravery", "leader", "freedom", "heroes", "history", "courage", "inventor", "proud"]},
    "presidents": {"k": ["flag", "vote", "medal", "coin", "eagle", "brave"],
                    "1": ["flag", "vote", "leader", "brave", "medal", "honor", "eagle"],
                    "2": ["president", "leader", "vote", "flag", "honest", "brave", "country", "honor"]},
    "groundhog": {"k": ["shadow", "spring", "burrow", "groundhog", "winter", "sunny"],
                   "1": ["shadow", "spring", "burrow", "groundhog", "winter", "sunny", "February"],
                   "2": ["shadow", "spring", "burrow", "groundhog", "winter", "forecast", "February"]},
    "lunar_new_year": {"k": ["dragon", "moon", "drum", "lucky", "lantern"],
                       "1": ["dragon", "lantern", "dumpling", "lucky", "parade", "feast"],
                       "2": ["dragon", "lantern", "dumpling", "festival", "parade", "lucky", "family"]},
    "hundredth_day": {"k": ["count", "crown", "party", "star", "cake"],
                      "1": ["count", "crown", "party", "hundred", "collect"],
                      "2": ["hundred", "count", "collect", "crown", "celebrate"]},
    "valentines": {"k": ["heart", "love", "card", "kind", "friend"],
                    "1": ["heart", "love", "card", "friend", "kind", "share"],
                    "2": ["heart", "friend", "kindness", "love", "card", "share"]},
    "christmas": {"k": ["gift", "star", "tree", "bell", "snow"],
                   "1": ["gift", "star", "tree", "bell", "sleigh", "cookie"],
                   "2": ["present", "sleigh", "cookie", "winter", "family", "carol"]},
    "winter": {"k": ["snow", "sled", "cold", "mitten", "coat"],
                "1": ["snow", "sled", "mitten", "winter", "snowman", "cold"],
                "2": ["winter", "snowman", "mitten", "frozen", "snowflake", "sled"]},
    "thanksgiving": {"k": ["thank", "feast", "pie", "family"],
                      "1": ["thanks", "feast", "family", "thankful", "share"],
                      "2": ["thankful", "grateful", "harvest", "family", "feast", "share"]},
    "fall": {"k": ["leaf", "fall", "apple", "pumpkin"],
              "1": ["leaves", "apple", "pumpkin", "harvest", "autumn"],
              "2": ["autumn", "harvest", "pumpkin", "leaves", "apple"]},
}

# sentence-building sentences, per band ("k" also serves PreK word pages)
SENTENCES: dict[str, dict[str, list[str]]] = {
    "mlk": {"k": ["I have a dream.", "We can be kind.", "We can be fair.", "I like to share.", "Be kind to all.",
                   "We march for peace.", "We can share.", "The dove is for peace."],
             "1": ["I have a dream.", "Dr. King had a dream.", "We can be kind to all.", "The dove is for peace.",
                    "We march for peace.", "Dr. King gave a speech.", "We remember Dr. King.", "Be fair to all."],
             "2": ["Dr. King had a dream.", "We can work for peace.", "Dr. King was a leader.", "We remember Dr. King.",
                    "We can be kind and fair.", "His dream is for all."]},
    "black_history": {"k": ["Ruby was brave.", "We read about heroes.", "I can be brave.", "We can be kind.", "Rosa was brave.",
                             "We can be proud.", "I like the drum.", "Heroes are brave."],
                       "1": ["Ruby Bridges was brave.", "We read about brave heroes.", "Rosa Parks was brave.", "Heroes are brave.",
                              "We can be brave too.", "I have a dream too.", "We remember the heroes.", "We can be proud."],
                       "2": ["We read about brave heroes.", "Ruby Bridges was brave.", "Heroes help us be brave.",
                              "We remember our heroes.", "Carver was a scientist.", "We can be brave and kind."]},
    "presidents": {"k": ["I see the flag.", "The flag is red.", "We can vote.", "A leader is brave."],
                    "1": ["I see the flag.", "The president is a leader.", "We vote for a leader.", "A leader is brave."],
                    "2": ["The president is a leader.", "We vote for a president.", "A leader is honest."]},
    "groundhog": {"k": ["Look at the shadow.", "Spring is here.", "The sun is out.", "I see the groundhog."],
                   "1": ["Look at the shadow.", "Will spring come soon?", "I see the groundhog.", "The groundhog is out."],
                   "2": ["The groundhog is out.", "Look at the shadow.", "Will spring come soon?"]},
    "lunar_new_year": {"k": ["I see a dragon.", "The moon is big.", "We like the dragon."],
                       "1": ["I see a dragon.", "The dragon is lucky.", "The moon is big and round."],
                       "2": ["The dragon is lucky.", "I see the red lantern.", "The moon is big and round."]},
    "hundredth_day": {"k": ["We can count.", "I made a crown.", "We have a party."],
                      "1": ["We can count.", "I made a crown.", "We have a party."],
                      "2": ["We can count.", "I made a crown.", "We have a party."]},
    "valentines": {"k": ["I like my friend.", "I made a card.", "Be kind to all.", "I see a heart."],
                    "1": ["I made a card.", "Be kind to all.", "I like my friend."],
                    "2": ["I made a card.", "Be kind to all.", "I like my friend."]},
    "christmas": {"k": ["I see a gift.", "The star is big.", "We like the tree."]},
    "winter": {"k": ["I see snow.", "We like to sled.", "It is cold."],
                "1": ["I see snow.", "I made a snowman.", "It is cold."]},
    "thanksgiving": {"k": ["We say thank you.", "I like pie."],
                      "1": ["We say thank you.", "I like pie.", "We share."]},
    "fall": {"k": ["I see a leaf.", "The apple is red."]},
}

# fill-in sentences: (sentence with ___, answer, other bank words that would ALSO fit - must not be in the bank)
FILLS: dict[str, list[tuple[str, str, list[str]]]] = {
    "mlk": [("Dr. King had a big ___.", "dream", ["heart", "family"]),
             ("The white dove stands for ___.", "peace", ["love", "hope"]),
             ("We can ___ with our friends.", "share", ["play", "work"]),
             ("It is good to be ___ to others.", "kind", ["fair", "nice"]),
             ("People walked together in a ___.", "march", ["parade", "line"]),
             ("We should be ___ to everyone.", "fair", ["kind", "nice"]),
             ("Dr. King gave a famous ___.", "speech", ["talk"]),
             ("Dr. King was a great ___.", "leader", ["man", "hero"])],
    "black_history": [("Ruby Bridges was ___.", "brave", ["kind", "calm"]),
                       ("Rosa Parks was a ___ woman.", "brave", ["kind", "great"]),
                       ("We read about a ___ in February.", "hero", ["leader"]),
                       ("A good ___ helps others.", "leader", ["hero", "friend"]),
                       ("We can be ___ too.", "brave", ["kind", "proud"]),
                       ("Dr. King had a big ___.", "dream", ["heart"]),
                       ("The ___ keeps a beat.", "drum", ["band"]),
                       ("We are ___ of our heroes.", "proud", ["glad"])],
    "presidents": [("We wave the ___.", "flag", ["banner"]),
                     ("People ___ for a president.", "vote", ["cheer"]),
                     ("The president is a ___.", "leader", ["hero"]),
                     ("A good leader is ___.", "brave", ["kind", "honest"])],
    "groundhog": [("The groundhog looks for its ___.", "shadow", []),
                    ("The groundhog lives in a ___.", "burrow", ["hole"]),
                    ("If there is no shadow, ___ is near.", "spring", []),
                    ("Groundhog Day is in ___.", "February", ["winter"])],
    "lunar_new_year": [("We watch the ___ dance.", "dragon", []),
                        ("Red ___ are lucky.", "lanterns", []),
                        ("We eat ___ with our family.", "dumplings", ["dinner"]),
                        ("The ___ is full and round.", "moon", [])],
    "hundredth_day": [("Today is the ___ day of school.", "100th", ["first"]),
                       ("We count to ___.", "100", ["10", "50"]),
                       ("I made a ___ for the 100th day.", "crown", ["hat"]),
                       ("We have a 100th day ___.", "party", ["snack"])],
    "valentines": [("I made a ___ for my friend.", "card", ["gift"]),
                     ("I drew a red ___.", "heart", []),
                     ("Be ___ to your friends.", "kind", ["nice", "good"])],
    "christmas": [("We put a ___ on the tree.", "star", []),
                    ("I got a ___ on Christmas.", "gift", ["present"]),
                    ("We hear the ___ ring.", "bell", ["bells"])],
    "winter": [("We play in the ___.", "snow", []),
                ("I wear my ___ when it is cold.", "mittens", ["coat", "hat"]),
                ("We ride down the hill on a ___.", "sled", [])],
    "thanksgiving": [("We say ___ you.", "thank", ["thanks"]),
                      ("We share a big ___.", "feast", ["dinner", "meal"]),
                      ("I like pumpkin ___.", "pie", ["bread"])],
    "fall": [("The ___ fall from the trees.", "leaves", []),
              ("I pick a red ___.", "apple", []),
              ("We carve a ___.", "pumpkin", [])],
}

# writing prompts: activity type -> list of (title, starters or None). Titles may use simple HTML bold like the presets.
WRITING: dict[str, dict[str, list[tuple[str, list[str] | None]]]] = {
    "mlk": {
        "opinion_writing": [("<b>What</b> is the best way to be kind? Why?", ["I think", "because", "That is why"]),
                             ("<b>What</b> is your dream for the world?", ["My dream is", "because", "That is why"])],
        "friendly_letter": [("<b>Write</b> a letter to Dr. King.", ["Dear Dr. King,", "", "", "From,"])],
        "list_writing": [("<b>List</b> ways to be kind and fair.", None), ("<b>List</b> words that describe Dr. King.", None)],
        "how_to_writing": [("<b>Tell</b> how to be a kind friend.", ["First,", "Next,", "Last,"])],
        "_": [("<b>Write</b> about Dr. King's dream.", None), ("<b>Write</b> how you can be kind today.", None)],
    },
    "black_history": {
        "opinion_writing": [("<b>Which</b> hero would you like to meet? Why?", ["I think", "because", "That is why"]),
                             ("<b>What</b> makes a person a hero?", ["I think", "because", "That is why"])],
        "friendly_letter": [("<b>Write</b> a letter to a hero.", ["Dear Hero,", "", "", "From,"])],
        "list_writing": [("<b>List</b> words that describe a hero.", None), ("<b>List</b> ways to be brave and kind.", None)],
        "how_to_writing": [("<b>Tell</b> how to be a brave friend.", ["First,", "Next,", "Last,"])],
        "_": [("<b>Write</b> about a brave hero.", None), ("<b>Write</b> how you can be brave.", None)],
    },
    "presidents": {
        "opinion_writing": [("<b>What</b> makes a good leader? Why?", ["I think", "because", "That is why"])],
        "friendly_letter": [("<b>Write</b> a letter to the president.", ["Dear President,", "", "", "From,"])],
        "list_writing": [("<b>List</b> words that describe a good leader.", None)],
        "_": [("<b>Write</b> about a president.", None)],
    },
    "groundhog": {
        "opinion_writing": [("<b>Will</b> the groundhog see its shadow? Why?", ["I think", "because", "That is why"])],
        "list_writing": [("<b>List</b> signs that spring is near.", None)],
        "_": [("<b>Write</b> about Groundhog Day.", None)],
    },
    "lunar_new_year": {
        "list_writing": [("<b>List</b> things you see at Lunar New Year.", None)],
        "_": [("<b>Write</b> about the Lunar New Year.", None)],
    },
    "hundredth_day": {
        "list_writing": [("<b>List</b> ways to show 100.", None)],
        "_": [("<b>Write</b> about the 100th day of school.", None)],
    },
    "valentines": {
        "friendly_letter": [("<b>Write</b> a valentine to a friend.", ["Dear", "", "", "Love,"])],
        "_": [("<b>Write</b> about a kind friend.", None)],
    },
}

# list-writing sample answers (what a child might list)
LISTS: dict[str, list[str]] = {
    "mlk": ["share", "help", "be kind", "be fair", "listen"],
    "black_history": ["brave", "kind", "strong", "proud", "helpful"],
    "presidents": ["brave", "honest", "fair", "kind"],
    "groundhog": ["sunshine", "buds", "birds", "warm days"],
    "lunar_new_year": ["lanterns", "dragon", "dumplings", "fireworks"],
    "hundredth_day": ["10 tens", "100 pennies", "50 + 50", "20 fives"],
    "valentines": ["a card", "a heart", "a hug", "kind words"],
}

# secret-code messages, per band
CODES: dict[str, dict[str, list[str]]] = {
    "mlk": {"k": ["I HAVE A DREAM.", "BE KIND.", "PEACE."],
             "1": ["I HAVE A DREAM.", "WE CAN BE KIND.", "PEACE FOR ALL.", "BE FAIR."],
             "2": ["I HAVE A DREAM.", "WE MARCH FOR PEACE.", "BE KIND AND FAIR.", "DR. KING WAS BRAVE."]},
    "black_history": {"k": ["BE BRAVE.", "I AM PROUD.", "BE KIND."],
                       "1": ["RUBY WAS BRAVE.", "BE A HERO.", "BE KIND.", "DREAM BIG."],
                       "2": ["HEROES ARE BRAVE.", "WE REMEMBER OUR HEROES.", "BE BRAVE AND KIND.", "DREAM BIG."]},
    "presidents": {"k": ["I SEE A FLAG.", "BE BRAVE.", "VOTE."],
                    "1": ["WE WAVE THE FLAG.", "A LEADER IS BRAVE.", "WE VOTE.", "BE HONEST."],
                    "2": ["PRESIDENTS ARE LEADERS.", "PEOPLE VOTE.", "BE HONEST.", "WAVE THE FLAG."]},
    "groundhog": {"k": ["SPRING IS NEAR.", "SEE MY SHADOW.", "SUNNY DAY."],
                   "1": ["WILL HE SEE HIS SHADOW?", "SPRING IS NEAR.", "BACK TO THE BURROW.", "SUNNY DAY."],
                   "2": ["DID THE GROUNDHOG SEE ITS SHADOW?", "SPRING IS COMING.", "SIX MORE WEEKS?", "BACK TO THE BURROW."]},
    "lunar_new_year": {"k": ["HAPPY NEW YEAR.", "LUCKY DAY.", "RED LANTERNS."],
                       "1": ["HAPPY LUNAR NEW YEAR.", "WATCH THE DRAGON.", "RED LANTERNS.", "GOOD LUCK."],
                       "2": ["HAPPY LUNAR NEW YEAR.", "THE DRAGON DANCE.", "RED ENVELOPES.", "GOOD LUCK TO ALL."]},
    "hundredth_day": {"k": ["100 DAYS.", "I CAN COUNT.", "HOORAY!"],
                      "1": ["100 DAYS OF SCHOOL.", "I CAN COUNT TO 100.", "HOORAY!", "WE DID IT."],
                      "2": ["100 DAYS OF SCHOOL.", "WE COUNTED TO 100.", "HOORAY FOR US!", "100 DAYS SMARTER."]},
    "valentines": {"k": ["BE MINE.", "I LOVE YOU.", "BE KIND."],
                    "1": ["BE MY VALENTINE.", "BE MINE.", "YOU ARE KIND.", "I LOVE YOU."],
                    "2": ["BE MY VALENTINE.", "YOU ARE A GOOD FRIEND.", "BE KIND.", "I LOVE YOU."]},
}


def _band(band: str) -> str:
    return "k" if band in ("k", "prek") else band if band in ("1", "2") else "1"


def themed(theme: str) -> bool:
    return bool(theme) and theme != "everyday"


def words(theme: str, band: str, max_len: int = 99) -> list[str]:
    if not themed(theme):
        return []
    return [w for w in (WORDS.get(theme) or {}).get(_band(band), []) if w.isalpha() and w.islower() and len(w) <= max_len]


def sentences(theme: str, band: str) -> list[str]:
    if not themed(theme):
        return []
    t = SENTENCES.get(theme) or {}
    out = list(t.get(_band(band)) or [])
    # a longer grade may also use the shorter grade's sentences
    if _band(band) != "k":
        out += [s for s in t.get("k", []) if s not in out]
    return [s for s in out if 3 <= len(s.split()) <= 6]


def vocab(theme: str) -> set[str]:
    """Every theme word (all bands), lower case, for the sentence validator."""
    out: set[str] = set()
    for ws in (WORDS.get(theme) or {}).values():
        out |= {w.lower() for w in ws}
    for ss in (SENTENCES.get(theme) or {}).values():      # names and words the theme sentences use (Ruby, Dr, heroes ...)
        out |= {w.strip(".?!,'").lower() for x in ss for w in x.split()}
    return out


def fills(theme: str) -> list[tuple[str, str, list[str]]]:
    return list(FILLS.get(theme) or []) if themed(theme) else []


def writing(theme: str, atype: str) -> list[tuple[str, list[str] | None]]:
    if not themed(theme):
        return []
    d = WRITING.get(theme) or {}
    return list(d.get(atype) or d.get("_") or [])


def lists(theme: str) -> list[str]:
    return list(LISTS.get(theme) or []) if themed(theme) else []


def codes(theme: str, band: str) -> list[str]:
    if not themed(theme):
        return []
    return list((CODES.get(theme) or {}).get(_band(band)) or [])


# saved automatic theme sets (shared/themes/*.json, made by msautotheme) join the tables above
try:
    from . import themestore as _TS
    _TS.merge(__name__, globals())
except Exception as _e:  # noqa: BLE001 - a broken theme file never breaks an import
    print("themestore:", _e)
