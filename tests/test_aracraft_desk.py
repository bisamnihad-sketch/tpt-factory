import copy
import json

import _support  # noqa: F401
from PIL import Image
from oakwonder import brand_profile as BP, bundles, marketing_coral, mqa, thumbs


def test_aracraft_bundle_carries_the_same_two_sheet_desk(tmp_path, monkeypatch):
    brand = tmp_path / 'brand.json'
    BP.write(brand, {'store_name': 'AraCraft Co', 'signature': {'template': 'band-top',
        'prefs': 'aracraft-natural-desk-v1', 'page': {'thumb_scale': 1.228, 'desk': 'desk-empty'}}})
    monkeypatch.setenv('OAK_BRAND', str(brand))
    monkeypatch.setenv('OW_ONLY', 'cover,thumb-4')
    (tmp_path / 'hi').mkdir()
    picks = {}
    for member in range(1, 5):
        for page in (4, 5, 6):
            name = f'm{member}-p{page}.png'
            Image.new('RGB', (102, 132), 'white').save(tmp_path / 'hi' / name)
            picks[f'm{member}:{page}'] = name
    members = [{'kinds': {'writing'}, 'sel': {'act': 4, 'act2': 5, 'key': 6}} for _ in range(4)]
    spec = json.loads(bundles.render_marketing(tmp_path, members, picks, ['K'], 'Fall', 80, 36, 'autumn').read_text())
    assert all(len(set(a['pages'])) == 2 and a['scene'] == '@bank/desk-empty/hero' for a in spec['assets'])
    qa = json.loads((tmp_path / 'marketing/_qa.json').read_text())
    assert len(qa['cover']['panels'][0]['printed']) == len(qa['thumb-4']['panels'][0]['printed']) == 2


def test_marketing_qa_reads_solid_footer_from_rendered_brand(monkeypatch):
    monkeypatch.setattr(mqa, 'REC', {'footer': 'solid', 'footer_bg': '#2E2338'})
    image = Image.new('RGB', (1600, 1600), '#2E2338')
    checks = {name: ok for name, ok, _ in mqa.signature_checks(image, {'template': 'band-top'})}
    assert checks.get('footer (solid)') is True


def test_aracraft_desk_uses_two_real_pages_and_leaves_other_brands_alone(tmp_path, monkeypatch):
    sig = {'template': 'band-top', 'prefs': 'aracraft-natural-desk-v1',
           'page': {'thumb_scale': 1.228}, 'colors': {'primary': '#69408E', 'accent': '#FFBF69'}}
    brand = tmp_path / 'brand.json'
    monkeypatch.setenv('OAK_BRAND', str(brand))
    monkeypatch.setenv('OW_ONLY', 'cover,thumb-2')
    (tmp_path / 'hi').mkdir()
    for n in range(1, 15):
        Image.new('RGB', (102, 132), (230, 240, 250)).save(tmp_path / f'hi/p-{n:02}.png')
    (tmp_path / 'content.json').write_text(json.dumps({'term': 'writing', 'grade': 'K',
        'activities': [{'type': 'trace_words', 'kind': 'writing'}] * 11}))
    (tmp_path / 'meta.json').write_text(json.dumps({'NP': 14, 'slug': 'test',
        'TOC': [[n, str(n)] for n in range(4, 15)], 'KEYMAP': {}}))
    BP.write(brand, {'store_name': 'Other Store', 'signature': copy.deepcopy(sig)})
    other = thumbs.derive(tmp_path, 'autumn')
    assert len(other['assets'][0]['pages']) == 1
    assert other['assets'][0]['scene'] == '@bank/hero'
    BP.write(brand, {'store_name': 'AraCraft Co', 'signature': sig})
    spec = thumbs.derive(tmp_path, 'autumn')
    cover = ['hi/p-04.png', 'hi/p-08.png']
    assert spec['assets'][0]['pages'] == cover
    flat = [p for a in spec['assets'] for p in a['pages']]
    assert len(flat) == len(set(flat))
    assert all(a['scene'] == '@bank/desk-empty/hero' for a in spec['assets'])
    sp = tmp_path / 'spec.json'
    sp.write_text(json.dumps(spec))
    out = tmp_path / 'marketing'
    marketing_coral.render(sp, out)
    report = json.loads((out / '_qa.json').read_text())
    assert report['cover-page']['pages'] == cover
    assert report['brand']['header'] == '#69408E'
    for name in ('cover', 'thumb-2'):
        boxes = report[name]['panels'][0]['printed']
        assert len(boxes) == 2 and boxes[0][0] + boxes[0][2] < boxes[1][0]
        assert boxes[0][1] != boxes[1][1] and report[name]['hand'] == 'off'
