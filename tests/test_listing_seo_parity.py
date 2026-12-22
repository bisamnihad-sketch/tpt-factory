import json

import _support  # noqa: F401
from oakwonder import autobuild, listing


def test_generated_packet_listing_uses_rendered_titles_and_keeps_upload_settings(tmp_path, monkeypatch):
    d = tmp_path / 'build' / 'thanksgiving-writing-k'
    d.mkdir(parents=True)
    brand = tmp_path / 'brand.json'
    brand.write_text(json.dumps({'store_name': 'AraCraft Co'}))
    monkeypatch.setenv('OAK_BRAND', str(brand))
    content = {'title': 'Thanksgiving Packet No Prep', 'term': 'Thanksgiving writing', 'grade': 'K',
        'activities': [{'title': 'Planner wording', 'type': 'trace_words', 'kind': 'writing', 'standard': 'L.K.1'},
                       {'title': 'Read the words', 'type': 'read_and_match', 'kind': 'literacy', 'standard': 'RF.2.3'}]}
    meta = {'NP': 5, 'activities': 2, 'KEYMAP': {}, 'TOC': [[4, 'Trace Feast Words'], [5, 'Match Feast Words']]}
    for name, obj in [('content', content), ('meta', meta), ('listing', {'price': 7.5})]:
        (d / f'{name}.json').write_text(json.dumps(obj))
    md = autobuild.write_default_listing_md(d, content, meta).read_text()
    result = listing.compile_listing(d)
    assert result['title'] == 'Thanksgiving Writing & Literacy Activities | Kindergarten November No Prep'
    assert result['description'] == listing._parse_md(md)['description']
    assert '© AraCraft Co' in result['description'] and '**' not in result['description']
    assert 'Trace Feast Words' in result['description'] and 'Planner wording' not in result['description']
    assert '5-page PDF' in result['description'] and result['answer_key'] == 'Not Included'
    assert not any('answer key' in k for k in result['keywords']) and 'answer key' not in result['description'].lower()
    assert result['standards_ccss'] == ['L.K.1']
    assert result['price'] == 7.5
    assert result['files'] == {'pdf': 'thanksgiving-writing-k-packet.pdf',
        'thumbnails': ['cover.png', 'thumb-1.png', 'thumb-2.png', 'thumb-3.png'], 'preview': 'thumb-4.png'}


def test_compile_preserves_a_curated_title_and_description(tmp_path):
    d = tmp_path / 'products' / 'thanksgiving-writing-k'
    d.mkdir(parents=True)
    content = {'title': 'Thanksgiving Packet', 'term': 'Thanksgiving writing', 'grade': 'K',
        'activities': [{'title': 'Trace Feast Words', 'type': 'trace_words', 'kind': 'writing'}]}
    (d / 'content.json').write_text(json.dumps(content))
    (d / 'meta.json').write_text(json.dumps({'NP': 4, 'KEYMAP': {}}))
    desc = ('This 4-page printable helps kindergarten students trace and copy familiar Thanksgiving words. '
            'The worksheet can be used for independent practice or with a teacher in a small group. '
            'Use it during morning work or send it home for extra handwriting practice.')
    title = 'Thanksgiving Handwriting Practice for Kindergarten'
    (d / 'listing.md').write_text(f'# {title}\n\n**Title**\n{title}\n\n**Description**\n{desc}\n')
    result = listing.compile_listing(d)
    assert (result['title'], result['description']) == (title, desc)
