"""Curated word facts the multi-section validators check against (rhymes by SOUND, syllables, blends, CVCe, vowel teams,
digraphs, compound words, picture categories, picture sequences, step stories).

Every table is hand-checked. A planner may only use a word that is listed here for the skill it practices, and the
validator refuses anything else - so "sun / fan" can never be printed as a rhyme again (they end in different sounds).
"""
from __future__ import annotations

# ---------------------------------------------------------------- rhymes: the key is the ending SOUND (vowel + what follows)
# Words with different spellings but the same sound share a key (rain / plane / train, light / kite, key / tree).
RHYME_SETS = {
    "at": "cat hat bat mat rat sat flat", "an": "can fan man pan van ran snowman", "ap": "cap map nap tap clap",
    "ag": "bag rag tag wag flag", "ack": "back pack sack snack backpack", "am": "ham jam ram", "ig": "big dig pig wig",
    "in": "pin fin win tin chin", "it": "sit hit kit bit", "ip": "lip dip hip zip ship", "id": "kid lid hid did",
    "ish": "fish dish wish", "op": "hop mop top pop stop", "ot": "hot pot dot cot", "og": "dog log frog fog jog",
    "ock": "sock clock rock lock", "ox": "fox box ox", "ug": "bug hug mug rug jug", "um": "drum gum plum hum",
    "un": "sun bun run fun", "up": "cup pup", "us": "bus plus", "ut": "cut hut nut", "ub": "tub cub rub",
    "uck": "duck truck luck", "et": "wet net pet jet vet", "en": "hen pen ten men", "ed": "bed red sled bread",
    "ell": "bell shell well tell yell", "elf": "elf shelf self", "ake": "cake lake rake snake bake make cupcake snowflake",
    "ate": "skate plate gate eight", "ail": "snail mail tail whale nail pail", "ain": "rain train chain cane plane",
    "ay": "day play hay tray say sleigh", "ar": "car star jar far", "art": "heart cart part", "ard": "card yard hard",
    "ee": "bee tree three see key knee tea", "eal": "seal wheel meal heel", "ite": "kite bite light night white",
    "ie": "pie tie fly sky eye", "oat": "boat coat goat note", "oh": "snow bow grow crow", "own": "crown clown down town brown gown",
    "ouse": "mouse house", "oon": "moon spoon balloon soon noon", "ook": "book cook look hook", "all": "ball tall wall fall gumball snowball",
    "ing": "ring king sing swing wing", "air": "bear pear chair hair", "ird": "bird third", "edal": "medal pedal petal",
    "ove": "dove glove love", "and": "hand sand band stand", "oot": "boot fruit suit", "ift": "gift lift", "eer": "reindeer deer ear cheer",
    "andy": "candy handy sandy", "one": "cone bone phone pinecone", "ose": "rose nose hose", "ice": "rice mice dice",
    "orn": "corn horn born", "andle": "candle handle", "itten": "mitten kitten",
}
RIME: dict[str, str] = {}
for _k, _ws in RHYME_SETS.items():
    for _w in _ws.split():
        assert _w not in RIME, f"{_w} is listed under two rhyme sounds"
        RIME[_w] = _k


def rhymes(a: str, b: str) -> bool:
    a, b = a.lower(), b.lower()
    return a != b and a in RIME and RIME.get(a) == RIME.get(b)


# K reads short decodable words; trickier spellings (eye, knee, eight ...) wait for 1st/2nd grade
RHYME_HARD = set("eye key knee tea fly sky pie tie ear deer suit fruit rice dice mice hose rose nose cone bone phone gown crow snow bow grow "
                 "town down noon soon hook cook look hair pear bear eight heel meal wheel seal kitten mitten handle candle pedal petal medal "
                 "sleigh whale chain plane cane light night white bite cheer reindeer snowflake pinecone balloon gumball snowball backpack "
                 "snowman cupcake handy sandy candy horn born corn self shelf plus suit third".split())
def _is_cvc(w: str) -> bool:
    return len(w) == 3 and w[1] in "aeiou" and w[0] not in "aeiou" and w[2] not in "aeiouwy"


# Kindergarten reads CVC words plus a few very common ones
RHYME_K = sorted(w for w in RIME if (_is_cvc(w) or w in {"car", "star", "jar", "far", "bee", "see", "tree", "ball", "tall", "wall", "fall",
                                                          "cake", "make", "lake", "rake", "book", "look", "cook", "day", "play", "say",
                                                          "ring", "king", "sing", "duck", "sock", "rock", "fish", "dish", "wish"}) and w not in RHYME_HARD)
RHYME_1 = sorted(w for w in RIME if w not in {"eye", "knee", "eight", "ear"})

# ---------------------------------------------------------------- syllables (claps) for picture words
SYL = {"snowman": 2, "mitten": 2, "sled": 1, "penguin": 2, "bear": 1, "igloo": 2, "snowflake": 2, "hat": 1, "boot": 1, "cocoa": 2,
       "snowball": 2, "seal": 1, "walrus": 2, "fox": 1, "log": 1, "owl": 1, "pinecone": 2, "reindeer": 2, "coat": 1, "sock": 1,
       "gift": 1, "bell": 1, "ornament": 3, "stocking": 2, "star": 1, "elf": 1, "cookie": 2, "wreath": 1, "holly": 2,
       "sleigh": 1, "drum": 1, "candle": 2, "leaf": 1, "pumpkin": 2, "apple": 2, "acorn": 2, "scarecrow": 2, "corn": 1, "rake": 1,
       "basket": 2, "mushroom": 2, "pie": 1, "turkey": 2, "potato": 3, "cat": 1, "dog": 1, "ball": 1, "kite": 1, "book": 1, "duck": 1,
       "fish": 1, "frog": 1, "bee": 1, "sun": 1, "hen": 1, "pig": 1, "boat": 1, "cupcake": 2, "balloon": 2, "turtle": 2, "bed": 1,
       "pan": 1, "heart": 1, "train": 1, "car": 1, "bird": 1, "tree": 1, "skate": 1, "present": 2, "pot": 1, "ham": 1, "candy": 2,
       "lollipop": 3, "bow": 1, "bag": 1, "cake": 1, "crown": 1, "medal": 2, "gumball": 2, "banner": 2, "button": 2, "pencil": 2,
       "backpack": 2, "trumpet": 2, "hand": 1, "flag": 1, "gumdrop": 2, "ribbon": 2, "dove": 1, "microphone": 3, "card": 1, "pup": 1,
       "kid": 1, "bus": 1, "hug": 1, "map": 1, "banana": 3, "mouse": 1, "moon": 1, "snake": 1, "fan": 1, "cup": 1, "spoon": 1,
       "chair": 1, "key": 1, "shell": 1, "clown": 1, "bun": 1, "sunflower": 3, "wishbone": 2, "santa": 2, "teddy": 2, "elephant": 3,
       "tomato": 3, "carrot": 2, "lemon": 2, "dinosaur": 3, "unicorn": 3, "octopus": 3, "volcano": 3, "piano": 3, "kangaroo": 3,
       # February themes
       "quilt": 1, "peanut": 2, "paintbrush": 2, "globe": 1, "coin": 1, "capitol": 3, "groundhog": 2, "burrow": 2, "shadow": 2, "calendar": 3,
       "dragon": 2, "dumpling": 2, "fireworks": 2, "orange": 2, "teapot": 2, "lantern": 2, "eagle": 2, "goat": 1, "ox": 1, "cloud": 1,
       "sprout": 1, "bowl": 1, "books": 1, "drum": 1}
SYL_WORDS_1 = "cat dog sun hat bus map cup star bell tree fish frog duck sock kite book cake boat".split()
SYL_WORDS_2 = "pencil rabbit muffin kitten mitten basket button candle cookie apple turtle tiger zebra pizza rocket wagon".split()
SYL_WORDS_3 = "banana elephant octopus dinosaur tomato potato butterfly lollipop kangaroo umbrella".split()
for _w in SYL_WORDS_2: SYL.setdefault(_w, 2)
for _w in SYL_WORDS_3: SYL.setdefault(_w, 3)
for _w in SYL_WORDS_1: SYL.setdefault(_w, 1)

# ---------------------------------------------------------------- picture categories (sorting); a picture may be in several
CATEGORY = {
    "food": "cake cupcake candy gumball gumdrop gumdrop_red cookie pie apple corn corn_cob potato ham lollipop hot_cocoa candy_cane gingerbread_man banana dumpling orange peanut rice_bowl carrot",
    "animal": "penguin polar_bear seal walrus fox arctic_fox owl reindeer squirrel turkey cat dog duck fish frog bee hen pig bird turtle dove pup valentine_cat mouse snake groundhog eagle goat ox",
    "clothes": "mitten boot coat sock winter_hat_red santa_hat pilgrim_hat stocking",
    "school": "pencil book backpack bus lunch_bag paintbrush books",
    "party": "balloon banner crown cake cupcake star_balloon gumball candy trumpet ribbon medal gift gift_bag fireworks lantern",
    "plant": "leaf pumpkin acorn pinecone pine_tree tree_pine christmas_tree flower flower_round mushroom sunflower oak_leaf maple_leaf holly corn sprout",
    "toy": "ball kite teddy_bear toy_car toy_train drum balloon",
}
CAT_SETS = {k: set(v.split()) for k, v in CATEGORY.items()}
CAT_LABEL = {"food": "Food", "animal": "Animals", "clothes": "Clothes", "school": "School", "party": "Party", "plant": "Plants", "toy": "Toys"}
# pairs of groups a picture can only be in one of (so every picture has one right box)
CAT_PAIRS = [("food", "animal"), ("animal", "clothes"), ("party", "school"), ("food", "clothes"), ("animal", "plant"), ("food", "toy"),
             ("animal", "toy"), ("clothes", "food"), ("school", "food"), ("plant", "clothes"), ("school", "animal")]


def cat_of(pic: str, pair: tuple[str, str]) -> str | None:
    a, b = (pic in CAT_SETS[pair[0]]), (pic in CAT_SETS[pair[1]])
    return pair[0] if a and not b else pair[1] if b and not a else None


# ---------------------------------------------------------------- phonics patterns (word -> pattern)
BLENDS = {"sl": "sled slide sleep slip slow sleigh", "sn": "snow snack snail snake snap sniff", "st": "star stop step stick stamp stocking",
          "fl": "flag flower fly flip flat", "fr": "frog free fruit fresh", "tr": "tree train truck trumpet tray trip",
          "dr": "drum dress drip drop", "cr": "crown crab crib crayon crow", "gr": "grapes green grass grab grin",
          "pl": "plate plant plum play plus", "bl": "block blue black blow", "br": "bread brick brush brown",
          "cl": "clock clap cloud clown clip", "gl": "glove glass glue globe", "sk": "skate skip sky skunk", "sw": "swing swim sweep",
          "sp": "spoon spot spin spill", "sm": "smile smell small"}
BLEND_OF = {w: k for k, ws in BLENDS.items() for w in ws.split()}
# CVCe pairs: short word -> the long-vowel word made by a silent e
CVCE_PAIRS = {"cap": "cape", "kit": "kite", "tub": "tube", "hop": "hope", "pin": "pine", "can": "cane", "not": "note", "rob": "robe",
              "tap": "tape", "cub": "cube", "hid": "hide", "rid": "ride", "man": "mane", "mad": "made", "cod": "code", "dim": "dime",
              "fin": "fine", "pan": "pane", "rat": "rate", "slid": "slide", "plan": "plane", "glob": "globe", "us": "use"}
CVCE = "cake rake skate kite snake cone bone cube plate gate game bike hive rope rose nose flute slide smile globe tape vase lake bake make ride hide five nine home note mule tube cape pine".split()
CVCE_VOWEL = {w: next(c for c in w[:-1][::-1] if c in "aeiou") for w in CVCE}
VOWEL_TEAMS = {"ai": "rain snail train mail nail tail paint wait", "ay": "day play tray hay say gray", "ee": "bee tree feet sheep three seed green",
               "ea": "leaf seal tea read beach peach meat team", "oa": "boat coat goat soap road toad", "ow": "snow bow crow grow slow",
               "oo": "moon spoon boot food pool", "igh": "light night high bright", "ie": "pie tie lie"}
TEAM_OF = {w: k for k, ws in VOWEL_TEAMS.items() for w in ws.split()}
# wrong spellings children make for each vowel-team word (sound kept, team swapped) - never real words
TEAM_MISSPELL = {"rain": "rane", "snail": "snale", "train": "trane", "mail": "male*", "nail": "nale", "tail": "tale*", "paint": "pante",
                 "wait": "wate", "day": "dai", "play": "plai", "tray": "trai", "hay": "hai", "say": "sai", "gray": "grai",
                 "bee": "bea", "tree": "trea", "feet": "feat*", "sheep": "sheap", "three": "threa", "seed": "sead", "green": "grean",
                 "leaf": "leef", "seal": "seel", "tea": "tee*", "read": "reed*", "beach": "beech*", "peach": "peech", "meat": "meet*", "team": "teem",
                 "boat": "bote", "coat": "cote", "goat": "gote", "soap": "sope", "road": "rode*", "toad": "tode",
                 "snow": "snoa", "bow": "boa*", "crow": "croa", "grow": "groa", "slow": "sloa", "moon": "mune", "spoon": "spune",
                 "boot": "bute", "food": "fude", "pool": "pule", "light": "lite", "night": "nite", "high": "hie", "bright": "brite",
                 "pie": "pigh", "tie": "tigh", "lie": "ligh"}
# a starred misspelling is ALSO a real word (male/tale/feat/reed/meet/rode ...) - never offered as the "wrong" spelling
TEAM_WRONG = {w: m for w, m in TEAM_MISSPELL.items() if not m.endswith("*")}
DIGRAPHS = {"sh": "ship shell sheep shoe fish dish brush shop", "ch": "chair cheese chick chin lunch bench chip", "th": "thumb three bath moth teeth thin",
            "wh": "wheel whale white whisk", "ck": "duck sock clock rock sack kick"}
DIGRAPH_OF = {w: k for k, ws in DIGRAPHS.items() for w in ws.split()}
COMPOUNDS = {"snowman": ("snow", "man"), "snowball": ("snow", "ball"), "snowflake": ("snow", "flake"), "pinecone": ("pine", "cone"),
             "cupcake": ("cup", "cake"), "gumball": ("gum", "ball"), "gumdrop": ("gum", "drop"), "backpack": ("back", "pack"),
             "sunflower": ("sun", "flower"), "popcorn": ("pop", "corn"), "rainbow": ("rain", "bow"), "starfish": ("star", "fish"),
             "football": ("foot", "ball"), "mailbox": ("mail", "box"), "lunchbox": ("lunch", "box"), "sailboat": ("sail", "boat"),
             "raincoat": ("rain", "coat"), "doghouse": ("dog", "house"), "teapot": ("tea", "pot"), "toothbrush": ("tooth", "brush"),
             "birdhouse": ("bird", "house"), "firefly": ("fire", "fly"), "fireplace": ("fire", "place"), "wishbone": ("wish", "bone"),
             "mushroom": ("mush", "room"), "reindeer": ("rein", "deer"), "bedroom": ("bed", "room"), "sunshine": ("sun", "shine"),
             "playground": ("play", "ground"), "goldfish": ("gold", "fish"), "seashell": ("sea", "shell"), "snowglobe": ("snow", "globe"),
             "notebook": ("note", "book"), "cookbook": ("cook", "book"), "homework": ("home", "work"), "bathtub": ("bath", "tub")}

# ---------------------------------------------------------------- sequencing: three pictures that happen in order, per theme
# (picture frames drawn for the classic "sequence_123" pages; every frame was opened and checked)
SEQUENCES = {
    # snowman_build_2 and _3 both show a finished snowman (no clear order), so that set is not offered
    "candle": (["candle_new", "candle_burning", "candle_melted"], ("winter", "christmas", "hundredth_day"), ["The candle is new.", "We light the candle.", "The candle melts down."]),
    "cookie_bake": (["cookie_dough", "cookie_oven", "cookie_done"], ("christmas", "winter"), ["Mix the cookie dough.", "Bake the cookies.", "The cookies are done."]),
    "present": (["present_closed", "present_ripping", "present_open"], ("christmas",), ["Here is a gift.", "Rip the paper.", "Open the gift."]),
    "kite": (["kite_ground", "kite_lift", "kite_high"], ("everyday",), ["The kite is on the grass.", "The kite lifts up.", "The kite flies high."]),
    "pumpkin": (["pumpkin_seed", "pumpkin_sprout", "pumpkin"], ("fall", "thanksgiving"), ["Plant a seed.", "A sprout grows.", "Now it is a pumpkin."]),
    "turkey": (["turkey_sleep", "turkey_wake"], ("thanksgiving",), []),
    "cup_wash": (["cup_dirty", "cup_suds", "cup_dry"], (), ["The cup is dirty.", "Wash it with soap.", "Dry the cup."]),
    "plate_wash": (["plate_dirty", "plate_suds", "plate_dry"], (), ["The plate is dirty.", "Wash it with soap.", "Dry the plate."]),
    "cookie_eat": (["cookie", "cookie_bitten", "crumbs"], ("christmas", "valentines", "hundredth_day", "everyday"), ["Here is a cookie.", "Take a bite.", "Only crumbs are left."]),
}
SEQ_FRAMES = {f for v in SEQUENCES.values() for f in v[0]}
# things a child can tell "how to make" for each theme (how-to writing, first/next/last)
HOWTO = {"winter": ["snowman", "snowball", "cup of cocoa"], "christmas": ["cookie", "gift", "card"], "fall": ["pie", "leaf pile"],
         "thanksgiving": ["pie", "thank-you card"], "valentines": ["card", "cupcake"], "hundredth_day": ["crown", "cupcake"],
         "mlk": ["card", "poster"], "everyday": ["sandwich", "kite"],
         "black_history": ["poster", "paper quilt square"], "presidents": ["paper flag", "paper hat"],
         "groundhog": ["groundhog puppet", "shadow puppet"], "lunar_new_year": ["paper lantern", "red envelope"]}
# text-only step stories (read and number the steps) - general enough for every theme, plus themed ones
STEPS = {
    "_": [["Wake up.", "Get dressed.", "Eat breakfast."], ["Get a cup.", "Pour the milk.", "Drink the milk."],
          ["Get a book.", "Open the book.", "Read the book."], ["Wash your hands.", "Eat lunch.", "Throw away the trash."],
          ["Get your coat.", "Put it on.", "Go outside."], ["Get the paper.", "Draw a picture.", "Show your teacher."]],
    "winter": [["Roll a big snowball.", "Put a small one on top.", "Add a hat and a scarf."], ["Put on your mittens.", "Go out in the snow.", "Ride the sled down the hill."],
               ["Heat the milk.", "Stir in the cocoa.", "Sip the hot cocoa."]],
    "christmas": [["Get a tree.", "Hang the lights.", "Put a star on top."], ["Wrap the gift.", "Add a bow.", "Give it to a friend."],
                  ["Mix the dough.", "Bake the cookies.", "Eat a cookie."]],
    "fall": [["Plant a seed.", "Water the sprout.", "Pick the pumpkin."], ["The leaves turn red.", "The leaves fall down.", "Rake the leaves."]],
    "thanksgiving": [["Set the table.", "Eat the feast.", "Clean up the plates."], ["Bake the pie.", "Cut the pie.", "Eat a slice."]],
    "valentines": [["Fold the paper.", "Cut out a heart.", "Give it to a friend."], ["Get a card.", "Write your name.", "Give the card away."]],
    "hundredth_day": [["Count to 100.", "Make a crown.", "Wear the crown."], ["Get 100 buttons.", "Put them in groups of ten.", "Count the groups."],
                      ["Blow up the balloons.", "Hang the banner.", "Have a 100th day party."]],
    "mlk": [["Read about Dr. King.", "Talk about his dream.", "Write your own dream."], ["Get a paper heart.", "Write a kind word.", "Give it to a friend."],
           ["Learn about Dr. King.", "Make a peace sign.", "Share it with the class."], ["Read a book about Dr. King.", "Draw his dream.", "Tell the class about it."]],
    "black_history": [["Pick a book.", "Read about a brave leader.", "Tell a friend what you learned."], ["Cut paper squares.", "Draw a picture on each one.", "Put them together to make a quilt."],
                    ["Pick a hero.", "Learn what the hero did.", "Write one brave thing."], ["Read about Black History Month.", "Draw a hero.", "Share your picture."]],
    "presidents": [["Fold the paper.", "Color the stripes.", "Wave the flag."], ["Write your name on a card.", "Put the card in the box.", "Count the votes."]],
    "groundhog": [["The groundhog wakes up.", "He comes out of his hole.", "He looks for his shadow."], ["Look at the sky.", "Check for the sun.", "Tell if spring is near."]],
    "lunar_new_year": [["Hang the red lanterns.", "Eat the dumplings.", "Watch the dragon dance."], ["Get a red envelope.", "Open it with care.", "Say thank you."]],
}


# ---------------------------------------------------------------- groupings: ONE idea behind every choose / sort / match block
# A grouping maps a word (or a picture's word) to a group key. "Same group" is the right answer:
#   rhyme -> ending sound, syllables -> claps, blend/team/digraph -> the letter pattern, cvce -> long|short vowel, category -> food|animal...
# A new phonics or vocabulary skill is a new table here plus one line in GROUPINGS - no renderer code.
def _cvce_group(w: str):
    return "long vowel" if w in CVCE else "short vowel" if w in CVCE_PAIRS else None


GROUPINGS = {
    "rhyme": lambda w: RIME.get(w),
    "syllables": lambda w: SYL.get(w),
    "blend": lambda w: BLEND_OF.get(w),
    "team": lambda w: TEAM_OF.get(w),
    "digraph": lambda w: DIGRAPH_OF.get(w),
    "cvce": _cvce_group,
}
# words a grouping may print, per band (pictures come from the theme)
GROUP_WORDS = {
    "rhyme": {"prek": RHYME_K, "k": RHYME_K, "1": RHYME_1, "2": RHYME_1},
    "syllables": {"_": SYL_WORDS_1 + SYL_WORDS_2 + SYL_WORDS_3},
    "blend": {"_": sorted(BLEND_OF)},
    "team": {"_": sorted(TEAM_OF)},
    "digraph": {"_": sorted(DIGRAPH_OF)},
    "cvce": {"_": sorted(set(CVCE) | set(CVCE_PAIRS))},
}


def group(kind: str, w, cats=None):
    """Group key of a word / picture under a grouping. category needs the pair of categories in play."""
    if isinstance(w, dict): w = w.get("obj") if kind == "category" else w.get("word") or w.get("obj")
    if kind == "category":
        return cat_of(w, tuple(cats)) if cats else None
    return GROUPINGS[kind](str(w).lower())


def head_label(kind: str, g, example: str = "") -> str:
    if kind == "rhyme": return f"rhymes with {example}"
    if kind == "syllables": return f"{g} clap" + ("s" if g != 1 else "")
    if kind == "category": return CAT_LABEL[g]
    return str(g)


# saved automatic theme sets (shared/themes/*.json, made by msautotheme) join the tables above
try:
    from . import themestore as _TS
    _TS.merge(__name__, globals())
except Exception as _e:  # noqa: BLE001 - a broken theme file never breaks an import
    print("themestore:", _e)
