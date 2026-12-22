import _support
from oakwonder import blueprints as B, planner, msplan, mqa
import pytest

TERM = 'groundhog day reading comprehension kindergarten'

def test_structural_capacity():
    assert B.capacity_for(TERM,['K'],14)['ok']
    assert B.capacity_for(TERM,['K'],17)['max_pages']==16
    assert not B.capacity_for(TERM,['K','PreK'],14)['ok']
    assert not B.capacity_for('winter reading comprehension',['2nd'],14)['ok']
    assert not B.capacity_for('winter tracing',['K'],24)['ok']
    assert not B.capacity_for('winter math',['2nd'],30)['ok']

def test_reject_before_market_or_planning(monkeypatch):
    monkeypatch.setattr(B.CP,'scan',lambda *a,**kw:pytest.fail('market called'))
    with pytest.raises(ValueError,match='comprehension'):
        B.generate(TERM,'K',18)

def test_k_reading_is_real():
    assert 'sequence_123' not in B.allowed_types('k')
    for term in [TERM,'winter reading comprehension kindergarten','presidents day reading comprehension kindergarten']:
        for b in planner.skeletons(term,'K',14):
            assert sum(mqa._is_reading_comp(a) for a in b['activities'])>=7
    for t,block in [('reading_comprehension','story_choice'),('story_retell','story_order'),('fill_in_the_blank','fill_sentence'),('read_and_match','match_pairs')]:
        spec=msplan.plan({'type':t},{'grade':'K','term':TERM,'title':TERM},0)
        sections=[s['type'] for row in spec['rows'] for s in row['sections']]
        assert block in sections,sections
        if t=='story_retell': assert sections[:2]==['read_passage','story_order']

def test_no_invalid_selection():
    import server as S
    assert S._auto_plan([dict(key='A',ok=True,name='Tracing',activities=[dict(type='rhyme')])],'A','literacy') is None
    assert S._auto_plan([dict(key='B',ok=False,problems=['bad'],render={'state':'passed'})],'B') is None
    with pytest.raises(S._BadRequest):
        S.batch_orders([dict(term=TERM,grades=['K'],pages=18)])

def test_k_stories_require_distinct_content():
    from oakwonder import content_check as cc
    text=['The sun is up.', 'A groundhog comes out.', 'He sees a shadow.']
    pages=[dict(type=t,params={'passage':text}) for t in ('story_retell','reading_comprehension')]
    assert any('repeats' in e for e in cc.k_story_errors(pages))
    assert cc.k_story_errors([pages[0]])==[]
    assert cc.k_story_errors([dict(type='story_retell',params={})])
