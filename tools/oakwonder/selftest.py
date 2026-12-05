"""Offline self-test: builds a small TEST packet + marketing set from placeholder images
(stamped TEST) into _test_output/. Makes no network calls and spends nothing.

  tools/ow selftest
"""
from __future__ import annotations
import json, math, shutil
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from .common import ROOT, test_stamp, font_path, pdf_pages_to_png, MATS
from . import lineart, packet, marketing, qa

OUT = ROOT / "_test_output"

def fake_lineart(name, shape, path):
    im = Image.new("RGB", (800, 800), "white"); d = ImageDraw.Draw(im); w = 14
    if shape == "circle": d.ellipse((120, 120, 680, 680), outline="black", width=w); d.line((120, 400, 680, 400), fill="black", width=w)
    elif shape == "star":
        pts = [(400 + 300 * math.cos(math.radians(-90 + i * 36)) * (1 if i % 2 == 0 else .45), 420 + 300 * math.sin(math.radians(-90 + i * 36)) * (1 if i % 2 == 0 else .45)) for i in range(10)]
        d.polygon(pts, outline="black", width=w)
    elif shape == "house": d.rectangle((180, 360, 620, 700), outline="black", width=w); d.polygon([(140, 380), (400, 120), (660, 380)], outline="black", width=w); d.rectangle((350, 520, 450, 700), outline="black", width=w)
    else: d.rounded_rectangle((150, 200, 650, 650), 60, outline="black", width=w); d.ellipse((300, 330, 500, 530), outline="black", width=w)
    f = ImageFont.truetype(str(font_path("anton")), 60); d.text((260, 720), "TEST ART", fill="black", font=f)
    im.save(path)

def fake_scene(path, mat="mint", angle=4):
    W, H = 1200, 1600; im = Image.new("RGB", (W, H), (196, 150, 98)); d = ImageDraw.Draw(im)
    for y in range(0, H, 22): d.line((0, y, W, y + 8), fill=(184, 138, 88), width=3)
    def rect(cx, cy, w, h, a, fill):
        c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
        d.polygon([(cx + x * c - y * s, cy + x * s + y * c) for x, y in ((-w/2, -h/2), (w/2, -h/2), (w/2, h/2), (-w/2, h/2))], fill=fill)
    rect(560, 760, 900, 1150, angle, MATS[mat]); rect(560, 760, 820, 1061, angle, (250, 250, 248))
    d.rounded_rectangle((1030, 300, 1060, 700), 12, fill=(214, 40, 40))
    im = test_stamp(im.crop((0, 0, W, H)), "TEST SCENE").convert("RGB"); im.save(path, quality=92)

def main():
    if OUT.exists(): shutil.rmtree(OUT)
    b = OUT / "test-packet"; (b / "art/raw").mkdir(parents=True); (b / "art/clean").mkdir(parents=True); (b / "scenes").mkdir()
    for n, sh in [("apple", "circle"), ("star", "star"), ("house", "house"), ("box", "box")]:
        fake_lineart(n, sh, b / f"art/raw/{n}.png"); lineart.clean(b / f"art/raw/{n}.png", b / f"art/clean/{n}.png", thicken=3)
    regs = lineart.regions(b / "art/clean/house.png")[:3]
    content = {"slug": "test-packet", "title": "TEST Packet", "grade": "PreK", "grades": ["PreK"], "theme": "test", "activity_pages": 8, "art_dir": "art/clean",
      "decor_art": ["apple", "star", "house"], "activities": [
        {"type": "trace_numbers", "title": "Trace the Numbers", "instr": "Count the dots. Trace the number.", "skill": "numbers 1–10", "params": {"numbers": list(range(1, 11))}},
        {"type": "count_and_circle", "title": "Count and Circle", "instr": "Count. Circle the number.", "skill": "counting 1–5", "params": {"items": [{"art": "apple", "count": 3, "choices": [2, 3, 4]}, {"art": "star", "count": 5, "choices": [5, 3, 1]}, {"art": "box", "count": 1, "choices": [2, 1, 4]}, {"art": "house", "count": 4, "choices": [3, 5, 4]}]}},
        {"type": "count_and_write", "title": "Count and Write", "instr": "Count. Write how many.", "skill": "counting to 10", "params": {"items": [{"art": "apple", "count": 2}, {"art": "star", "count": 6}, {"art": "box", "count": 4}, {"art": "house", "count": 3}, {"art": "apple", "count": 7}, {"art": "star", "count": 5}]}},
        {"type": "match_same", "title": "Find the Match", "instr": "Draw a line to the same picture.", "skill": "visual matching", "params": {"art": ["apple", "star", "house", "box"]}},
        {"type": "maze", "title": "Help Find Home", "instr": "Draw a path to the house.", "skill": "fine motor", "params": {"start_art": "star", "end_art": "house", "seed": 3}},
        {"type": "color_by_code", "title": "Color by Number", "instr": "Use the code to color.", "skill": "number recognition", "params": {"art": "house", "code": {"1": ["red", "#E03A2F"], "2": ["yellow", "#F6D23A"], "3": ["green", "#4CAF50"]}, "regions": [[x, y, str(i + 1)] for i, (x, y, _) in enumerate(regs)]}},
        {"type": "sequence_123", "title": "First, Next, Last", "instr": "Write 1, 2, 3 to show the order.", "skill": "sequencing", "params": {"rows": [[["box", 2], ["apple", 1], ["star", 3]], [["house", 3], ["star", 1], ["box", 2]], [["apple", 1], ["house", 2], ["star", 3]]]}},
        {"type": "trace_words", "title": "Trace the Words", "instr": "Trace each word.", "skill": "pre-writing", "params": {"words": [{"word": "apple", "art": "apple"}, {"word": "star", "art": "star"}, {"word": "house", "art": "house"}, {"word": "box", "art": "box"}]}}]}
    (b / "content.json").write_text(json.dumps(content, indent=1))
    meta = packet.build(b / "content.json", b, gate=False)
    hi = pdf_pages_to_png(Path(meta["pdf"]), b / "hi", 150)
    samp = pdf_pages_to_png(b / "samples.pdf", b / "hi", 150, "sample") if (b / "samples.pdf").exists() else []
    for i, (m, ang) in enumerate([("mint", 4), ("blue", -3), ("lavender", 2), ("mint", -4)]): fake_scene(b / f"scenes/s{i}.jpg", m, ang)
    rel = lambda p: str(p.relative_to(b))
    P = lambda s, pg, z=1.0: {"scene": f"scenes/s{s}.jpg", "pages": [rel(pg)], "zoom": z}
    spec = {"pages": meta["NP"], "grade": "PREK", "out_dir": "marketing", "thumbs": [
        {"title": "TEST PACKET PREK", "strip": "NO PREP TEST PACKET", "panels": [P(0, hi[3], 1.25), P(1, hi[4]), P(2, hi[5])]},
        {"title": "WHAT'S INCLUDED", "strip": "MATH • LITERACY • ANSWER KEYS", "panels": [P(1, hi[1], 1.25), P(2, hi[6]), P(3, hi[7])]},
        {"title": "LOOK INSIDE", "strip": "TEST PACKET NO PREP", "panels": [P(2, hi[8], 1.25), P(3, hi[9]), P(0, hi[10])]},
        {"title": "TEST THEME", "strip": f"{meta['NP']} PRINT & GO PAGES", "panels": [P(3, samp[0] if samp else hi[8], 1.25), P(0, hi[3]), P(1, hi[4])]}],
        "cover": {"title": "TEST PACKET", "strip": "NO PREP PREK PACKET", "panel": P(0, hi[3], 1.0)}}
    (b / "marketing.json").write_text(json.dumps(spec, indent=1))
    marketing.build(b / "marketing.json")
    meta = packet.build(b / "content.json", b, b / "marketing/cover.png", gate=False)      # rebuild with the cover on page 1
    pdf_pages_to_png(Path(meta["pdf"]), b / "previews", 80)
    (b / "listing.md").write_text("# TEST Packet | PreK No Prep\n\nTEST listing text. Print and go pages with answer keys.\n\nTags: test\n")
    print("\nQA:"); rc = qa.run(b); print("\nTEST OUTPUT ->", b); return rc

if __name__ == "__main__": raise SystemExit(main())
