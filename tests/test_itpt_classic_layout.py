import os
from unittest.mock import patch

import _support  # isolate production paths before imports
from oakwonder import blueprints, draft, packet, rulebook


def test_retired_layout_cannot_be_restored_by_an_old_order_or_renderer_override():
    payload = {'content': {'page_style': 'multisection'}}
    content, _ = draft._assemble({'bp_page_style': 'multisection'}, 'old-order', 'sample', payload)
    assert content.get('page_style') == 'legacy'
    with patch.dict(os.environ, {'OAK_PAGE_STYLE': 'multisection'}):
        assert packet.page_style(content) == 'legacy'
        assert packet.page_style({'page_style': 'multisection'}) == 'legacy'


def test_planner_does_not_offer_activities_that_only_have_numbered_templates():
    for band in rulebook.BANDS:
        assert rulebook.allowed_types(band)
        assert not (set(rulebook.allowed_types(band)) & set(packet.MS_ONLY_TYPES))


def test_cached_preview_and_prompt_cannot_advertise_numbered_templates():
    activity = {'type': 'rhyme', 'title': 'Rhyming', 'sections': ['listen', 'choose'], 'thumb': 'data:image/jpeg;base64,old'}
    plan = {'name': 'Rhyming practice', 'key': 'A', 'activities': [activity], 'render': {'state': 'passed'}}
    out = blueprints.classic_view({'blueprints': [plan]})['blueprints'][0]
    assert out['activities'] == [{'type': 'rhyme', 'title': 'Rhyming'}]
    assert out['render']['state'] == 'passed'
    assert 'sections:' not in blueprints.as_brief(plan, {})
    assert activity['sections'] == ['listen', 'choose']
