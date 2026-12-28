"""The activities engine: ONE page template, driven by data, for every subject, skill, grade band and theme.

A page = header (owl, title, skill line) + 5-6 numbered sections + Well Done strip + footer, with an answer key.
What goes in the sections is DATA:

  SKILLS[skill]   a preset: title, the words that name it, header lines, and per grade band a list of
                  (block, params) sections. Params may hold per-band values: {"prek": 2, "_": 3}.
  TYPE_SKILL      activity type -> skill (optionally per band, or chosen by words in the activity title).
  GENERATORS      block -> fn(ctx, **params) that fills a block with content for the band and theme:
                  words from mswords' tables (GROUPINGS: rhyme, syllables, blends ... = "same group is right"),
                  pictures from the theme (mstheme), numbers sized for the band.
  An activity may also carry its own "sections": [{"block": "pick_word", "kind": "rhyme", ...}] in content.json;
  those are generated (or, when a section is already complete, used as written) and validated the same way.

Adding a subject or theme needs data, not renderer code: a new word skill = a mswords table + a GROUPINGS line + a
SKILLS preset; a new theme = a PICTURES list in mstheme; a new activity type = one TYPE_SKILL line.
The ten older families (counting ... reading) are presets of the same engine whose sections come from their own recipe.
See docs/activities-renderer.md.
"""
from __future__ import annotations

import re
import string

from . import multisection as MS
from . import mstheme as TH
from . import mswords as W
from . import msblocks as B
from . import mspuzzles as PZ

B_W, B_H = PZ.BIG_W, PZ.BIG_H          # the body of the one big puzzle box (single layout)


def bv(x, band):
    """Per-band value: {"prek": 2, "_": 3} -> 2 for PreK, 3 otherwise; plain values pass through."""
    if isinstance(x, dict) and ("_" in x or any(k in x for k in ("prek", "k", "1", "2"))):
        return x.get(band, x.get("_"))
    return x


class Ctx:
    def __init__(self, rng, band, P, theme, activity):
        self.rng, self.band, self.P, self.theme, self.activity = rng, band, P, theme, activity
        self.data: dict = {}            # page-wide shared data (one graph read by several sections)
        self.used: set = set()          # pictures already used as section leads
        self.allow_neutral = False      # set by build_sections when a section cannot be filled from the theme alone

    # -- pictures ----------------------------------------------------------
    def theme_pics(self, where=None) -> list[str]:
        return [p for p in self.P.pool if where is None or where(p)]

    def pics(self, where=None, k=None, neutral_ok=True) -> list[str]:
        """On-theme pictures first; season-neutral ones only when the theme has too few (logged in QA)."""
        own = self.theme_pics(where)
        if not neutral_ok or (not self.allow_neutral and (k is None or len(own) >= k)):
            return own
        extra = [p for p in self.P.neutral if (where is None or where(p)) and p not in own]
        return own + (extra if self.allow_neutral else extra[:k - len(own)])   # what a page draws from here is logged by msplan

    def name(self, p) -> str:
        return TH.NAMES.get(p, "")

    def named(self, kind, cats=None):
        """Predicate: picture whose word has a group under this grouping (and is not ambiguous art)."""
        band_words = set(self.words(kind)) if kind == "rhyme" else None
        def f(p):
            if p in MS.AMBIGUOUS_ART or not self.name(p): return False
            if MS.child_misnamed(p, self.band): return False
            # A rhyme cue picture must be named with a word this grade uses for rhyming. "cupcake" sits in the -ake rhyme
            # set, but it is a two-part word kept out of the PreK/K rhyme lists (RHYME_HARD), so a K child naming the
            # picture "cupcake" is not being asked a K rhyme (100th Day v2 p10: cupcake picture -> "rake").
            if band_words is not None and self.name(p) not in band_words: return False
            return B._g(kind, {"obj": p}, cats) is not None
        return f

    def words(self, kind) -> list[str]:
        t = W.GROUP_WORDS[kind]
        return list(t.get(self.band) or t.get("_") or [])


def _shuffle_off(rng, xs, avoid):
    for _ in range(50):
        rng.shuffle(xs)
        if xs != avoid: return xs
    return xs


def _vary(rng, items, key="choices", ans="answer"):
    for _ in range(30):
        if len(items) < 3 or len({it[key].index(it[ans]) for it in items}) > 1: return
        for it in items: rng.shuffle(it[key])


def _groups(ctx, kind, toks):
    out: dict = {}
    for t in toks:
        g = B._g(kind, t)
        if g is not None: out.setdefault(g, []).append(t)
    return out


def _word_tok(w):
    return w


def _pic_tok(p):
    return {"obj": p}


# ================================================================ generators: grouping blocks (any kind in mswords.GROUPINGS)
def g_pick_word(ctx, kind, title, n=3, mode="same", lead="pic", size=40):
    rng = ctx.rng
    words = ctx.words(kind)
    gw = _groups(ctx, kind, words)
    items = []
    leads = [{"obj": p} for p in ctx.theme_pics(ctx.named(kind)) if p not in ctx.used] if lead == "pic" else []
    rng.shuffle(leads)
    leads += [{"word": w} for w in rng.sample(words, len(words))]
    seen = set()
    for L in leads:
        if len(items) >= bv(n, ctx.band): break
        lw = B._word(L); g = B._g(kind, L)
        if g is None or lw in seen: continue
        if mode == "same":
            mates = [w for w in gw.get(g, []) if w != lw and w not in seen and w not in lw and lw not in w]
            others = [w for w in words if B._g(kind, w) != g and w not in seen]
            if not mates or len(others) < 2: continue
            ans = rng.choice(mates); ch = [ans] + rng.sample(others, 2)
        elif mode == "label":
            labels = sorted({B._g(kind, w) for w in words}, key=str)
            if kind == "syllables": labels = [1, 2, 3]
            if g not in labels: continue
            ans = g; ch = [g] + rng.sample([x for x in labels if x != g], min(2, len(labels) - 1))
        else:   # spell
            if lw not in W.TEAM_WRONG: continue
            ans = lw; ch = [lw, W.TEAM_WRONG[lw]]
        rng.shuffle(ch)
        it = {"choices": ch, "answer": ans}
        if "obj" in L:
            it["obj"] = L["obj"]; ctx.used.add(L["obj"])
        else:
            it["word"] = lw
            if mode != "spell": it["prompt"] = lw
        if mode == "spell" and "obj" not in L: continue      # a spelling item needs a picture to name
        items.append(it); seen.add(lw); seen.update(str(c) for c in ch)
    if len(items) < bv(n, ctx.band): raise ValueError(f"pick_word/{kind}: only {len(items)} items")
    _vary(rng, items)
    return {"type": "pick_word", "kind": kind, "mode": mode, "title": title, "items": items, "size": size}


def g_pick_pic(ctx, kind, title, n=3, group=None, size=34):
    rng = ctx.rng
    items = []
    if kind == "same":
        pool = ctx.pics(k=4)
        for p in rng.sample(pool, len(pool)):
            if len(items) >= bv(n, ctx.band): break
            if p in ctx.used: continue
            others = [q for q in pool if q != p and ctx.name(q) != ctx.name(p)]
            ch = [p] + rng.sample(others, 2); rng.shuffle(ch)
            items.append({"obj": p, "pics": ch, "answer": p}); ctx.used.add(p)
    else:
        cats = None
        pool = ctx.pics(ctx.named(kind, cats) if kind != "category" else (lambda p: any(p in s for s in W.CAT_SETS.values())), k=10)
        for _ in range(60):
            if len(items) >= bv(n, ctx.band): break
            if group is not None or kind == "category":
                g = group if group is not None else rng.choice([c for c in W.CAT_SETS if sum(p in W.CAT_SETS[c] for p in pool) >= 1])
                ins = [p for p in pool if B._in_group(kind, p, g)]
                outs = [p for p in pool if not B._in_group(kind, p, g) and (kind != "category" or True)]
                if not ins or len(outs) < 2: continue
                ans = rng.choice(ins); ch = [ans] + rng.sample(outs, 2)
                it = {"group": g, "prompt": W.head_label(kind, g), "pics": ch, "answer": ans}
            else:
                L = rng.choice(pool)
                mates = [p for p in pool if B._same_group(kind, {"obj": L}, {"obj": p})]
                outs = [p for p in pool if B._g(kind, {"obj": p}) != B._g(kind, {"obj": L})]
                if not mates or len(outs) < 2 or L in ctx.used: continue
                ans = rng.choice(mates); ch = [ans] + rng.sample(outs, 2)
                it = {"obj": L, "pics": ch, "answer": ans, "label": ctx.name(L)}; ctx.used.add(L)
            if len({ctx.name(p) for p in ch}) < 3: continue
            if any(it.get("obj") == x.get("obj") and it.get("group") == x.get("group") and it["answer"] == x["answer"] for x in items): continue
            rng.shuffle(ch); items.append(it)
    if len(items) < bv(n, ctx.band): raise ValueError(f"pick_pic/{kind}: only {len(items)} items")
    _vary(rng, items, "pics")
    return {"type": "pick_pic", "kind": kind, "title": title, "items": items, "size": size}


CAT_Q = {"food": "Is it food?", "animal": "Is it an animal?", "clothes": "Do you wear it?", "school": "Is it for school?",
         "party": "Is it for a party?", "plant": "Is it a plant?", "toy": "Is it a toy?"}


def g_yes_no2(ctx, kind, title, n=4, use="words", size=34):
    rng = ctx.rng
    items = []
    k = bv(n, ctx.band)
    answers = [True, False] * k; answers = answers[:k]; rng.shuffle(answers)
    if kind == "category":
        pool = ctx.pics(lambda p: any(p in s for s in W.CAT_SETS.values()), k=6)
        cat = rng.choice([c for c in W.CAT_SETS if 1 <= sum(p in W.CAT_SETS[c] for p in pool) < len(pool)])
        ins = [p for p in pool if p in W.CAT_SETS[cat]]; outs = [p for p in pool if p not in W.CAT_SETS[cat]]
        for a in answers:
            src = [p for p in (ins if a else outs) if ctx.name(p) not in [ctx.name(i["obj"]) for i in items]]
            if not src: raise ValueError("yes_no2/category: too few pictures")
            items.append({"obj": rng.choice(src), "group": cat, "text": CAT_Q[cat], "answer": a})
        return {"type": "yes_no2", "kind": kind, "title": title, "items": items, "size": size}
    toks = [_pic_tok(p) for p in ctx.pics(ctx.named(kind), k=8)] if use == "pics" else ctx.words(kind)
    gw = _groups(ctx, kind, toks)
    used = set()
    for a in answers:
        for _ in range(80):
            x, y = rng.sample(toks, 2)
            if B._word(x) in used or B._word(y) in used: continue
            if B._same_group(kind, x, y) != a:
                if a:
                    mates = [t for t in gw.get(B._g(kind, x), []) if B._word(t) != B._word(x) and B._word(t) not in used]
                    if not mates: continue
                    y = rng.choice(mates)
                else:
                    continue
            if B._word(x) == B._word(y): continue
            items.append({"pics": [x["obj"], y["obj"]]} if use == "pics" else {"words": [x, y], "text": f"{x}  -  {y}"})
            items[-1]["answer"] = a; used |= {B._word(x), B._word(y)}; break
    if len(items) < k: raise ValueError(f"yes_no2/{kind}: only {len(items)} pairs")
    return {"type": "yes_no2", "kind": kind, "title": title, "items": items, "size": size}


def g_match_pairs(ctx, kind, title, n=3, use="words", size=34, row_h=None):
    rng = ctx.rng
    k = bv(n, ctx.band)
    L, R = [], []
    if kind in ("same", "name"):
        pics = rng.sample([p for p in ctx.pics(lambda p: bool(ctx.name(p)) and " " not in ctx.name(p), k=k)], k)
        if len({ctx.name(p) for p in pics}) < k: raise ValueError("match: repeated names")
        L = [{"obj": p} for p in pics] if kind == "same" else [ctx.name(p) for p in pics]
        R = [{"obj": p} for p in pics]
    elif kind == "same_word":
        ws = rng.sample([ctx.name(p) for p in ctx.theme_pics(lambda p: bool(ctx.name(p)) and " " not in ctx.name(p))], k)
        L, R, kind = list(ws), list(ws), "same"
    elif kind == "compound":
        cs = rng.sample(sorted(W.COMPOUNDS), k); L = [W.COMPOUNDS[c][0] for c in cs]; R = [W.COMPOUNDS[c][1] for c in cs]
        if len(set(L)) < k or len(set(R)) < k: raise ValueError("compound parts repeat")
    elif kind == "cvce_pair":
        cs = rng.sample(sorted(W.CVCE_PAIRS), k); L = cs; R = [W.CVCE_PAIRS[c] for c in cs]
    else:
        toks = [_pic_tok(p) for p in ctx.pics(ctx.named(kind), k=2 * k)] if use == "pics" else ctx.words(kind)
        gw = {g: v for g, v in _groups(ctx, kind, toks).items() if len({B._word(t) for t in v}) >= 2}
        if len(gw) < k: raise ValueError(f"match/{kind}: {len(gw)} groups")
        for g in rng.sample(sorted(gw, key=str), k):
            a, b = rng.sample(gw[g], 2)
            while B._word(a) == B._word(b): a, b = rng.sample(gw[g], 2)
            L.append(a); R.append(b)
    order = _shuffle_off(rng, list(range(k)), list(range(k)))
    R2 = [None] * k
    for i, j in enumerate(order): R2[j] = R[i]
    sec = {"type": "match_pairs", "kind": kind, "title": title, "left": L, "right": R2, "pairs": order, "size": size}
    for side, toks in (("left_w", L), ("right_w", R2)):
        longest = max((len(str(t)) for t in toks if not isinstance(t, dict)), default=0)
        sec[side] = max(64, min(150, 13 * longest + 24))
    if row_h: sec["row_h"] = bv(row_h, ctx.band)
    return sec


def g_sort_cols(ctx, kind, title, mode="write", groups=2, per=2, size=28, use="words"):
    rng = ctx.rng
    ng, per = bv(groups, ctx.band), bv(per, ctx.band)
    if kind == "category":
        pool = ctx.pics(lambda p: any(p in s for s in W.CAT_SETS.values()), k=6)
        pairs = [pr for pr in W.CAT_PAIRS if all(sum(W.cat_of(p, pr) == c for p in pool) >= per for c in pr)]
        if not pairs: raise ValueError("sort/category: no pair of groups fits this theme")
        pr = rng.choice(pairs)
        bank = []
        for c in pr: bank += rng.sample([p for p in pool if W.cat_of(p, pr) == c], per)
        gkeys, heads = list(pr), [W.CAT_LABEL[c] for c in pr]
        toks = [{"obj": p} for p in bank]
    else:
        src = [_pic_tok(p) for p in ctx.pics(ctx.named(kind), k=ng * per)] if use == "pics" else ctx.words(kind)
        gw = {g: v for g, v in _groups(ctx, kind, src).items() if len({B._word(t) for t in v}) >= per + (1 if kind == "rhyme" else 0)}
        if kind == "syllables": gw = {g: v for g, v in gw.items() if g <= (2 if ctx.band in ("prek", "k") else 3)}
        if len(gw) < ng: raise ValueError(f"sort/{kind}: {len(gw)} groups")
        gkeys = rng.sample(sorted(gw, key=str), ng)
        if kind == "syllables": gkeys.sort()
        toks, heads = [], []
        for g in gkeys:
            mem = list({B._word(t): t for t in gw[g]}.values()); rng.shuffle(mem)
            toks += mem[:per]
            heads.append(W.head_label(kind, g, B._word(mem[per]) if kind == "rhyme" else ""))
    members = [next(j for j, g in enumerate(gkeys) if B._in_group(kind, t, g)) for t in toks]
    idx = list(range(len(toks)))
    for _ in range(50):
        rng.shuffle(idx)
        if any(members[idx[i]] > members[idx[i + 1]] for i in range(len(idx) - 1)): break
    toks = [toks[i] for i in idx]; members = [members[i] for i in idx]
    sec = {"type": "sort_cols", "kind": kind, "mode": mode, "title": title, "heads": heads, "groups": gkeys, "bank": toks,
           "members": members, "size": size}
    if mode == "write": sec["lines"] = per
    else: sec["h"] = 112
    return sec


def g_pic_find(ctx, kind, title, n=8, targets=3, cols=4, size=38):
    rng = ctx.rng
    n, t = bv(n, ctx.band), bv(targets, ctx.band)
    if kind == "same":
        pool = ctx.pics(k=4)
        obj = rng.choice([p for p in pool if p not in ctx.used] or pool); ctx.used.add(obj)
        others = [p for p in pool if p != obj and ctx.name(p) != ctx.name(obj)]
        if len(others) < 2: raise ValueError("pic_find: too few pictures")
        pics = [obj] * t + [rng.choice(others) for _ in range(n - t)]
        rng.shuffle(pics)
        return {"type": "pic_find", "kind": "same", "title": title, "obj": obj, "label": "", "pics": pics,
                "targets": [i for i, p in enumerate(pics) if p == obj], "cols": cols, "size": size}
    if kind == "category":
        pool = ctx.pics(lambda p: any(p in s for s in W.CAT_SETS.values()), k=6)
        cands = [c for c in W.CAT_SETS if 2 <= sum(p in W.CAT_SETS[c] for p in pool) and sum(p not in W.CAT_SETS[c] for p in pool) >= 2]
        if not cands: raise ValueError("pic_find/category: no group fits")
        g = rng.choice(cands)
    else:
        pool = ctx.pics(ctx.named(kind), k=8)
        gs = [x for x in {B._g(kind, {"obj": p}) for p in pool}
              if sum(B._g(kind, {"obj": p}) == x for p in pool) >= 2 and sum(B._g(kind, {"obj": p}) != x for p in pool) >= 2]
        if not gs: raise ValueError(f"pic_find/{kind}: no group fits")
        g = rng.choice(sorted(gs, key=str))
    ins = [p for p in pool if B._in_group(kind, p, g)]; outs = [p for p in pool if not B._in_group(kind, p, g)]
    t = min(t, len(ins) * 2)
    pics = [rng.choice(ins) for _ in range(t)] + [rng.choice(outs) for _ in range(n - t)]
    rng.shuffle(pics)
    label = W.head_label(kind, g, "") if kind != "rhyme" else ""
    sec = {"type": "pic_find", "kind": kind, "group": g, "title": title.replace("{G}", str(label).lower()), "label": label, "pics": pics,
           "targets": [i for i, p in enumerate(pics) if B._in_group(kind, p, g)], "cols": cols, "size": size}
    return sec


def g_odd_one(ctx, kind, title, n=3, size=42):
    rng = ctx.rng
    items = []
    k = bv(n, ctx.band)
    places = _shuffle_off(rng, [i % 4 for i in range(k)], [0] * k)
    for a in places:
        if kind == "flip":
            p = rng.choice([q for q in ctx.pics(k=4) if q not in [i["pics"][0] for i in items]])
            items.append({"pics": [p] * 4, "flip": [a], "answer": a})
        elif kind == "same":
            pool = ctx.pics(k=4)
            p = rng.choice(pool); q = rng.choice([x for x in pool if x != p and ctx.name(x) != ctx.name(p)])
            pics = [p] * 4; pics[a] = q
            items.append({"pics": pics, "answer": a})
        else:
            cats = None
            if kind == "category":
                pool = ctx.pics(lambda p: any(p in s for s in W.CAT_SETS.values()), k=6)
                prs = [pr for pr in W.CAT_PAIRS if sum(W.cat_of(p, pr) == pr[0] for p in pool) >= 3 and sum(W.cat_of(p, pr) == pr[1] for p in pool) >= 1]
                if not prs: raise ValueError("odd_one/category: no pair fits")
                cats = list(rng.choice(prs))
            else:
                pool = ctx.pics(ctx.named(kind), k=8)
            gw = {}
            for p in pool:
                g = B._g(kind, {"obj": p}, cats)
                if g is not None: gw.setdefault(g, []).append(p)
            big = [g for g, v in gw.items() if len({ctx.name(x) for x in v}) >= 3 and (cats is None or g == cats[0])]
            if not big or len(gw) < 2: raise ValueError(f"odd_one/{kind}: groups too small")
            g = rng.choice(sorted(big, key=str))
            same = rng.sample(list({ctx.name(x): x for x in gw[g]}.values()), 3)
            odd = rng.choice([x for h, v in gw.items() if h != g for x in v])
            pics = same[:a] + [odd] + same[a:]
            it = {"pics": pics, "answer": a}
            if cats: it["cats"] = cats
            items.append(it)
    return {"type": "odd_one", "kind": kind, "title": title, "items": items, "size": size}


# ================================================================ generators: words, writing, tracing
def _short_names(ctx, maxlen=7, k=None):
    return [p for p in ctx.pics(lambda p: ctx.name(p).isalpha() and ctx.name(p).islower() and 3 <= len(ctx.name(p)) <= maxlen
                                and not MS.child_misnamed(p, ctx.band), k=k)]


def g_clap(ctx, title, mode="dots", n=4, size=40):
    pool = ctx.pics(lambda p: W.SYL.get(ctx.name(p).lower(), 9) <= 3, k=n)
    for _ in range(40):
        pics = ctx.rng.sample(pool, bv(n, ctx.band))
        if len({W.SYL[ctx.name(p).lower()] for p in pics}) >= 2 and len({ctx.name(p) for p in pics}) == len(pics): break
    else:
        raise ValueError("clap: no mix of claps")
    return {"type": "clap", "title": title, "mode": bv(mode, ctx.band), "items": [{"obj": p} for p in pics], "size": size, "max": 3}


def g_word_add(ctx, kind, title, n=3):
    rng = ctx.rng
    k = bv(n, ctx.band)
    if kind == "compound":
        own = [ctx.name(p) for p in ctx.theme_pics() if ctx.name(p) in W.COMPOUNDS]
        ws = list(dict.fromkeys(own))[:2]; ws += rng.sample([w for w in W.COMPOUNDS if w not in ws], k - len(ws))
        items = [{"parts": list(W.COMPOUNDS[w]), "word": w} for w in ws]
    else:
        ws = rng.sample(sorted(W.BLEND_OF), k)
        items = [{"parts": [W.BLEND_OF[w], w[len(W.BLEND_OF[w]):]], "word": w} for w in ws]
    return {"type": "word_add", "kind": kind, "title": title, "items": items}


def _blank_of(kind, w):
    if kind == "blend": return 0, len(W.BLEND_OF[w])
    if kind == "team": i = w.index(W.TEAM_OF[w]); return i, i + len(W.TEAM_OF[w])
    if kind == "digraph": i = w.rindex(W.DIGRAPH_OF[w]); return i, i + 2
    if kind == "cvce": i = len(w) - 3; return i, i + 1
    raise ValueError(kind)


def g_word_blank(ctx, kind, title, n=4, bank=True, size=34):
    rng = ctx.rng
    tab = {"blend": W.BLEND_OF, "team": W.TEAM_OF, "digraph": W.DIGRAPH_OF}.get(kind)
    words = [w for w in (sorted(tab) if tab else W.CVCE) if " " not in w]
    pics = {ctx.name(p): p for p in ctx.theme_pics(lambda p: ctx.name(p) in words)}
    for _ in range(60):
        k = bv(n, ctx.band)
        chosen = list(pics)[:2] if pics else []
        chosen += rng.sample([w for w in words if w not in chosen], k - len(chosen))
        items = []
        for w in chosen:
            a, b = _blank_of(kind, w)
            it = {"word": w, "blank": [a, b]}
            if w in pics: it["obj"] = pics[w]
            items.append(it)
        bk = sorted({w[i["blank"][0]:i["blank"][1]] for w, i in zip(chosen, items)}) if bank and kind != "cvce" else None
        sec = {"type": "word_blank", "kind": kind, "title": title, "items": items, "size": size}
        if bk: sec["bank"] = bk
        bad = []; B.v_word_blank(sec, "", bad)
        if not bad and (not bk or len(bk) >= 2): return sec
    raise ValueError("word_blank: no unambiguous set")


def g_label_pics(ctx, title, n=4, size=42, cols=2):
    pics = ctx.rng.sample(_short_names(ctx, 8, k=bv(n, ctx.band)), bv(n, ctx.band))
    if len({ctx.name(p) for p in pics}) < len(pics): raise ValueError("label: repeated names")
    return {"type": "label_pics", "title": title, "pics": pics, "size": size, "cols": cols}


def g_letter_strip(ctx, title, n=3, length=9, pics=True):
    rng = ctx.rng
    cands = _short_names(ctx, 6, k=bv(n, ctx.band))
    items = []
    for p in rng.sample(cands, len(cands)):
        if len(items) >= bv(n, ctx.band): break
        w = ctx.name(p)
        for _ in range(30):
            L = bv(length, ctx.band); pos = rng.randint(0, L - len(w))
            s = "".join(rng.choice("bcdfghjklmnprstvwz") for _ in range(pos)) + w + "".join(rng.choice("bcdfghjklmnprstvwz") for _ in range(L - pos - len(w)))
            if s.count(w) == 1: break
        it = {"letters": s, "word": w}
        if pics: it["obj"] = p
        items.append(it)
    if len(items) < bv(n, ctx.band): raise ValueError("letter_strip: too few words")
    return {"type": "letter_strip", "title": title, "items": items}


def g_word_grid(ctx, title, size=None, n=None, cell=None, dirs="across_down", big=False):
    rng = ctx.rng
    S = bv(size or {"k": 6, "1": 7, "2": 8, "_": 6}, ctx.band); k = bv(n or {"k": 4, "1": 5, "2": 6, "_": 4}, ctx.band)
    W_MAX = MS.word_letter_cap(ctx.band, S)          # the grid may be 8x8 at K, but K words stay at 6 letters or fewer
    names = list(dict.fromkeys(ctx.name(p) for p in _short_names(ctx, W_MAX)))
    pics = {ctx.name(p): p for p in _short_names(ctx, W_MAX)}
    from . import msthemetext as TT
    tw = [w for w in TT.words(ctx.theme, ctx.band, W_MAX) if len(w) >= 3]
    if tw:                                   # themed packet: the theme's own words come first (dream, peace, brave ...)
        rng.shuffle(tw)
        names = tw + [x for x in names if x not in tw]
    elif len(names) < k: names += [w for w in W.RHYME_K if 3 <= len(w) <= W_MAX and w not in names][:k - len(names)]
    for _ in range(80):
        words = rng.sample(names[:max(k + 2, len(tw) if tw else 0)], k) if tw else rng.sample(names, k)
        if tw and len(names[:max(k + 2, len(tw))]) < k: words = rng.sample(names, k)
        g = [[None] * S for _ in range(S)]
        ok = True
        for w in sorted(words, key=len, reverse=True):
            for _ in range(60):
                d = rng.choice([(0, 1), (1, 0)] if bv(dirs, ctx.band) == "across_down" else [(0, 1), (1, 0), (1, 1), (0, 1), (1, 0)])
                r = rng.randint(0, S - 1 - d[0] * (len(w) - 1)); c = rng.randint(0, S - 1 - d[1] * (len(w) - 1))
                cells = [(r + d[0] * i, c + d[1] * i) for i in range(len(w))]
                if all(g[a][b] in (None, w[i]) for i, (a, b) in enumerate(cells)):
                    for i, (a, b) in enumerate(cells): g[a][b] = w[i]
                    break
            else:
                ok = False; break
        if not ok: continue
        grid = ["".join(ch or rng.choice("bcdfghjklmnpqrstvwxyz") for ch in row) for row in g]
        sec = {"type": "word_grid", "title": title, "grid": grid, "words": words, "pics": [pics.get(w) for w in words],
               "dirs": bv(dirs, ctx.band), "cell": bv(cell or {"k": 28, "1": 26, "2": 24, "_": 28}, ctx.band), "wide": True}
        if big: sec["cell"] = min(B_W // S, (B_H - 58 - 38 * -(-k // 4)) // S); sec["big"] = True
        bad = []; B.v_word_grid(sec, "", bad)
        if not bad: return sec
    raise ValueError("word_grid: could not place the words")


def _fill(ctx, text):
    """{N} -> a theme noun (one picture's name), {T} -> the theme label."""
    nouns = [ctx.name(p) for p in _short_names(ctx, 10)] or ["friend"]
    howto = W.HOWTO.get(ctx.theme) or W.HOWTO["everyday"]
    return (text.replace("{N}", ctx.rng.choice(nouns)).replace("{H}", ctx.rng.choice(howto))
            .replace("{T}", TH.LABEL.get(ctx.theme, "") or "fun"))


def g_write_lines(ctx, title, lines=2, prompt=None, starters=None, samples=None, numbered=False, pic=False, size=48):
    from . import msthemetext as TT
    tp = getattr(ctx, "theme_prompt", None)          # set by build_sections for the lead writing section of a themed packet
    if tp:
        ctx.theme_prompt = None                      # only the first writing box takes the theme prompt
        title = tp[0]
        starters = list(tp[1]) if tp[1] else None
        if not tp[1]:
            numbered = True
    sec = {"type": "write_lines", "title": _fill(ctx, title), "lines": bv(lines, ctx.band), "numbered": numbered}
    if prompt: sec["prompt"] = _fill(ctx, prompt)
    if starters: sec["starters"] = [_fill(ctx, s) for s in bv(starters, ctx.band)]
    names = [ctx.name(p) for p in _short_names(ctx, 10)]
    tl = TT.lists(ctx.theme)
    if samples == "names" and tl:
        sec["samples"] = ctx.rng.sample(tl, min(len(tl), sec["lines"]))
    elif samples == "names":
        sec["samples"] = ctx.rng.sample(names, min(len(names), sec["lines"]))
    elif samples:
        sec["samples"] = [_fill(ctx, s) for s in bv(samples, ctx.band)]
    if pic:
        p = ctx.rng.choice([q for q in _short_names(ctx, 10) if q not in ctx.used] or _short_names(ctx, 10)); ctx.used.add(p)
        sec["obj"] = p; sec["size"] = size
    return sec


def g_draw_write(ctx, title, line=True, label="Write:", sample=None):
    t = _fill(ctx, title)
    sec = {"type": "draw_write", "title": t, "line": bool(bv(line, ctx.band)), "label": label}
    if sample: sec["sample"] = _fill(ctx, sample)
    return sec


def g_trace_big(ctx, title, what="numbers", n=4, write=False, fs=40, cols=None, count=False):
    rng = ctx.rng
    k = bv(n, ctx.band)
    if what == "numbers":
        hi = bv({"prek": 10, "k": 20, "_": 20}, ctx.band)
        nums = sorted(rng.sample(range(1, (8 if count else hi) + 1), k))
        if count:
            objs = ctx.P.compact(k)
            items = [{"text": str(v), "obj": o, "n": v} for v, o in zip(nums, objs)]
        else:
            items = [{"text": str(v)} for v in nums]
    elif what == "number_words":
        ws = "zero one two three four five six seven eight nine ten".split()
        items = [{"text": w} for w in rng.sample(ws[1:], k)]
    elif what == "letters":
        items = [{"text": c + c.lower()} for c in rng.sample(string.ascii_uppercase, k)]
    else:     # words / first letters of theme words
        items = [{"text": ctx.name(p)} for p in rng.sample(_short_names(ctx, 6, k=k), k)]
    sec = {"type": "trace_big", "title": title, "items": items, "write": bool(bv(write, ctx.band)), "fs": bv(fs, ctx.band), "cols": cols or k}
    if count: sec["osize"] = 28
    return sec


def g_trace_pics(ctx, title, n=3):
    """Trace the word under each picture (PreK labels)."""
    pics = ctx.rng.sample(_short_names(ctx, 6, k=n), bv(n, ctx.band))
    return {"type": "label_pics", "title": title, "pics": pics, "size": 44, "cols": 1, "trace": True}


# ================================================================ generators: visual / logic
def g_maze(ctx, title, cols=None, rows=None, cell=None, size=36, wide=False):
    rng = ctx.rng
    c = bv(cols or {"prek": 5, "k": 6, "1": 8, "2": 9}, ctx.band); r = bv(rows or {"prek": 4, "k": 5, "1": 5, "2": 6}, ctx.band)
    if wide: c += 4
    pool = ctx.pics(k=2)
    start, goal = rng.sample(pool, 2)
    for _ in range(40):
        sec = {"type": "maze", "title": _fill(ctx, title), "cols": c, "rows": r, "seed": rng.randint(1, 10 ** 6), "start": start, "goal": goal,
               "cell": bv(cell or {"prek": 26, "k": 23, "1": 20, "2": 18}, ctx.band), "size": size}
        if wide: sec["wide"] = True
        bad = []; B.v_maze(sec, "", bad)
        if not bad: return sec
    raise ValueError("maze: no good seed")


def g_trace_path(ctx, title, n=3):
    rng = ctx.rng
    pool = ctx.pics(k=4)
    paths = rng.sample(["zigzag", "wave", "loop", "steps", "line"], bv(n, ctx.band))
    return {"type": "trace_path", "title": title, "items": [dict(zip(("start", "goal"), rng.sample(pool, 2)), path=p) for p in paths]}


UNITS = {"AB": [0, 1], "AAB": [0, 0, 1], "ABB": [0, 1, 1], "ABC": [0, 1, 2], "AABB": [0, 0, 1, 1]}


def g_pattern(ctx, title, units=("AB",), n=2, tokens="pics", size=28):
    rng = ctx.rng
    items = []
    for u in rng.sample(list(bv(units, ctx.band)), min(bv(n, ctx.band), len(bv(units, ctx.band)))):
        shape = UNITS[u]
        if tokens == "pics":
            pool = ctx.pics(lambda p: 0.6 <= MS.icon(p)[1] <= 1.6, k=4)
            vals = [{"obj": p} for p in rng.sample(pool, max(shape) + 1)]
        elif tokens == "numbers":
            vals = [str(v) for v in rng.sample(range(1, 10), max(shape) + 1)]
        else:
            vals = rng.sample(list("ABCDEFGHKMPRST"), max(shape) + 1)
        unit = [vals[i] for i in shape]
        reps = 2 if len(unit) >= 3 else 3
        seq = (unit * 4)[:len(unit) * reps - (1 if len(unit) > 2 else 0)]
        nxt = unit[len(seq) % len(unit)]
        others = [v for v in vals if v != nxt]
        ch = [nxt, others[0]] + ([others[1]] if len(others) > 1 and tokens != "pics" else [])
        rng.shuffle(ch)
        items.append({"unit": unit, "seq": seq, "answer": nxt, "choices": ch})
    if len(items) < 2 and bv(n, ctx.band) >= 2:       # one unit twice with other pictures
        items.append(g_pattern(ctx, title, units, 1, tokens, size)["items"][0])
    return {"type": "pattern", "title": title, "items": items, "size": size}


def g_order_steps(ctx, title, use="pics", size=48):
    rng = ctx.rng
    if use == "pics":
        sets = [k for k, v in W.SEQUENCES.items() if len(v[0]) == 3 and ctx.theme in v[1] and all(B._exists(f) for f in v[0])
                and k not in ctx.data.get("seq_used", [])]
        if not sets and W.STEPS.get(ctx.theme):
            use = "text"          # a themed packet with no picture sequence of its own: its theme step stories, not cup washing
        elif not sets:
            sets = [k for k, v in W.SEQUENCES.items() if len(v[0]) == 3 and not v[1] and all(B._exists(f) for f in v[0])
                    and k not in ctx.data.get("seq_used", [])]
            if not sets: raise ValueError("order_steps: no picture sequence")
            key = rng.choice(sets); ctx.P.used_neutral += W.SEQUENCES[key][0]      # season-neutral frames: logged in QA
        else:
            key = rng.choice(sets)
        if use == "pics":
            ctx.data.setdefault("seq_used", []).append(key)
            frames = W.SEQUENCES[key][0]
            items = [{"obj": f, "order": i + 1} for i, f in enumerate(frames)]
    if use != "pics":
        own = W.STEPS.get(ctx.theme, [])
        stories = [st for st in (own or W.STEPS["_"]) if st not in ctx.data.get("steps_used", [])]
        if not stories and own:                  # only two theme stories: a page may repeat one rather than use a generic story
            stories = list(own)
        st = rng.choice(stories); ctx.data.setdefault("steps_used", []).append(st)
        items = [{"text": t, "order": i + 1} for i, t in enumerate(st)]
    idx = _shuffle_off(rng, list(range(len(items))), list(range(len(items))))
    sec = {"type": "order_steps", "title": title, "items": [items[i] for i in idx], "size": size}
    if use != "pics" and "pictures" in title:
        sec["title"] = title.replace("pictures", "steps")
    return sec


def g_position(ctx, title, n=3):
    rng = ctx.rng
    k = bv(n, ctx.band)
    pos = rng.sample(list(B.POS_WORDS), k)
    pics = ctx.P.compact(k)
    items = []
    for p, o in zip(pos, pics):
        ch = [p] + rng.sample([x for x in B.POS_WORDS if x != p], 1)
        rng.shuffle(ch); items.append({"obj": o, "pos": p, "choices": ch})
    return {"type": "position", "title": title, "items": items}


def g_position_yes_no(ctx, title, n=2):
    rng = ctx.rng
    items = []
    answers = _shuffle_off(rng, [True, False, True, False][:bv(n, ctx.band)], [True] * 4)
    for a, o in zip(answers, ctx.P.compact(bv(n, ctx.band))):
        pos = rng.choice(B.POS_WORDS)
        said = pos if a else rng.choice([x for x in B.POS_WORDS if x != pos])
        items.append({"obj": o, "pos": pos, "text": f"It is {said} the table.", "answer": a})
    return {"type": "yes_no2", "kind": "position", "title": title, "items": items, "size": 30}


THEME_MOSAIC = {"valentines": "heart", "christmas": "tree", "winter": "house", "hundredth_day": "crown", "mlk": "heart", "fall": "flower",
                "thanksgiving": "house", "everyday": "star", "black_history": "heart", "presidents": "star", "groundhog": "flower",
                "lunar_new_year": "flower"}


def g_color_code(ctx, title, mosaic=None, cell=None, ops=None, scale=None, big=False):
    """A mosaic coloured by number. big=True: the picture is scaled (scale = 1 or 2 cells per mosaic cell) and the cell size
    fitted to the one big box; ops "+" / "-" turn every number into a sum or difference that equals it (the code is solved)."""
    rng = ctx.rng
    m = mosaic or THEME_MOSAIC.get(ctx.theme, "star")
    if m in ctx.data.get("mosaics", []): m = rng.choice([x for x in B.MOSAICS if x not in ctx.data["mosaics"]])
    ctx.data.setdefault("mosaics", []).append(m)
    rows = B.MOSAICS[m]
    codes = sorted({c for r in rows for c in r})
    digits = {c: str(i + 1) for i, c in enumerate(codes)}
    palette = {"heart": ["blue", "red"], "tree": ["blue", "green", "brown"], "crown": ["blue", "yellow", "red"],
               "house": ["blue", "red", "yellow", "brown"], "star": ["blue", "yellow"], "flower": ["blue", "pink", "yellow", "green"]}[m]
    grid = ["".join(digits[c] for c in r) for r in rows]
    legend = {digits[c]: palette[i] for i, c in enumerate(codes)}
    sc = bv(scale or 1, ctx.band); op = bv(ops, ctx.band)
    if sc > 1:
        grid = ["".join(ch * sc for ch in r) for r in grid for _ in range(sc)]
    if op in ("+", "-"):
        def expr(ch):
            v = int(ch)
            if op == "+": a_ = rng.randint(0, v); return f"{a_}+{v - a_}"
            b_ = rng.randint(0, 9 - v); return f"{v + b_}-{b_}"
        grid = [[expr(ch) for ch in r] for r in grid]
    sec = {"type": "color_code", "title": title, "grid": grid, "legend": legend, "cell": bv(cell or {"_": 22}, ctx.band)}
    if big:
        sec["cell"] = min(B_W // len(grid[0]), (B_H - 56) // len(grid)); sec["legend_row"] = True
    return sec


def g_code_pics(ctx, title, n=6, op=None, cols=3, size=27):
    rng = ctx.rng
    op = bv(op or {"prek": "num", "k": "num", "1": "+", "2": "-"}, ctx.band)
    vals = rng.sample(range(1, 5), 3)
    legend = {str(v): c for v, c in zip(vals, rng.sample(["red", "blue", "green", "yellow", "orange", "purple"], 3))}
    items = []
    pics = ctx.P.compact(bv(n, ctx.band))
    for i, p in enumerate(pics):
        v = vals[i % 3]
        if op == "num": code = str(v)
        elif op == "+": a = rng.randint(0, v); code = f"{a}+{v - a}"
        else: a = rng.randint(v, v + 8); code = f"{a}-{a - v}"
        items.append({"obj": p, "code": code})
    rng.shuffle(items)
    return {"type": "code_pics", "title": title, "legend": legend, "items": items, "cols": cols, "size": size}


def g_dot_path(ctx, title, n=2, dots=None, big=False):
    """big=True: ONE shape drawn large; dots = how many dots the band connects (extra dots are spread along the edges)."""
    rng = ctx.rng
    pool = [s for s in B.DOT_SHAPES if s not in ctx.data.get("dots", []) and (not big or len(B.DOT_SHAPES[s]) >= 5)]   # a big page needs a shape worth connecting
    shapes = rng.sample(pool, bv(n, ctx.band))
    ctx.data.setdefault("dots", []).extend(shapes)
    step = bv({"prek": 1, "k": 1, "1": 2, "2": 5}, ctx.band)
    items = []
    for s in shapes:
        it = {"shape": s}
        if big:
            asp = B.DOT_ASPECT.get(s, 1.0); h = B_H - 10; w = min(B_W, int(h * asp)); h = int(min(h, w / asp))
            it.update(dots=bv(dots or {"prek": 12, "k": 20, "1": 30, "2": 36}, ctx.band), big=True, w=w, h=h)
        cnt = len(B.dot_points(s, it.get("dots", 0)))
        it["labels"] = [step + step * i for i in range(cnt)] if step > 1 else [1 + i for i in range(cnt)]
        items.append(it)
    return {"type": "dot_path", "title": title, "items": items}


def g_shape_find(ctx, title, n=10, cols=5):
    rng = ctx.rng
    names = bv({"prek": ["circle", "square", "triangle", "star", "heart"], "k": ["circle", "square", "triangle", "rectangle", "star", "heart", "oval"],
                "_": ["circle", "square", "triangle", "rectangle", "hexagon", "oval", "diamond", "pentagon"]}, ctx.band)
    tgt = rng.choice([x for x in names if x not in ctx.data.get("shape_targets", [])]); ctx.data.setdefault("shape_targets", []).append(tgt)
    k = rng.randint(3, 4)
    shapes = [tgt] * k + [rng.choice([x for x in names if x != tgt]) for _ in range(bv(n, ctx.band) - k)]
    rng.shuffle(shapes)
    return {"type": "shape_find", "title": title.replace("{S}", tgt), "target": tgt, "shapes": shapes, "cols": cols, "size": 30}


def g_shape_trace(ctx, title, n=4):
    names = bv({"prek": ["circle", "square", "triangle", "heart", "star"], "k": ["circle", "square", "triangle", "rectangle", "oval"],
                "_": ["hexagon", "pentagon", "diamond", "rectangle", "triangle", "oval"]}, ctx.band)
    return {"type": "shape_trace", "title": title, "shapes": ctx.rng.sample(names, bv(n, ctx.band)), "size": 50}


def g_shape_sides(ctx, title, n=3):
    names = ["triangle", "square", "rectangle", "pentagon", "hexagon", "diamond"]
    return {"type": "shape_sides", "title": title, "shapes": ctx.rng.sample(names, bv(n, ctx.band))}


def g_size_order(ctx, title, ask="order", n=None):
    rng = ctx.rng
    items = []
    n = n or (1 if ask == "order" else 2)
    for o in ctx.P.compact(bv(n, ctx.band)):
        sizes = [28, 44, 62] if ask == "order" else [24, 36, 50]
        for _ in range(20):
            rng.shuffle(sizes)
            if ask != "order" or sizes != sorted(sizes): break
        it = {"obj": o, "sizes": list(sizes)}
        if ask != "order": it["ask"] = rng.choice(["biggest", "smallest"]) if ask == "either" else ask
        items.append(it)
    return {"type": "size_order", "title": title, "items": items}


# ================================================================ generators: maths
WP_TPL = {
    "+": ["{who} has {a} {N}. {who2} gives {him} {b} more. How many {N} does {who} have now?",
          "There are {a} {N} on the table. {who} puts {b} more there. How many {N} are on the table?",
          "{who} sees {a} {N}. Then {pr} sees {b} more. How many {N} does {who} see in all?"],
    "-": ["{who} has {a} {N}. {pr_cap} gives {b} away. How many {N} are left?",
          "There are {a} {N}. {b} {N} roll away. How many {N} are left?",
          "{who} makes {a} {N}. {pr_cap} uses {b} of them. How many {N} are left?"],
    "missing_add": ["{who} has {a} {N}. {pr_cap} wants {b} in all. How many more {N} does {who} need?"],
    "x": ["There are {a} bags. Each bag has {b} {N}. How many {N} are there in all?"],
}
KIDS = [("Mia", "her", "she"), ("Sam", "him", "he"), ("Ava", "her", "she"), ("Leo", "him", "he"), ("Zoe", "her", "she"), ("Ben", "him", "he")]


def _wp_numbers(rng, op, band):
    hi = {"prek": 5, "k": 10, "1": 20, "2": 100}[band]
    if op == "x": return rng.randint(2, 5), rng.randint(2, 5)
    for _ in range(100):
        a, b = rng.randint(1, hi), rng.randint(1, hi)
        if band == "2" and (a < 11 or b < 10): continue
        if op == "+" and a + b <= hi: return a, b
        if op == "-" and a > b: return a, b
        if op == "missing_add" and a < b <= hi: return a, b
    raise ValueError("no numbers")


def g_story_problem(ctx, title, n=1, ops=None, work=True):
    rng = ctx.rng
    ops = bv(ops or {"prek": ["+"], "k": ["+", "-"], "1": ["+", "-", "missing_add"], "2": ["+", "-", "missing_add"]}, ctx.band)
    items = []
    nouns = [p for p in _short_names(ctx, 10) if W.SYL.get(ctx.name(p), 0) <= 2]
    for _ in range(bv(n, ctx.band)):
        op = ops[(len(ctx.data.setdefault("wp_ops", [])) + rng.randint(0, 9)) % len(ops)]
        if ctx.data["wp_ops"] and op == ctx.data["wp_ops"][-1] and len(ops) > 1:
            op = rng.choice([o for o in ops if o != op])
        ctx.data["wp_ops"].append(op)
        a, b = _wp_numbers(rng, op, ctx.band)
        who, him, pr = rng.choice(KIDS); who2 = rng.choice([k[0] for k in KIDS if k[0] != who])
        p = rng.choice(nouns); noun = ctx.name(p)
        pl = B._plural_word(noun)
        t = rng.choice(WP_TPL[op]).format(who=who, who2=who2, him=him, pr=pr, pr_cap=pr.capitalize(), a=a, b=b, N=pl)
        ans = {"+": a + b, "-": a - b, "missing_add": b - a, "x": a * b}[op]
        items.append({"text": t, "a": a, "b": b, "op": op, "answer": ans, "unit": pl, "obj": p})
    return {"type": "story_problem", "title": title, "items": items, "work": work,
            "max": {"prek": 5, "k": 10, "1": 20, "2": 100}[ctx.band] if "x" not in ops else 25, "size": 30}


def _graph_data(ctx, k=3, mx=6):
    if "graph" not in ctx.data:
        pics = ctx.rng.sample(ctx.P.compact(k + 1), k)
        ns = ctx.rng.sample(range(1, mx + 1), k)
        ctx.data["graph"] = [{"obj": p, "n": n} for p, n in zip(pics, ns)]; ctx.data["graph_max"] = mx
    return ctx.data["graph"]


def g_pic_graph(ctx, title):
    mx = bv({"prek": 4, "k": 6, "_": 6}, ctx.band)
    return {"type": "pic_graph", "title": title, "data": _graph_data(ctx, 3, mx), "max": mx}


def g_bar_graph(ctx, title, mode="read", fresh=False):
    mx = bv({"prek": 5, "k": 6, "1": 10, "2": 10}, ctx.band)
    if fresh:
        ctx.data.pop("graph", None)
    data = _graph_data(ctx, bv({"prek": 3, "_": 4}, ctx.band), mx)
    return {"type": "bar_graph", "title": title, "data": data, "max": mx, "mode": mode, "step": 1 if mx <= 6 else 2}


def g_graph_q(ctx, title, asks=("how_many", "how_many", "most")):
    data = ctx.data.get("graph") or _graph_data(ctx)
    rng = ctx.rng
    items = []
    for a in bv(asks, ctx.band):
        if a == "how_many":
            items.append({"ask": a, "obj": rng.choice([d["obj"] for d in data if d["obj"] not in [i.get("obj") for i in items]])})
        elif a == "more_than":
            big, small = sorted(rng.sample(data, 2), key=lambda d: -d["n"])
            items.append({"ask": a, "objs": [big["obj"], small["obj"]]})
        else:
            items.append({"ask": a})
    return {"type": "graph_q", "title": title, "data": data, "items": items, "max": ctx.data.get("graph_max", 6)}


def g_measure(ctx, title, n=3, ruler=False):
    rng = ctx.rng
    mx = bv({"prek": 5, "k": 6, "_": 8}, ctx.band)
    things = rng.sample(list(B.THINGS), bv(n, ctx.band))
    ns = rng.sample(range(2, mx + 1), len(things))
    sec = {"type": "measure", "title": title, "items": [{"thing": t, "n": v} for t, v in zip(things, ns)], "max": mx,
           "unit": "inches" if ruler else "cubes", "unit_px": 26 if mx <= 6 else 22}
    if ruler: sec.update(ruler=True, ruler_n=mx)
    return sec


def g_coins(ctx, title, n=3, price=False):
    rng = ctx.rng
    items = []
    coins = bv({"k": [1, 5, 10], "1": [1, 5, 10], "2": [1, 5, 10, 25], "_": [1, 5, 10]}, ctx.band)
    oks = _shuffle_off(rng, [True, False, True][:bv(n, ctx.band)], [True] * 3)
    for i in range(bv(n, ctx.band)):
        cs = sorted((rng.choice(coins) for _ in range(rng.randint(2, 3 if price else 4))), reverse=True)
        it = {"coins": cs}
        if price:
            tot = sum(cs)
            it["price"] = max(1, tot - rng.randint(0, 4)) if oks[i] else tot + rng.randint(1, 6)
            it["obj"] = ctx.P.compact(1)[0]
        items.append(it)
    return {"type": "coins", "title": title, "items": items, "max": 99}


def g_array(ctx, title, n=2, mode="count", pics=False):
    rng = ctx.rng
    items = []
    for _ in range(bv(n, ctx.band)):
        it = {"rows": rng.randint(2, 4), "cols": rng.randint(2, 5)}
        if pics: it["obj"] = ctx.P.compact(1)[0]
        items.append(it)
    return {"type": "array", "title": title, "items": items, "mode": mode}


def g_legacy(ctx, block, title, **kw):
    """Existing number blocks with simple band-sized content (missing_number, ten_frame, draw_n)."""
    rng = ctx.rng
    if block == "missing_number":
        mx = bv({"prek": 10, "k": 20, "1": 50, "2": 100}, ctx.band)
        rows = []
        for _ in range(2):
            st = rng.randint(1, mx - 4)
            rows.append({"start": st, "step": 1, "n": 5, "blanks": sorted(rng.sample([1, 2, 3, 4], 2))})
        return {"type": "missing_number", "title": title, "rows": rows, "max": mx}
    if block == "ten_frame":
        return {"type": "ten_frame", "title": title, "rows": [{"n": v, "mode": "fill"} for v in rng.sample(range(2, 10 if ctx.band != "prek" else 6), 2)]}
    if block == "draw_n":
        v = rng.randint(3, 5) if ctx.band == "prek" else rng.randint(5, 9)
        o = ctx.P.compact(1)[0]
        return {"type": "draw_n", "title": title.replace("{n}", str(v)).replace("{things}", B._plural_word(ctx.name(o) or "star")), "obj": o, "n": v}
    raise ValueError(block)



def _match_pics(ctx, k):
    pics = [p for p in ctx.pics(lambda p: bool(ctx.name(p)) and " " not in ctx.name(p))]
    pics = list(dict.fromkeys(pics))
    if len({ctx.name(p) for p in pics}) < k:
        raise ValueError("sentence match: too few named pictures")
    out, names = [], set()
    for p in ctx.rng.sample(pics, len(pics)):
        if ctx.name(p) in names:
            continue
        names.add(ctx.name(p)); out.append(p)
        if len(out) == k:
            break
    return out


def _sentence_for(form, name):
    art = "an" if name[:1] in "aeiou" else "a"
    return {"has": f"I have {art} {name}.", "see_a": f"I see {art} {name}."}.get(form, f"I see the {name}.")


def g_sentence_match(ctx, title, n=3, form="the", size=30, row_h=42):
    """Read each sentence, draw a line to its picture. Uses the activity's drafted pairs when it has them."""
    k = bv(n, ctx.band)
    drafted = []
    prm = (ctx.activity or {}).get("params") or {}
    for it in (prm.get("pairs") or prm.get("sentences") or []) if isinstance(prm, dict) else []:
        if isinstance(it, dict) and it.get("art") and (it.get("sentence") or it.get("text")):
            drafted.append((str(it.get("sentence") or it.get("text")).strip(), str(it["art"])))
    drafted = [(snt, art) for snt, art in drafted if _exists_pic(art)]
    if len(drafted) >= 2 and len({a for _, a in drafted}) == len(drafted):
        left = [snt for snt, _ in drafted[:4]]
        pics = [a for _, a in drafted[:4]]
    else:
        pics = _match_pics(ctx, k)
        left = [_sentence_for(form, ctx.name(p)) for p in pics]
    m = len(pics)
    order = _shuffle_off(ctx.rng, list(range(m)), list(range(m)))
    right = [None] * m
    for i, j in enumerate(order):
        right[j] = {"obj": pics[i], "word": _noun_of(left[i], pics[i])}
    if m >= 4:
        row_h, size = min(row_h, 28), min(size, 22)
    return {"type": "match_pairs", "kind": "sentence", "wide": True, "left_w": 230, "right_w": 90,
            "title": title, "row_h": row_h, "size": size, "left": left, "pairs": order, "right": right}


def _noun_of(sentence, pic):
    from .msblocks import _name
    return _name(pic)


def _exists_pic(n):
    return any((Path(d) / f"{n}.png").is_file() for d in MS.CLIP_DIRS)


def g_sentence_pick(ctx, title, n=2, size=34):
    """Read a sentence and circle the picture it names."""
    from .msblocks import _name
    k = bv(n, ctx.band)
    pics = _match_pics(ctx, 3 * k)
    items = []
    for i in range(k):
        group = pics[3 * i:3 * i + 3]
        if len(group) < 3:
            break
        ans = group[0]
        choices = list(group)
        ctx.rng.shuffle(choices)
        items.append({"sentence": f"I see the {_name(ans)}.", "choices": choices, "answer": ans})
    if not items:
        raise ValueError("sentence pick: too few pictures")
    return {"type": "sentence_pick", "title": title, "items": items, "size": size}


from pathlib import Path
GENERATORS = {name[2:]: fn for name, fn in dict(globals()).items() if name.startswith("g_") and callable(fn)}
GENERATORS.update(PZ.GENERATORS)       # sudoku, crossword, word_scramble, cryptogram, hidden_pics, spot_diff, logic_grid


# ================================================================ declarative presets: skill -> header + sections per band
def S(_block, title, **params):
    return (_block, dict(title=title, **params))


DRAW = S("draw_write", "<b>Challenge!</b> Draw and write.", line={"prek": False, "_": True})
SKILLS: dict = {
    "rhyme": {"title": "Rhyming Words", "rx": r"rhym", "meta": (["Listen", "Rhyme", "Match", "Grow"], "Do they rhyme?", "Same ending sound!", "You are a rhyming superstar!", "Little hoots … Big readers"),
              "sections": {"prek": [S("pick_pic", "<b>Circle</b> the picture that rhymes.", kind="rhyme", size=30),
                                    S("yes_no2", "<b>Do they rhyme?</b> Circle yes or no.", kind="rhyme", use="pics", n=3),
                                    S("match_pairs", "<b>Match</b> the pictures that rhyme.", kind="rhyme", use="pics", n=3, row_h=44),
                                    S("pick_pic", "<b>Circle</b> the rhyming picture.", kind="rhyme", n=2),
                                    S("draw_write", "<b>Draw</b> something that rhymes with <b>cat</b>.", line=False)],
                           "_": [S("pick_word", "<b>Circle</b> the word that rhymes.", kind="rhyme"),
                                 S("yes_no2", "<b>Do they rhyme?</b> Circle yes or no.", kind="rhyme", n=4),
                                 S("match_pairs", "<b>Match</b> the words that rhyme.", kind="rhyme", n=3),
                                 S("sort_cols", "<b>Sort</b> the words by their rhyme.", kind="rhyme", mode="write", per=2),
                                 S("pick_word", "<b>Read</b> the word. <b>Circle</b> its rhyme.", kind="rhyme", lead="word"),
                                 S("draw_write", "<b>Write</b> a word that rhymes with <b>cat</b>. Draw it.", label="Rhymes with cat:", sample="hat")]}},
    "syllables": {"title": "Syllables", "rx": r"syllab|clap|beat", "meta": (["Say", "Clap", "Count", "Grow"], "Clap the word!", "One clap = one part", "You are a syllable superstar!", "Little hoots … Big readers"),
                  "sections": {"_": [S("clap", "<b>Clap</b> the word. Color a dot for each clap."),
                                     S("pic_find", "<b>Color</b> every picture with <b>2 claps</b>.", kind="syllables", n=8),
                                     S("odd_one", "<b>Circle</b> the one with a different number of claps.", kind="syllables", n=2),
                                     S("sort_cols", "<b>Draw a line</b> to its claps.", kind="syllables", mode="line", per=2, use="pics"),
                                     S("clap", "<b>Clap</b> it. <b>Write</b> how many claps.", mode={"prek": "dots", "_": "write"}),
                                     S("draw_write", "<b>Draw</b> something with 2 claps.", line={"prek": False, "_": True}, label="Its name:")]}},
    "category_sort": {"title": "Sorting", "rx": r"sort|group|categor|belong", "meta": (["Look", "Think", "Sort", "Grow"], "What goes together?", "Same group, same box!", "You are a sorting superstar!", "Little hoots … Big thinkers"),
                      "sections": {"_": [S("sort_cols", "<b>Draw a line</b> to each group.", kind="category", mode="line", per=2),
                                         S("pic_find", "<b>Color</b> the pictures that are <b>{G}</b>.", kind="category", n=8),
                                         S("odd_one", "<b>Circle</b> the one that does not belong.", kind="category", n=2),
                                         S("yes_no2", "<b>Look</b> and answer yes or no.", kind="category", n=3),
                                         S("pick_pic", "<b>Circle</b> the one that fits the group.", kind="category", n=2),
                                         DRAW]}},
    "matching": {"title": "Same and Different", "rx": r"match|same|different|find|color", "meta": (["Look", "Find", "Match", "Grow"], "Look closely!", "Find the same one!", "You are a matching superstar!", "Little hoots … Big thinkers"),
                 "sections": {"_": [S("match_pairs", "<b>Match</b> the same pictures.", kind="same", n=3, row_h=44),
                                    S("odd_one", "<b>Circle</b> the one that is different.", kind="flip", n=2),
                                    S("pic_find", "<b>Color</b> every picture that is the same as the first one.", kind="same", n=8),
                                    S("odd_one", "<b>Circle</b> the picture that does not match.", kind="same", n=2),
                                    S("pick_pic", "<b>Circle</b> the same picture.", kind="same", n=2),
                                    S("draw_write", "<b>Draw</b> two things that are the same.", line=False)]}},
    "size": {"title": "Big and Small", "rx": r"size|big|small|order|tall|short", "meta": (["Look", "Compare", "Order", "Grow"], "Big or small?", "Small, bigger, biggest!", "You are a sizing superstar!", "Little hoots … Big thinkers"),
             "sections": {"_": [S("size_order", "<b>Number</b> them 1, 2, 3 from smallest to biggest."),
                                S("size_order", "<b>Circle</b> the one the word asks for.", ask="either", n=2),
                                S("size_order", "<b>Number</b> them 1, 2, 3 from smallest to biggest."),
                                S("size_order", "<b>Circle</b> the biggest one.", ask="biggest", n=2),
                                S("draw_write", "<b>Draw</b> a big {N} and a small {N}.", line=False)]}},
    "word_search": {"title": "Word Search", "rx": r"word search|word find|find", "layout": "single",
                    "meta": (["Look", "Find", "Read", "Grow"], "Find the words!", {"2": "Across, down, diagonal!", "_": "Across and down!"}, "You are a word finding superstar!", "Little hoots … Big readers"),
                    "sections": {"_": [S("word_grid", {"2": "<b>Find</b> each word. <b>Circle</b> it. Words go across, down and diagonal.", "_": "<b>Find</b> each word. <b>Circle</b> it. Words go across and down."},
                                         big=True, size={"prek": 6, "k": 8, "1": 11, "2": 14}, n={"prek": 4, "k": 6, "1": 8, "2": 11}, dirs={"2": "all", "_": "across_down"})]},
                    "multi": {"_": [S("word_grid", "<b>Find</b> each word. <b>Circle</b> it in the grid."),
                                    S("letter_strip", "<b>Find</b> the word hiding in the letters.", n=3),
                                    S("match_pairs", "<b>Match</b> each word to its picture.", kind="name", n=3, row_h=44),
                                    S("label_pics", "<b>Write</b> the word for each picture.", n=4, cols=2),
                                    S("write_lines", "<b>Write</b> two words you found.", lines=2, numbered=True, samples="names")]}},
    "position": {"title": "Position Words", "rx": r"position|above|below|under|beside|where", "meta": (["Look", "Where", "Draw", "Grow"], "Where is it?", "On, under, beside!", "You are a position superstar!", "Little hoots … Big thinkers"),
                 "sections": {"_": [S("position", "<b>Where</b> is it? Circle the word."),
                                    S("position_yes_no", "<b>Look</b>. Is it true? Circle yes or no."),
                                    S("position", "<b>Circle</b> the word that tells where.", n=3),
                                    S("draw_write", "<b>Draw</b> a ball <b>under</b> a table.", line=False),
                                    S("draw_write", "<b>Draw</b> a star <b>above</b> a box.", line=False)]}},
    "patterns": {"title": "Patterns", "rx": r"pattern|what comes next", "meta": (["Look", "Say", "Extend", "Grow"], "What comes next?", "It repeats!", "You are a pattern superstar!", "Little hoots … Big thinkers"),
                 "sections": {"prek": [S("pattern", "<b>Circle</b> what comes next.", units=["AB"], n=2),
                                       S("pattern", "<b>Circle</b> what comes next.", units=["AB", "AAB"], n=2),
                                       S("pattern", "<b>Circle</b> what comes next.", units=["ABB", "AB"], n=2),
                                       S("pattern", "<b>Circle</b> the letter that comes next.", units=["AB", "ABB"], n=2, tokens="letters"),
                                       S("draw_write", "<b>Make</b> your own pattern. Draw it.", line=False)],
                              "_": [S("pattern", "<b>Circle</b> what comes next.", units=["AB", "AAB"], n=2),
                                    S("pattern", "<b>Circle</b> what comes next.", units=["ABB", "ABC"], n=2),
                                    S("pattern", "<b>Circle</b> the letter that comes next.", units=["AB", "ABC", "AAB"], n=2, tokens="letters"),
                                    S("pattern", "<b>Circle</b> the number that comes next.", units=["AB", "ABC", "AAB"], n=2, tokens="numbers"),
                                    S("draw_write", "<b>Make</b> your own pattern. Draw it.", line=False)]}},
    "mazes": {"title": "Mazes", "rx": r"maze|path|way", "layout": "single",
              "meta": (["Look", "Plan", "Trace", "Grow"], "Find the way!", "Stay inside the lines!", "You are a maze superstar!", "Little hoots … Big thinkers"),
              "sections": {"_": [S("maze", "<b>Help</b> the picture find its way. Draw a line from start to finish.", size={"prek": 46, "k": 44, "1": 40, "2": 38},
                                   cols={"prek": 8, "k": 11, "1": 13, "2": 16}, rows={"prek": 8, "k": 10, "1": 13, "2": 16},
                                   cell={"prek": 66, "k": 52, "1": 43, "2": 36})]},
              "multi": {"_": [S("maze", "<b>Help</b> the picture find its way."), S("maze", "<b>Find</b> the path to the end."),
                              S("trace_path", "<b>Trace</b> each path.", n=3), S("maze", "<b>Find</b> the way through."),
                              S("maze", "<b>Find</b> the way through.")]}},
    "dot_to_dot": {"title": "Dot to Dot", "rx": r"dot|connect", "layout": "single",
                   "meta": (["Count", "Connect", "Look", "Grow"], "Connect the dots!", "Follow the numbers!", "You are a counting superstar!", "Little hoots … Big counters"),
                   "sections": {"_": [S("dot_path", {"1": "<b>Count by 2s</b> to connect the dots in order. What is it?", "2": "<b>Count by 5s</b> to connect the dots in order. What is it?",
                                                    "_": "<b>Connect</b> the dots in order from 1. What is it?"}, big=True, n=1)]},
                   "multi": {"_": [S("dot_path", "<b>Connect</b> the dots in order."), S("dot_path", "<b>Connect</b> the dots in order."),
                                   S("legacy", "<b>Fill in</b> the missing numbers.", block="missing_number"),
                                   S("dot_path", "<b>Connect</b> the dots. What shape is it?", n=2),
                                   S("draw_write", "<b>Draw</b> your own dot picture.", line=False)]}},
    "color_code": {"title": "Color by Code", "rx": r"color|code|mystery", "layout": "single",
                   "meta": (["Read", "Solve", "Color", "Grow"], "Check the code!", {"1": "Add, then color!", "2": "Subtract, then color!", "_": "Number = color"}, "You are a color code superstar!", "Little hoots … Big thinkers"),
                   "sections": {"_": [S("color_code", {"1": "<b>Add</b> to find each number. <b>Color</b> the box with the matching color.", "2": "<b>Subtract</b> to find each number. <b>Color</b> the box with the matching color.",
                                                      "_": "<b>Color</b> each box by its number. What is the mystery picture?"}, big=True, scale={"1": 2, "2": 2, "_": 1}, ops={"1": "+", "2": "-", "_": None})]},
                   "multi": {"_": [S("color_code", "<b>Color</b> each box by its code."), S("code_pics", "<b>Solve</b> the code. Color the picture."),
                                   S("color_code", "<b>Color</b> each box by its code."), S("code_pics", "<b>Solve</b> the code. Color the picture."),
                                   S("draw_write", "<b>Make</b> your own color code.", line=False)]}},
    "number_writing": {"title": "Writing Numbers", "rx": r"number|trace|write|count", "meta": (["Count", "Trace", "Write", "Grow"], "Let's write numbers!", "Start at the top!", "You are a number writing superstar!", "Little hoots … Big counters"),
                       "sections": {"_": [S("trace_big", "<b>Count.</b> Trace the number.", what="numbers", count=True, n=2),
                                          S("trace_big", "<b>Trace</b> it. <b>Write</b> it.", what="numbers", write={"prek": False, "_": True}, n=4),
                                          S("legacy", "<b>Fill in</b> the missing numbers.", block="missing_number"),
                                          S("trace_big", "<b>Trace</b> the number words.", what="number_words", n=3, fs=30),
                                          S("legacy", "<b>Color</b> the circles to show the number.", block="ten_frame"),
                                          S("legacy", "<b>Challenge!</b> Draw {n} {things}.", block="draw_n")]}},
    "sequencing": {"title": "First, Next, Last", "rx": r"sequence|order|first|next|last|step", "meta": (["Look", "Order", "Tell", "Grow"], "What happens first?", "First, next, last!", "You are a sequencing superstar!", "Little hoots … Big thinkers"),
                   "sections": {"prek": [S("order_steps", "<b>Number</b> the pictures 1, 2, 3."), S("order_steps", "<b>Number</b> the pictures 1, 2, 3."),
                                         S("size_order", "<b>Number</b> them 1, 2, 3 from smallest to biggest."),
                                         S("trace_big", "<b>Trace</b> 1, 2, 3.", what="numbers", n=3), S("draw_write", "<b>Draw</b> what you do first in the morning.", line=False)],
                                "_": [S("order_steps", "<b>Number</b> the pictures 1, 2, 3."), S("order_steps", "<b>Read</b> the steps. Number them 1, 2, 3.", use="text"),
                                      S("order_steps", "<b>Number</b> the pictures 1, 2, 3."), S("order_steps", "<b>Read</b> the steps. Number them 1, 2, 3.", use="text"),
                                      S("write_lines", "<b>Write</b> how you make a {H}.", lines=3, starters=["First,", "Next,", "Last,"])]}},
    "writing": {"title": "Writing", "rx": r"writ|list|letter|opinion|how to|story", "meta": (["Think", "Plan", "Write", "Grow"], "Let's write!", "Capital, space, period!", "You are a writing superstar!", "Little hoots … Big writers"),
                "sections": {"_": [S("write_lines", "<b>List</b> {T} things you see.", lines=3, numbered=True, samples="names"),
                                   S("label_pics", "<b>Label</b> each picture.", n=4),
                                   S("write_lines", "<b>Finish</b> the sentence.", lines=2, starters=["I like", "I can see"], pic=True),
                                   S("write_lines", "<b>Write</b> about the picture.", lines=2, pic=True),
                                   S("draw_write", "<b>Draw</b> your favorite {T} thing. Write about it.", label="It is")]}},
    "word_problems": {"title": "Word Problems", "rx": r"word problem|story problem|problem", "meta": (["Read", "Think", "Solve", "Grow"], "Read it two times!", "Draw, then solve!", "You are a problem solving superstar!", "Little hoots … Big thinkers"),
                      "sections": {"_": [S("story_problem", "<b>Read</b>. Draw or show. <b>Solve</b>."), S("story_problem", "<b>Read</b>. Draw or show. <b>Solve</b>."),
                                         S("story_problem", "<b>Read</b>. Draw or show. <b>Solve</b>."), S("story_problem", "<b>Read</b>. Draw or show. <b>Solve</b>."),
                                         S("story_problem", "<b>Read</b>. Draw or show. <b>Solve</b>.")]}},
    "blends": {"title": "Consonant Blends", "rx": r"blend", "meta": (["Say", "Blend", "Read", "Grow"], "Two sounds together!", "s + n = sn", "You are a blends superstar!", "Little hoots … Big readers"),
               "sections": {"_": [S("pick_word", "<b>Circle</b> the blend you hear first.", kind="blend", mode="label"),
                                  S("word_blank", "<b>Write</b> the missing blend.", kind="blend"),
                                  S("sort_cols", "<b>Sort</b> the words by their blend.", kind="blend", per=2),
                                  S("word_add", "<b>Put</b> the blend and the rest together.", kind="blend"),
                                  S("write_lines", "<b>Write</b> two words that start with a blend.", lines=2, numbered=True, samples=["star", "frog"])]}},
    "cvce": {"title": "Magic e Words", "rx": r"cvce|magic|silent|long vowel|sneaky", "meta": (["Read", "Add e", "Write", "Grow"], "Magic e!", "The e makes the vowel say its name!", "You are a magic e superstar!", "Little hoots … Big readers"),
             "sections": {"_": [S("match_pairs", "<b>Add</b> an e. Match the new word.", kind="cvce_pair", n=4, row_h=34),
                                S("word_blank", "<b>Write</b> the missing long vowel.", kind="cvce", bank=False),
                                S("sort_cols", "<b>Sort</b>: short vowel or long vowel?", kind="cvce", per=3),
                                S("match_pairs", "<b>Add</b> an e. Match the new word.", kind="cvce_pair", n=3),
                                S("write_lines", "<b>Write</b> two magic e words.", lines=2, numbered=True, samples=["cake", "kite"])]}},
    "vowel_teams": {"title": "Vowel Teams", "rx": r"vowel team", "meta": (["Read", "Team Up", "Spell", "Grow"], "Two vowels, one sound!", "When two vowels go walking ...", "You are a vowel team superstar!", "Little hoots … Big readers"),
                    "sections": {"_": [S("word_blank", "<b>Write</b> the vowel team.", kind="team"),
                                       S("sort_cols", "<b>Sort</b> the words by vowel team.", kind="team", groups=3, per=2),
                                       S("pick_word", "<b>Circle</b> the vowel team you hear.", kind="team", mode="label", lead="word"),
                                       S("word_blank", "<b>Finish</b> each word with a vowel team.", kind="team"),
                                       S("write_lines", "<b>Write</b> a sentence with a vowel team word.", lines=2, samples=["I see a boat.", "The tree is green."])]}},
    "digraphs": {"title": "Digraphs", "rx": r"digraph", "meta": (["Say", "Find", "Sort", "Grow"], "Two letters, one sound!", "sh, ch, th, wh!", "You are a digraph superstar!", "Little hoots … Big readers"),
                 "sections": {"_": [S("pick_word", "<b>Circle</b> the digraph you hear.", kind="digraph", mode="label", lead="word"),
                                    S("sort_cols", "<b>Sort</b> the words by digraph.", kind="digraph", groups=2, per=3),
                                    S("word_blank", "<b>Write</b> the missing digraph.", kind="digraph"),
                                    S("sort_cols", "<b>Sort</b> the words by digraph.", kind="digraph", groups=3, per=2),
                                    S("write_lines", "<b>Write</b> two digraph words.", lines=2, numbered=True, samples=["ship", "chair"])]}},
    "compounds": {"title": "Compound Words", "rx": r"compound", "meta": (["Read", "Join", "Write", "Grow"], "Two words make one!", "snow + man = snowman", "You are a compound word superstar!", "Little hoots … Big readers"),
                  "sections": {"_": [S("word_add", "<b>Put</b> the two words together.", kind="compound"),
                                     S("match_pairs", "<b>Match</b> the parts to make a word.", kind="compound", n=4, row_h=34),
                                     S("word_add", "<b>Put</b> the two words together.", kind="compound"),
                                     S("match_pairs", "<b>Match</b> the parts to make a word.", kind="compound", n=4, row_h=34),
                                     S("write_lines", "<b>Write</b> a sentence with a compound word.", lines=2, samples=["I made a snowman."])]}},
    "shapes": {"title": "Shapes", "rx": r"shape|circle|square|triangle", "meta": (["Look", "Trace", "Name", "Grow"], "Let's find shapes!", "Count the sides!", "You are a shape superstar!", "Little hoots … Big thinkers"),
               "sections": {"_": [S("shape_trace", "<b>Trace</b> each shape."), S("shape_find", "<b>Color</b> every <b>{S}</b>."),
                                  S("shape_find", "<b>Color</b> every <b>{S}</b>."),
                                  S("shape_sides", "<b>Count</b> the sides and corners.") if True else None,
                                  S("draw_write", "<b>Draw</b> a picture made of shapes.", line=False)],
                            "prek": [S("shape_trace", "<b>Trace</b> each shape."), S("shape_find", "<b>Color</b> every <b>{S}</b>."),
                                     S("shape_find", "<b>Color</b> every <b>{S}</b>."), S("shape_trace", "<b>Trace</b> each shape.", n=3),
                                     S("draw_write", "<b>Draw</b> a circle and a square.", line=False)]}},
    "graphs": {"title": "Graphs", "rx": r"graph|chart|tally", "meta": (["Count", "Graph", "Compare", "Grow"], "Read the graph!", "Count each row!", "You are a graphing superstar!", "Little hoots … Big thinkers"),
               "sections": {"_": [S("pic_graph", "<b>Read</b> the picture graph."), S("graph_q", "<b>Answer</b> the questions.", asks=["how_many", "how_many", "most"]),
                                  S("graph_q", "<b>Compare</b> the rows.", asks={"prek": ["fewest", "how_many"], "_": ["fewest", "more_than", "total"]}),
                                  S("bar_graph", "<b>Read</b> the bar graph.", fresh=True), S("graph_q", "<b>Answer</b> about the bar graph.", asks=["how_many", "most"])]}},
    "measurement": {"title": "Measuring Length", "rx": r"measur|length|long|inch", "meta": (["Look", "Measure", "Compare", "Grow"], "How long is it?", "No gaps, no overlaps!", "You are a measuring superstar!", "Little hoots … Big thinkers"),
                    "sections": {"_": [S("measure", "<b>Count</b> the cubes. How long is it?", n=2), S("measure", "<b>Measure</b> each one.", n=2),
                                       S("measure", "<b>Use</b> the ruler. How long is it?", n=2, ruler=True),
                                       S("size_order", "<b>Number</b> them 1, 2, 3 from shortest to longest.", n=1),
                                       S("draw_write", "<b>Draw</b> a line 5 cubes long.", line=False)]}},
    "money": {"title": "Counting Money", "rx": r"money|coin|cent|penny|dime", "meta": (["Count", "Add", "Pay", "Grow"], "Count the coins!", "Start with the biggest!", "You are a money superstar!", "Little hoots … Big thinkers"),
              "sections": {"_": [S("coins", "<b>Count</b> the coins. Write the total."), S("coins", "<b>Can you buy it?</b> Circle yes or no.", price=True),
                                 S("coins", "<b>Count</b> the coins. Write the total."), S("coins", "<b>Can you buy it?</b> Circle yes or no.", price=True),
                                 S("draw_write", "<b>Draw</b> coins that make 30¢.", line=False)]}},
    "arrays": {"title": "Arrays", "rx": r"array|rows|equal groups|multipl", "meta": (["Count", "Rows", "Add", "Grow"], "Rows and columns!", "Equal rows!", "You are an array superstar!", "Little hoots … Big thinkers"),
               "sections": {"_": [S("array", "<b>Count</b> the rows and how many in each."), S("array", "<b>Write</b> the repeated addition.", mode="add"),
                                  S("array", "<b>Count</b> the array.", pics=True), S("story_problem", "<b>Read</b> and solve.", ops=["x"]),
                                  S("draw_write", "<b>Draw</b> an array with 3 rows of 4.", line=False)]}},
    "prek_words": {"title": "Picture Words", "rx": r"word|trace|label|sentence", "meta": (["Look", "Trace", "Match", "Grow"], "Let's trace words!", "Trace from left to right!", "You are a word superstar!", "Little hoots … Big readers"),
                   "sections": {"_": [S("trace_pics", "<b>Trace</b> the word under each picture.", n=3),
                                      S("match_pairs", "<b>Match</b> the same words.", kind="same_word", n=3, row_h=40),
                                      S("trace_big", "<b>Trace</b> the letters.", what="letters", n=4),
                                      S("letter_strip", "<b>Find</b> the word in the letters.", n=3, length=7),
                                      S("draw_write", "<b>Draw</b> your favorite picture.", line=False)]}},
    "letters": {"title": "Letters", "rx": r"letter|alphabet|abc", "meta": (["Look", "Trace", "Find", "Grow"], "Let's learn letters!", "Big letter, small letter!", "You are a letter superstar!", "Little hoots … Big readers"),
                "sections": {"_": [S("trace_big", "<b>Trace</b> the big and small letters.", what="letters", n=4),
                                   S("trace_pics", "<b>Trace</b> the word under each picture.", n=3),
                                   S("trace_big", "<b>Trace</b> more letters.", what="letters", n=4),
                                   S("letter_strip", "<b>Find</b> the word in the letters.", n=3, length=7),
                                   S("draw_write", "<b>Draw</b> your favorite picture.", line=False)]}},
    "labels": {"title": "Labeling", "rx": r"label|name|word", "meta": (["Look", "Name", "Write", "Grow"], "Label it!", "Spell it out!", "You are a labeling superstar!", "Little hoots … Big writers"),
               "sections": {"_": [S("label_pics", "<b>Label</b> each picture.", n=4), S("letter_strip", "<b>Find</b> the word in the letters.", n=3),
                                  S("label_pics", "<b>Label</b> each picture.", n=4),
                                  S("write_lines", "<b>Write</b> a sentence about the picture.", lines=2, pic=True),
                                  S("draw_write", "<b>Draw</b> and label a {T} picture.", label="Label:")]}},
}
# trim an accidental None
SKILLS["shapes"]["sections"]["_"] = [s for s in SKILLS["shapes"]["sections"]["_"] if s]

# activity type -> skill. A dict picks per band; a list of (regex, skill) picks by the activity's title/skill words (first match, else last).
# ---- the other puzzle skills: ONE big puzzle each ("layout": "single"). Their blocks live in mspuzzles.py.
SKILLS.update({
    "sudoku": {"title": "Sudoku", "rx": r"sudoku", "layout": "single",
               "meta": (["Look", "Think", "Fill", "Grow"], "Use your brain!", "Once in each row!", "You are a sudoku superstar!", "Little hoots … Big thinkers"),
               "sections": {"_": [S("sudoku", {"prek": "<b>Draw</b> the missing pictures. Each picture goes once in every row and column.",
                                               "k": "<b>Draw</b> the missing pictures. Each picture goes once in every row, column and box.",
                                               "_": "<b>Write</b> the missing numbers. Each number goes once in every row, column and box."})]}},
    "crossword": {"title": "Crossword", "rx": r"crossword", "layout": "single",
                  "meta": (["Look", "Spell", "Cross", "Grow"], "Write the words!", "Across and down!", "You are a crossword superstar!", "Little hoots … Big readers"),
                  "sections": {"_": [S("crossword", "<b>Look</b> at each picture. <b>Write</b> its word in the grid.")]}},
    "word_scramble": {"title": "Word Scramble", "rx": r"scramble|unscramble", "layout": "single",
                      "meta": (["Look", "Think", "Spell", "Grow"], "Unscramble it!", "Mixed-up letters!", "You are a word scramble superstar!", "Little hoots … Big readers"),
                      "sections": {"_": [S("word_scramble", "<b>Unscramble</b> the letters. <b>Write</b> the word for each picture.")]}},
    "secret_code": {"title": "Secret Code", "rx": r"secret|code ?break|cryptogram|decode", "layout": "single",
                    "meta": (["Look", "Match", "Decode", "Grow"], "Crack the code!", "Number = letter!", "You are a code breaker superstar!", "Little hoots … Big thinkers"),
                    "sections": {"_": [S("cryptogram", "<b>Crack</b> the code. <b>Write</b> the letter for each number.")]}},
    "hidden_pictures": {"title": "Hidden Pictures", "rx": r"hidden|hide|find and circle|seek", "layout": "single",
                        "meta": (["Look", "Search", "Circle", "Grow"], "Look closely!", "Can you find them?", "You are a super searcher!", "Little hoots … Big thinkers"),
                        "sections": {"_": [S("hidden_pics", "<b>Find</b> the hidden pictures. <b>Circle</b> every one.")]}},
    "spot_difference": {"title": "Spot the Difference", "rx": r"differen|spot", "layout": "single",
                        "meta": (["Look", "Compare", "Circle", "Grow"], "What changed?", "Look closely!", "You are a super spotter!", "Little hoots … Big thinkers"),
                        "sections": {"_": [S("spot_diff", "<b>Spot</b> the differences. <b>Circle</b> them in the second picture.")]}},
    "read_match": {"title": "Read and Match", "rx": r"read and match|sentence", "meta": (["Read", "Match", "Check", "Grow"], "Read each sentence!", "Find its picture!", "You are a reading superstar!", "Little hoots … Big readers"),
                    "sections": {"_": [S("sentence_match", "<b>Read</b> each sentence. Draw a line to its picture.", n=3),
                                       S("sentence_match", "<b>Read</b> and match again.", n=3, form="has"),
                                       S("sentence_pick", "<b>Read</b> the sentence. <b>Circle</b> its picture.", n=2),
                                       S("sentence_match", "<b>Match</b> each sentence to its picture.", n=3, form="see_a"),
                                       S("sentence_pick", "<b>Read</b> the sentence. <b>Circle</b> the picture it names.", n=1)]}},
    "logic_puzzle": {"title": "Logic Puzzle", "rx": r"logic", "layout": "single",
                     "meta": (["Read", "Think", "Mark", "Grow"], "Use the clues!", "Think it through!", "You are a logic superstar!", "Little hoots … Big thinkers"),
                     "sections": {"_": [S("logic_grid", "<b>Read</b> the clues. <b>Mark</b> the box that matches each person.")]}},
})


def _B(skill, bands):
    """A skill for some grade bands only: _B("crossword", "k12") -> {"k": ..., "1": ..., "2": ...} (no PreK)."""
    keys = {"k12": ("k", "1", "2"), "12": ("1", "2"), "all": ("prek", "k", "1", "2")}[bands]
    return {b: skill for b in keys}


TYPE_SKILL = {
    "rhyme": "rhyme", "syllable_clap": "syllables", "category_sort": "category_sort", "match_same": "matching", "find_and_color": "matching",
    "order_by_size": "size", "word_search": "word_search", "position_words": "position", "pattern_ab": "patterns", "maze": "mazes",
    "dot_to_dot": "dot_to_dot", "color_by_code": "color_code", "trace_numbers": "number_writing", "sequence_123": "sequencing",
    "list_writing": "writing", "how_to_writing": "writing", "opinion_writing": "writing", "friendly_letter": "writing",
    "word_problem": "word_problems", "blends_cvce": [(r"cvce|magic|silent|long", "cvce"), (r".", "blends")], "vowel_teams": "vowel_teams",
    "digraph_sort": "digraphs", "compound_words": "compounds", "trace_shapes": "shapes", "shape_hunt": "shapes",
    "picture_graph": "graphs", "read_bar_graph": "graphs", "measure_length": "measurement", "count_money": "money", "arrays": "arrays",
    # PreK answers by tracing, circling, matching or drawing: its word pages use the prek_words preset
    "trace_words": {"prek": "prek_words"}, "trace_and_copy_words": {"prek": "prek_words"}, "trace_sentences": {"prek": "prek_words"},
    "label_picture": {"prek": "prek_words", "k": "labels", "1": "labels", "2": "labels"},
    # K/1st read_and_match used to fall into the CVC family (missing vowels, sound boxes); it is sentence-to-picture matching
    "read_and_match": {"k": "read_match", "1": "read_match"},
    # Step 3: grade 2 missing_numbers / compare_quantities keep their own counting-skill layout (not place value)
    "number_order": "counting",
    # puzzle types: the one-big-puzzle layout. Types a band cannot read or reason out are left out of that band (no PreK crossword).
    "sudoku": "sudoku", "picture_sudoku": "sudoku", "number_sudoku": "sudoku",
    "crossword": _B("crossword", "k12"), "crossword_puzzle": _B("crossword", "k12"),
    "word_scramble": _B("word_scramble", "k12"), "unscramble": _B("word_scramble", "k12"),
    "secret_code": _B("secret_code", "k12"), "cryptogram": _B("secret_code", "k12"), "code_breaker": _B("secret_code", "k12"),
    "hidden_picture": "hidden_pictures", "hidden_pictures": "hidden_pictures", "hidden_objects": "hidden_pictures", "find_hidden": "hidden_pictures",
    "spot_the_difference": "spot_difference", "spot_difference": "spot_difference", "find_differences": "spot_difference",
    "logic_grid": _B("logic_puzzle", "k12"), "logic_puzzle": _B("logic_puzzle", "k12"),
    "mystery_picture": "color_code", "color_by_number": "color_code", "connect_the_dots": "dot_to_dot", "word_find": "word_search", "maze_puzzle": "mazes",
}
# per-preset writing prompts for the writing types (the type picks the lead section)
WRITING_LEAD = {
    "list_writing": S("write_lines", "<b>List</b> {T} things you see.", lines=3, numbered=True, samples="names"),
    "how_to_writing": S("write_lines", "<b>Tell</b> how to make a {H}.", lines=3, starters=["First,", "Next,", "Last,"]),
    "opinion_writing": S("write_lines", "<b>What</b> is the best {T} thing? Why?", lines=3, starters=["I think", "because", "That is why"]),
    "friendly_letter": S("write_lines", "<b>Write</b> a letter to a friend.", lines=4, starters=["Dear", "", "", "Love,"]),
}


# row weights for taller engine blocks (msplan._rows reads TALL)
TALL = {"word_grid": 1.35, "sort_cols": 1.05, "order_steps": 1.0, "story_problem": 1.0, "pic_graph": 1.1, "bar_graph": 1.1, "maze": 1.0}


def skill_for(activity: dict, band: str) -> str | None:
    t = str(activity.get("type") or "")
    m = TYPE_SKILL.get(t)
    if isinstance(m, dict):
        m = m.get(band)
        # a PreK tracing page about letters (alphabet, ABC) is the letter-recognition preset, not picture words
        if m == "prek_words" and re.search(r"letter|alphabet|\babc\b", f'{activity.get("title", "")} {activity.get("skill", "")}', re.I):
            m = "letters"
    elif isinstance(m, list):
        text = f'{activity.get("title", "")} {activity.get("skill", "")}'
        m = next((sk for rx, sk in m if re.search(rx, text, re.I)), m[-1][1])
    if m is None and t == "custom_svg":
        text = f'{activity.get("title", "")} {activity.get("skill", "")}'
        m = next((sk for sk, d in SKILLS.items() if d.get("rx") and sk != "reading" and re.search(d["rx"], text, re.I)), "custom")
    return m


def layout_of(skill: str, activity: dict | None = None) -> str:
    """"single" (one big puzzle) or "multi" (5-6 numbered boxes). The preset says; an activity may ask for "multi" when the
    preset has a "multi" section list, or bring its own sections."""
    lay = SKILLS[skill].get("layout", "multi")
    if lay == "single" and (activity or {}).get("layout") == "multi" and SKILLS[skill].get("multi"):
        return "multi"
    return lay


def puzzle_types(band: str | None = None) -> list[str]:
    """Every activity type that renders as one big puzzle (data-driven from SKILLS' "layout": "single")."""
    out = []
    for t in TYPE_SKILL:
        for b in ([band] if band else ["prek", "k", "1", "2"]):
            sk = skill_for({"type": t}, b)
            if sk and SKILLS.get(sk, {}).get("layout") == "single":
                out.append(t); break
    return out


def sections_for(skill: str, band: str, activity: dict | None = None) -> list:
    secs = SKILLS[skill]["sections"]
    if activity and layout_of(skill, activity) == "multi" and SKILLS[skill].get("layout") == "single":
        secs = SKILLS[skill]["multi"]
    return list(secs.get(band) or secs.get("_"))


def build_sections(skill: str, ctx: Ctx, override: list | None = None) -> list[dict]:
    """Generate the sections of a preset (or the activity's own section list) for this band and theme."""
    plan = []
    if override:
        for s in override:
            s = dict(s)
            if "type" in s and "block" not in s:            # already a complete section: used as written
                plan.append(("_as_is", s)); continue
            plan.append((s.pop("block"), s))
    else:
        plan = sections_for(skill, ctx.band, ctx.activity)
        lead = WRITING_LEAD.get(str(ctx.activity.get("type")))
        if skill == "writing" and lead:
            plan = [lead] + [p for p in plan if p is not plan[0]][:4]
        if skill == "writing":
            from . import msthemetext as TT
            opts = TT.writing(ctx.theme, str(ctx.activity.get("type") or ""))
            ctx.theme_prompt = ctx.rng.choice(opts) if opts else None
    out = []
    for block, params in plan:
        if block == "_as_is":
            out.append(params); continue
        params = {k: bv(v, ctx.band) for k, v in params.items()}      # per-band values are resolved once, here
        title = params.pop("title", "")
        def make():
            p = dict(params)
            return GENERATORS[block](ctx, title=title, **p) if block != "legacy" else g_legacy(ctx, p.pop("block"), title, **p)
        try:
            out.append(make())
        except (ValueError, IndexError):
            ctx.allow_neutral = True             # last resort: season-neutral partner pictures (logged in qa/notes.json)
            try:
                out.append(make())
            finally:
                ctx.allow_neutral = False
    return out


# saved automatic theme sets (shared/themes/*.json, made by msautotheme) join the tables above
try:
    from . import themestore as _TS
    _TS.merge(__name__, globals())
except Exception as _e:  # noqa: BLE001 - a broken theme file never breaks an import
    print("themestore:", _e)
