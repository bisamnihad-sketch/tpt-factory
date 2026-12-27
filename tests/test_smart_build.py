import _support
import server as S
from oakwonder import smart_build as smart


def test_default_and_manual():
    assert S.bp_pref({}) == 'smart'
    assert S.bp_pref({'bp_preferred':'B'}) == 'B'
    assert S.batch_orders([dict(term='winter math',grades=['K'],pages=12)])[0]['bp_preferred']=='smart'


def test_threshold_and_ranking():
    def plan(key,score):
        return dict(key=key,smart={'score':score},competitiveness=10 if key=='A' else 1)
    assert smart.pick([plan('A',7.9)]) is None
    assert smart.pick([plan('A',7.1),plan('B',7.9)], allow_below=True)['key']=='B'
    assert smart.pick([plan('A',7.9),plan('B',8)], allow_below=True)['key']=='B'
    assert smart.pick([plan('A',7.9),plan('B',8)])['key']=='B'
    assert smart.pick([plan('A',8.1),plan('C',9)])['key']=='C'


def test_invalid_never_scored():
    for flags in [dict(ok=False),dict(ok=True,problems=['bad']),dict(ok=True,render={'state':'error'}),dict(ok=True)]:
        b=dict(flags,smart={'score':10},key='A',competitiveness=10)
        assert smart.evaluate(dict(term='winter math',grade='K',pages=14,blueprints=[b],render={'state':'passed'})) is None
        assert 'smart' not in b


def test_one_retry_then_stop(monkeypatch, tmp_path):
    order = dict(id='trial', term='winter math', grades=['K'], notes='', pages=14,
                 status='New', blueprints_state='ready', bp_auto=True)
    path = tmp_path / 'trial.json'
    result = dict(order_id='trial', term=order['term'], grade='K', pages=14, blueprints=[], state='ready')
    S.wj(path, result)
    monkeypatch.setattr(S,'order_get',lambda *a:(None,None,dict(order)))
    monkeypatch.setattr(S,'bp_path',lambda *a:path)
    monkeypatch.setattr(S,'_set_order',lambda *a,**kw:order.update(kw))
    attempts = []
    monkeypatch.setattr(S,'bp_start',lambda *a,**kw:attempts.append(kw) or (200,{}))
    monkeypatch.setattr(S.BU,'enqueue',lambda *a:1/0)
    assert S.bp_autobuild({},'trial') == {'retry':True}
    S.wj(path,dict(result,smart_retry=True))
    assert S.bp_autobuild({},'trial') == {'review':True}
    assert not order['bp_auto'] and attempts == [{'retry':True}]
    assert S.bp_autobuild({},'trial')['skipped']
    order.update(bp_auto=True,pages=12)
    assert S.bp_autobuild({},'trial')['review'] and not order['bp_auto']


def test_scorer_uses_rendered_tasks_not_self_rating(monkeypatch):
    from oakwonder import planner
    term = 'groundhog day reading comprehension kindergarten'
    plans = planner.skeletons(term,'K',14)
    assert [[a['type'] for a in b['activities']] for b in plans] != [
        [a['type'] for a in b['activities']] for b in planner.skeletons(term,'K',14,retry=True)]
    for b in plans:
        b.update(ok=True, problems=[], render=dict(state='passed',rendered=14))
    g = dict(term=term, grade='K', pages=14, blueprints=plans, render=dict(state='passed'))
    assert smart.evaluate(g) is None
    assert all(b['smart']['score'] < 8 for b in plans)
    g['market'] = dict(top=[dict(title=str(i), skills=['reading'], formats=['craft'], reviews=3) for i in range(5)])
    winner = smart.evaluate(g)
    assert winner and winner['smart']['score'] >= 8
    scores = [b['smart'] for b in plans]
    for b in plans: b['competitiveness'] = -999 if b is winner else 999
    assert smart.evaluate(g) is winner and scores == [b['smart'] for b in plans]
    winner['render']['rendered'] = 13
    assert smart.evaluate(g) is not winner and 'smart' not in winner
