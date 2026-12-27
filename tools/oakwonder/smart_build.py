"""Independent, deterministic blueprint rubric. No model ratings or predicted sales."""
import re
from . import blueprints as B

THRESHOLD = 8.0


def pick(plans, allow_below=False):
    # Tie-break on intent, then mechanics rather than the planner's A/B/C order.
    scored = [b for b in plans if isinstance(b.get('smart'), dict) and b['smart'].get('score') is not None]
    eligible = [b for b in scored if b['smart']['score'] >= THRESHOLD]
    pool = eligible if eligible else (scored if allow_below else [])
    return max(pool, key=lambda b: (b['smart']['score'], b['smart'].get('intent', 0),
               tuple(a['type'] for a in b.get('activities', [])), b.get('name', '')), default=None)


def evaluate(g, allow_below=False):
    term, grade, n = g['term'], g['grade'], g['pages']
    market = g.get('market') or {}
    rows = [r for r in market.get('top') or [] if r.get('title') and r.get('skills')]
    claims = B._claims([term])
    for b in g['blueprints']:
        b.pop('smart', None)
        acts, render = b.get('activities') or [], b.get('render') or {}
        if (not n or len(acts) != n or b.get('ok') is not True or b.get('problems') or
                (g.get('render') or {}).get('state') != 'passed' or render.get('state') != 'passed' or
                render.get('rendered') != n or render.get('problems') or not b.get('name') or
                B.validate(b, term, grade, n) or B.MQA.title_rule(b, [term, b['name']])):
            continue
        types = [a['type'] for a in acts]
        unique = set(types)
        # Full intent credit at 1.25x minimum coverage; also check narrow queries like addition.
        shares = [sum(bool(f(a)) for a in acts) / (n * need * 1.25) for _, f, need in claims]
        skills = {k for k, (_, ts, *_) in B.CP.SKILLS.items() if unique.intersection(ts)}
        # A generic sentence match is not proof of CVC or sight-word instruction.
        for label in ('cvc words', 'sight words'):
            if not any(re.search(B.CP.SKILLS[label][0], a.get('skill','').lower()) for a in acts):
                skills.discard(label)
        if 'story_retell' in unique: skills.update(('reading', 'sequencing'))
        if 'rhyme' in unique: skills.add('rhyming')
        requested = {k for k, (rx, *_) in B.CP.SKILLS.items() if re.search(rx, term.lower())}
        if requested:
            shares.append(len(requested & skills) / len(requested))
        intent = min([1.] + shares) if shares else .8
        if 'reading' in requested:
            # Prioritize direct passage questions over supporting phonics or cloze.
            direct = sum(t == 'reading_comprehension' for t in types)
            retell = types.count('story_retell')
            intent *= .85 + .15 * min(1, (direct + .5*retell) / min(3, n))
        # Compare advertised skills only. Sparse evidence never qualifies for auto-build.
        advantage = appeal = 0.
        if len(rows) >= 3 and not market.get('error'):
            counts = {k: sum(k in r['skills'] for r in rows) for k in skills}
            rare = sum(c / len(rows) < .25 for c in counts.values())
            prep = sum(bool(set(r.get('formats') or []).intersection(B.CP.VULNERABLE)) and
                       'no prep' not in r['formats'] for r in rows) / len(rows)
            advantage = .6 * min(1, rare / 3) + .4 * prep
            # Demand proxy: share of the reviewed competitors signaling a shared skill.
            appeal = sum(bool(skills.intersection(r['skills'])) and (r.get('reviews') or 0) > 0
                         for r in rows) / len(rows)
        standards = {a['standard'] for a in acts}
        mapped = sum(a['standard'] == B.RB.standard_for(a['type'], B.band_of(grade)) for a in acts)
        quality = .5 * mapped/n + .5 * min(1, len(standards)/min(n, 4))
        variety = .7 * len(unique)/n + .3 * sum(a != c for a,c in zip(types,types[1:])) / max(1,n-1)
        parts = dict(intent=3*intent, advantage=2.5*advantage, education=2*quality,
                     variety=1.5*variety, appeal=appeal)
        b['smart'] = {k:round(v, 2) for k,v in parts.items()}
        b['smart']['score'] = int((sum(parts.values()) + 1e-9)*100)/100
    winner = pick(g['blueprints'], allow_below=allow_below)
    g['smart_winner'] = winner['key'] if winner else None
    g['smart_fallback'] = bool(winner and winner['smart']['score'] < THRESHOLD)
    return winner