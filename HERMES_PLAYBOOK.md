# HERMES PLAYBOOK — building a complete TpT package for the active brand profile

## HARD RULE (owner, 2026-11-04): live-system safety
- NEVER restart, stop or reload the tpt-control-center service (it kills running builds). Only the owner does that.
- NEVER edit tools/, control-center/, shared/, stages/, brand-vault/ or HERMES_PLAYBOOK.md during a build, or at any time without the owner's explicit approval. Code changes go through git in /opt/tpt/TPT and are committed.
- A build writes ONLY inside its own build/product folder (and its orders/ files). If a tool is broken, stop and report it in failed.json; do not patch it.


Read this whole file before every product. It is the single source of truth; where any
stage `CONTEXT.md`, `brand-vault/` file or `tools/README.md` disagrees, **this file wins**.
Run every command from the project folder (`/Users/mugeutsu/Documents/MY Business/TPT`).
`tools/ow <module>` runs the build kit in `tools/oakwonder/` with the project Python 3.15 venv (`tools/py`).

The job ends at step 10 with a folder for Yassine to review. **Never upload, publish, list,
price or post anything on TpT or anywhere else** - the only exception is section 11 after Yassine
approves: fill the TpT form (default price $5.99) and save it as a private inactive draft (Submit with Make Listing Active verified unticked).

---

## HARD RULES (check them at every step)

1. **Page count:** 20 activity pages by default, or exactly the number Yassine asks for.
2. **Answer keys:** every activity page gets its OWN answer-key page that is a copy of the real
   page with the answers filled in (red marks). No summary answer lists, no "answers vary" pages
   unless it is a free drawing page. Coloring pages: the key is actually colored in.
   (`oakwonder.packet` does this structurally: the key is the same page re-rendered with `key=True`.)
3. **Pages:** black and white, US Letter only (never A4), font Andika, and
   `© <store_name from the active brand profile>` + the page number on EVERY page.
4. **Art:** every picture comes from the image model `gemini-nano-banana-2.1`
   (`oakwonder.art`). Never draw clipart/illustrations in code (lines, boxes, dots, tracing
   guides and text are layout, not art).
5. **Never mention AI** anywhere: PDF, listing, tags, file names shown to buyers, image text.
6. **Banned content:** religious (incl. religious holidays' religious side), alcohol, adult,
   weapons/violence, LGBTQ/pride, trademarks/brands/characters, crafts and cut-and-paste
   (no scissors, no glue), digital-only products (Boom, Easel, Google Slides, editable, etc.).
7. **Never invent demand numbers** (reviews, results, sales, ratings). If you cannot read a
   number, write "not read" and the term stays unrated.
8. **Marketing style = the account's brand, never a house style.** Read
   `<workspace>/brand/brand.json` (via `oakwonder.brand_profile.active()`): header = `coral_header`,
   subtitle pill = `subtitle_bg`, subtitle text = `subtitle_text`, ink = `coral_ink`, and the footer
   name = `store_name`. There is no default palette and no default name. Never hardcode a colour or
   the studio's name into a tenant asset, and never export `OAK_BRAND` for a build: the workspace
   brand wins. Full spec: section 7.
9. **Cover (thumbnail 1 on TpT):** clear title, the grade, "NO PREP". **Every thumbnail
   shows only real pages from this product** (warped onto desk photos), never mock pages.
11. **The title must match the contents.** Every thing a title, thumbnail or listing title
    promises must be what most of the packet is: a "Word Search Packet" must be mostly
    (>= 50%) word searches; naming two things ("Math & Literacy") needs >= 30% each. If not,
    rename it or rebalance the activities. `tools/ow mqa` and `tools/ow qa` fail otherwise.
    **This includes the search term the order asked for,** not just the title: a term like
    "november writing activities" enforces the writing rule even if the word is dropped from the title.
    **Subject focus & exclusivity (owner, Nov 2026 - HARD):** if the term or title names ONE
    subject area, the packet is 100% dedicated to that subject area — never a mixed sampler:
    - **ELA / Reading / Comprehension / Phonics / Writing** (without "math"): **0 math pages allowed**
      (`tools/ow mqa` and `tools/ow qa` fail if any math/counting page is in an ELA packet).
      - **"Writing"** term/title: >= 50% (ideally 75–85%) writing pages (`kind: "writing"`, using
        `trace_words`, `trace_and_copy_words`, `trace_sentences`, `label_picture`, `sentence_starter`,
        `list_writing`), and the remaining pages stay in ELA/literacy.
      - **"Reading" / "Comprehension"** term/title: >= 50% (ideally 75–85%) reading & comprehension
        pages (`kind: "reading"` or `"comprehension"`, using `reading_comprehension`,
        `read_and_match`, `fill_in_the_blank`, `sequence_123` story order), and the rest ELA/literacy.
    - **Math / Counting / Addition / Subtraction** (without "ELA/literacy/reading/writing"):
      **0 ELA/literacy/writing pages allowed** — every page must be math.
    - The 50/50 math/literacy mix applies ONLY to general/seasonal terms that name no single
      subject (e.g. "november activities kindergarten", "veterans day activities").
    Counts and exclusivity are enforced by `title_rule` in `oakwonder/mqa.py`.
12b. **Two regenerations per asset, then stop.** If a scene or illustration fails its check twice, keep the
    best variant, record the deviation in the run summary, and move on. The build has a hard
    tool-call budget (150); a retry loop that eats it ships nothing. Fix the prompt template for the
    next build instead.
12. **No PDF without the page check (step 5b), no listing without the marketing check (7b).**
    Both are hard gates enforced by code; there is no flag to skip them.
10. No grid-collage thumbnails, no fanned three-sheet photos, no crayon boxes, no tape, no logos.
13. **TpT default price is $5.99** (approved by Yassine) unless he approves another.
    **TpT upload = save a PRIVATE DRAFT only.** Final step: read the real on/off state of
    "Make Listing Active" (aria-checked); ONLY if verified unticked, click Submit once (that saves an
    inactive draft). If it can't be verified unticked, STOP without submitting. Never submit an active
    listing; never click Publish/Post; making it live is Yassine's job. Never change the copyright attestation. Tax Code is ALWAYS
    'Digital Images - Streaming / Electronic Download' (Yassine's rule). Only
    Yassine's own signed-in Chrome (browser-harness over CDP); no stealth browsers, CAPTCHA solvers,
    cookie reading or other bypasses. If TpT shows a sign-in, captcha or verification, STOP and tell him.

---

## 0. Inputs

Ask Yassine for (or read from his message):

| Input | Default |
|---|---|
| Search term / theme | required |
| Grade(s) | required (PreK, K, 1st, 2nd …) |
| Activity page count | 20 |
| Mix | about half math and half literacy **only when the term is general/seasonal**; if the term names ONE subject (writing, math, phonics, reading …) that subject takes >= 75% of the pages (writing: at least half, ideally 15-16 of 20) |

Create the work folder: `build/<slug>/` (slug = lowercase-hyphens, e.g. `thanksgiving-prek-2`).

## 1. Research (stage 01)

1. Pull TpT search-bar autocomplete for the seed words:
   `tools/ow research pull "<seed>" "<seed 2>"`
   It marks hard-rule terms as BLOCKED and shows earlier verdicts from `shared/seen_terms.json`.
2. For each candidate term, open the TpT search results in a browser (Hermes browser tool or
   Yassine) and READ: total results, review counts of the top 10, median price, release dates of
   the top 3, and how many of the newest ~30 reviews on the top 3 are from the last 60 days.
3. Record the verdict:
   `tools/ow research verdict "<term>" --recent N --median N --max N --total N`

| Check | GO | WATCH | NO-GO |
|---|---|---|---|
| Recent reviews (newest ~30 on top 3, last 60 days) | 4+ | 2–3 | 0–1 |
| Median reviews, top 10 | ≤ 60 | 61–150 | > 150 |
| Max reviews, top 10 | ≤ 800 | > 800 | – |
| Total results | ≤ 15,000 | > 15,000 | – |

GO only if every check is GO; any NO-GO check = NO-GO; otherwise WATCH.
A NO-GO from competition (median > 150, very high max reviews, saturated results, few recent
reviews) is a WARNING, not a ban: keep the term, label it "NO-GO · high competition", and build
it if Yassine orders it. Only hard-rule topics (religious, alcohol, adult, weapons/violence,
LGBTQ/pride, trademarks, crafts/cut-and-paste, digital-only) are BLOCKED and never built.
Report up to 15 ideas (GO/WATCH first, NO-GO competition terms labelled) with the numbers you
read. Never estimate a number.
Write the result to `stages/01-niche-research/output/<slug>-research.md` and stop for Yassine
to pick a term unless he already gave one.

## 2. Activity plan (stage 02)

**APPROVED BLUEPRINT (Nov 2026).** New orders are planned on the dashboard before they build: a
competitor scan of the term (`tools/ow competitors`) and three skill-distinct blueprints
(`tools/ow blueprints`), of which the seller chose one. When the prompt contains `APPROVED PLAN`,
skip the planning below: build exactly those activities, in that order, with those page types,
titles, skills and pictures. You still write every param, direction and answer, and you may change
a title or picture ONLY when `content_check` or the grade review rejects it (say which in the
summary). `content_check` also fails a page whose title, or whose type + picture, already ships in
ANY account's catalogue for the same grade (`tools/ow corpus repeats`).

1. Read `shared/activity_log.json` (every activity already sold, by grade) and run
   `python3 scripts/activity_variety_audit.py` (current corpus: distinct types, repeat pages,
   and the first three activities each same-grade packet already opens with).
2. Plan exactly N activities (default 20). Do not repeat the same skill + activity type for an
   overlapping grade band; vary types. **Subject focus (hard):** pick the mix from the term - a
   WRITING term is >= 50% (ideally 75–85%) writing pages (`kind: "writing"`); a MATH term mostly
   math; PHONICS/READING mostly literacy; only a general/seasonal term ("november activities
   kindergarten") runs the about-half-math, have-literacy/readiness PreK–1st mix.
3. **Activity variety is a hard gate, not a preference** (`tools/ow variety`, enforced inside
   `tools/ow content_check`, so `autobuild` exits 2 on a breach). Every new packet must:
   - use no activity type more than **2** times, and at least **6** distinct types when it has
     **10+ pages** (5 for 8–9 pages, 4 for 6–7);
   - use **at most 2 `custom_svg`** pages — custom pages share one skeleton with new labels, so
     six of them are one activity, and the gate counts them as one type;
   - open with a sequence **no same-grade packet on disk already uses**. The corpus already has
     `trace_numbers -> count_and_circle -> count_and_write` twice and
     `count_and_circle -> count_and_write -> trace_numbers` once, so a fifth fall-themed K packet
     must not open with any of those. Pick a different opener from the menu in the prompt and
     vary pages 1–3 first: a buyer judges the packet from page one.
   Fix a variety failure by choosing unused mechanics in `content.json`. Do NOT add renderers or
   patch `tools/` to make a packet look different.
4. Every activity must have a checkable answer (or be a coloring page with a colored key).
   Nothing that needs cutting, gluing, or a computer.
5. Available layout types in `oakwonder.packet`: `trace_numbers`, `count_and_circle`,
   `count_and_write`, `ten_frames`, `addition_pictures`, `subtraction_crossout`,
   `number_line_jumps`, `number_bonds`, `compare_quantities`, `missing_numbers`,
   `pattern_ab`, `category_sort`, `word_search`, `match_same`, `color_by_code`,
   `sequence_123`, `trace_words`, `trace_and_copy_words`, `trace_sentences`,
   `label_picture`, `sentence_starter`, `list_writing`, `reading_comprehension`,
   `read_and_match`, `fill_in_the_blank`, `letter_sound_write` (picture + write the
   first/last letter, rest of the word printed), `syllable_clap` (picture + word +
   write the number of claps), and `custom_svg` (last resort only; `maze` is retired
   for new builds). **Always use a built-in type over `custom_svg` (hard):**
   **New page types (Nov 2026, `oakwonder/activities_extra.py`; params are in each function's docstring,
   `content_check` refuses a bad plan with the reason):**
   - PreK: `trace_shapes` (dotted shapes to trace), `bigger_smaller` (circle the bigger/smaller one),
     `dot_to_dot` (1-10 or up to 20, vector outline: star, heart, house, fish, apple, leaf, boat, tree,
     kite, pumpkin), `find_and_color` (find every target in a grid + circle how many),
     `order_by_size` (line from each picture to small / middle / big).
   - K: `picture_graph` (count a scene, color one box per picture), `shape_hunt` (2D and 3D shapes,
     circle the matches), `beginning_sound` (circle the pictures that start with the letter; the word
     decides the answer and is not printed), `position_words` (above / below / beside).
   - 1st: `clock_time` (hour and half hour; mode read or draw), `tens_ones` (base-ten blocks),
     `measure_length` (cubes under a picture), `digraph_sort` (write words under sh / ch / th...).
   - 2nd: `count_money` (q d n p, up to 100¢), `arrays` (rows x cols + repeated addition),
     `read_bar_graph` (four questions built from the data), `compound_words`.
   Prefer these over the long-used types when they fit the term: they are what keeps a new packet
   from repeating the catalogue.
   the 27 built-ins are pre-fitted to the page and their keys are derived from the same render, so
   they never have margin, text-collision or key-drift bugs. Run `tools/ow content_check build/<slug>/content.json`
   right after writing `content.json` to verify 0 errors before calling `tools/ow grade`.
6. Write `build/<slug>/brief.json` (term, grades, theme, activity_pages, planned activities)
   and the spec to `stages/02-product-spec/output/<slug>-spec.md`.

## 2b. Rebuilds (`rebuild_of` / `output_slug`) — Targeted Page Rebuild (NEVER from scratch unless asked)

When `orders/<id>.json` carries `rebuild_of` and `output_slug`, you are repairing or updating an existing product into `build/<output_slug>/` -> `products/<output_slug>/`:

1. **Clone the existing build first (never start an empty folder):**
   `tools/ow rebuild_prep <rebuild_of> <output_slug> --order <id>`
   This copies `content.json`, `art/clean/`, `qa/pages.json` (including all existing SHA-verified vision verdicts), `qa/marketing.json`, `hi/`, `marketing/`, and `listing.md` into `build/<output_slug>/`, and writes `build/<output_slug>/rebuild_plan.json` listing:
   - `corrupted_pdf_pages`: pages that failed auto or vision checks in `qa/pages.json`
   - `grade_offenders`: activities flagged in `qa/grade.json`
   - `title_rule_issues` & `non_writing_activities`: if a subject claim (e.g. "writing") fails `title_rule`
   - `corrupted_marketing`: any failed cover/thumbnail in `qa/marketing.json`
   - `intact_activities`: passing activities to keep untouched
2. **Default = Targeted Page Rebuild:** Unless the order `notes` explicitly ask for a `"FULL REBUILD from scratch"`, **keep all passing activities, existing `art/clean/*.png` clipart, and unchanged page verdicts untouched**.
3. **Modify only the broken or requested pages:**
   - Edit only the specific entries in `build/<output_slug>/content.json` that appear in `corrupted_pdf_pages`, `grade_offenders`, `title_rule_issues`, or the order `notes` (e.g. `"Pages to rebuild: p6, p9"`).
   - Generate clipart (`tools/ow art build/<output_slug>/art_plan.json --only <name>`) ONLY for new or broken illustrations needed by the changed pages.
4. **Re-render PDF & check ONLY changed pages:**
   - Run `tools/ow packet build/<output_slug>/content.json --out build/<output_slug> --cover build/<output_slug>/marketing/cover-page.png --order <id>`.
   - `oakwonder.pagecheck` automatically preserves the existing `vision` verdict for every page whose rendered PNG SHA-256 did not change. Only the modified pages (plus page 2 `What's Included` if an activity title/skill changed) will appear in `awaiting_vision`.
   - Look at and record `tools/ow pagecheck verdict` ONLY for those changed pages, then re-run `tools/ow packet` to assemble `<output_slug>-packet.pdf`.
   - Re-render `hi/p-*.png`. Only re-render marketing (`tools/ow thumbs build/<output_slug>`) if a page shown on a thumbnail changed, `corrupted_marketing` is non-empty, or `title_rule` changed the title.
   - Run `tools/ow grade build/<output_slug>` (if activities changed) and `tools/ow qa build/<output_slug>`, then copy to `products/<output_slug>/`. Never modify or overwrite `products/<rebuild_of>/`.

## 2c. Bundle Orders (`BUNDLE ORDER:` in order notes or `bundle_products` in order JSON)

When an order's `notes` start with `BUNDLE ORDER:` (it names a `bundle_slug` and the member
products), Hermes does NOT generate new activities or clipart from scratch - the packets already
exist. A bundle assembles finished products into one sellable set at **$0 image cost**:

1. Run the builder exactly as the order notes say:
   `tools/ow bundles build <bundle_slug> --products <slug1> <slug2> ... --title "<title>" --grade "<grade>" --price <price> --order <id>`
   It validates every member (products/<slug> or build/<slug>), collects real page renders from
   the member builds, renders the 5 coral marketing assets from the scene bank (autumn pack for
   fall/november/thanksgiving/pumpkin themes, otherwise neutral), merges the member packet PDFs
   behind a coral cover page into `<bundle_slug>-packet.pdf`, writes `<bundle_slug>-bundle.zip`
   (the individual PDFs) plus copies of them in `products/<bundle_slug>/packets/`, and writes
   `listing.md`, `listing.json`, `product.json`, `qa/pages.json` (aggregated from the members'
   own page checks) and `qa/marketing.json`. It also updates `orders/<id>.progress.json` and
   writes `orders/<id>.done.json` itself. A Bundle Order completes in under 1-2 minutes.
2. Visually inspect the 5 generated bundle marketing assets (`cover.png`, `thumb-1..4.png` at
   `products/<bundle_slug>/`): title/subtitle readable, real member pages flat in their sheets,
   nothing on the photo. Record `mqa` verdicts only if a check needs your eye:
   `tools/ow mqa verdict build/<bundle_slug> thumb-3 pass "what you saw"`.
3. Verify `products/<bundle_slug>/` contains the merged `<bundle_slug>-packet.pdf`,
   `<bundle_slug>-bundle.zip`, `cover.png`, `cover-page.png`, `thumb-1..4.png`, `listing.md`,
   `listing.json`, `product.json` and the `qa/` folder, then leave `orders/<id>.done.json` in
   place (the builder wrote it). Never upload or publish; bundling never invents new demand
   numbers and never mentions how it was made.

A bundle's title must still match its contents (rule 11): name ONE subject in a bundle title
only when every member packet is that subject; mixed members get a theme/grade title.

## 3. Content writing (stage 03) — written by Hermes itself

**Default: you (the Hermes agent) write all the content yourself**: every activity's title,
directions, items, answers and picture list, straight into `build/<slug>/content.json`
(shape: `shared/templates/content.example.json`) and `build/<slug>/art_plan.json` (shape:
`shared/templates/art_plan.example.json`). Follow the rules in `shared/prompts/content_writing.txt`.

*Optional (only if Yassine asks for it in the order notes):* draft with the Gemini text model
`tools/ow text content build/<slug>/brief.json > build/<slug>/content.draft.json`
(model id `oak_wonder.text_model` in `tools/config/brand.json`; `--dry-run` shows the prompt).

Pictures are NOT written by you: they always come from nano-banana via `tools/lib/generate.py`
(`tools/ow art`, step 4).

1. **Check every answer yourself** (count the pictures, solve every sum, read every word). The key must be right.
2. `tools/ow content_check build/<slug>/content.json` → 0 errors. It now runs the variety gate
   (`tools/ow variety`: per-type cap, distinct-type floor, custom_svg cap, opening-page clash),
   so fix any variety error here too. `tools/ow activity_log check` only reports exact-title /
   skill+type repeats against packets recorded in the log; it is a report, not the gate.
3. **Grade fit is your judgement, written down (HARD).** Every activity carries `skill`, `standard`
   (e.g. K.CC.A.3) and `why_this_level` - one sentence on what makes this page right for THIS grade and
   not the one above or below. Then run `tools/ow grade build/<slug>` **right after writing
   `content.json`, BEFORE rendering the PDF** (it no longer needs `meta.json`): the deterministic
   `check_limits` pass flags obvious violations (PreK sentence reading, counts past the grade's max,
   K sentence copying) and the cold teacher review answers keep / adjust / relabel per page, so any
   grade-difficulty fix happens before layout and pagecheck, not after 28 pages are rendered.
   `tools/ow qa` fails on a missing justification, a stale review, an "adjust", a `label_ok: false`,
   or a `check_limits` hit (then move the grade label, not the content). There is no numbers table:
   the point is that the reasoning is visible and reviewed.
   **Plan inside the bands the reviewer enforces (Nov 2026)** - `content_check` (`grade.check_bands`)
   now fails a new packet that breaks them, so the first draft passes instead of costing a rewrite and
   a re-review:
   - PreK: every answer is circled, traced, colored or matched. Use count_and_circle, trace_numbers,
     pattern_ab, color_by_code, match_same, category_sort, trace_words. Do NOT use count_and_write,
     missing_numbers, number_bonds, number_line_jumps, compare_quantities, addition_pictures,
     subtraction_crossout, trace_and_copy_words or letter_sound_write.
   - K: numbers to 10 (counts, totals, number-line max). Color-by-number uses numerals 1-5. A word
     search has at most 8 words of 6 letters or fewer, grid at most 8.
   For a rebuild these are warnings, not errors (a few sold packets predate them).

## 3b. Fast Path: Single-Command Autobuild (Steps 3b -> 10)

Once `build/<slug>/content.json` and `build/<slug>/art_plan.json` are written, run:
`tools/ow autobuild build/<slug> --order <id>`

`autobuild` executes Steps 3b through 10 in one pass without turn-by-turn LLM overhead:
1. `content_check` (renders the variety gate — per-type cap, distinct-type floor, custom_svg cap,
   opening-page clash) + `activity_log check` (report only) + `grade` review (exits 2 if any
   activity needs adjustment).
2. `art` generation (with 35% cross-build cache reuse + 2-lane pacer).
3. `packet` draft render + automated page checks + **parallel** contact-sheet vision QA (`qa/sheets/*.png`) + final PDF assembly + `hi/` renders.
4. `thumbs` scene-bank render + `mqa` automated checks + **parallel** marketing vision QA + `swap_page1.py` in-place cover splice.
5. `listing.md` + `listing.json` compilation, final `tools/ow qa`, and delivery copy to `products/<slug>/`.

If `tools/ow autobuild` exits 0 (`AUTOBUILD PASS`), proceed straight to writing `orders/<id>.done.json`. If it exits non-zero, fix only the specific flagged activity or asset it printed and re-run `tools/ow autobuild build/<slug> --order <id>`.

**Re-runs are cheap now (Nov 2026) - re-run instead of checking by hand.** A re-run only redoes what its
inputs changed: unchanged pages keep their vision verdicts, the checked draft is copied as the final
PDF instead of rendered twice, the marketing set is kept (with its verdicts) when its pages, scenes,
brand and render code are unchanged, and the grade review is kept when the edit does not change what
the reviewer is shown (e.g. moving a color-by-number label or art coordinates). An unchanged re-run
takes under a minute. The draft cover on page 1 is not vision-checked any more: the real cover is,
after the splice. Do not hand-record a verdict for the draft cover.

## 4. Art (stage 04a) — nano-banana only

1. Dry run first: `tools/ow art build/<slug>/art_plan.json --dry-run`
2. Generate: `tools/ow art build/<slug>/art_plan.json`
   - Objects use `shared/prompts/clipart_object.txt`, scenes `clipart_scene.txt`:
     bold coloring-book style, thick black outlines, simple shapes, white fill, no shading,
     no text. Every image is logged to `build/<slug>/generation-log.jsonl`.
   - Raw images go to `art/raw/`; `oakwonder.lineart.clean` makes bold even lines, removes
     specks, crops, and makes the outside transparent → `art/clean/`.
3. Look at every cleaned picture. Regenerate (`--only <name>`, delete the old raw file first)
   if it has gray shading, text, broken outlines, extra objects, or a scary/odd face.
4. For `color_by_code`, find region seed points:
   `tools/py -c "import sys; sys.path.insert(0,'tools'); from oakwonder.lineart import regions; print(regions('build/<slug>/art/clean/<name>.png')[:12])"`
   **COLOR-BY-NUMBER KEY RULES (owner, Nov 2026 - HARD):**
   - The key colours must be the colours the REAL object has. A pumpkin is orange (body + all its
     ribs/sides), with a brown or green stem and a green leaf/vine only; never green sides, never blue/purple.
     An apple is red/green/yellow with a brown stem; a banana yellow; the sun yellow/orange; a carrot orange
     with a green top; a frog green; a snowman white with an orange nose. Small parts may differ, the body may not.
   - Give EVERY closed region of the picture a seed point + number (look at the `regions(...)` list: each big
     region needs one; background gaps between parts stay white only if they are outside the object).
     No unnumbered white area inside the object, no number without a colour, no colour that no region uses.
   - The colour word must match its swatch (`"orange"` -> an orange hex).
   - Check before the packet: `tools/py -m oakwonder.colorsense '<params json>' build/<slug>/_colored_<art>.png`
     must print `ok`; the page check (5b) runs the same test ("color key matches the real object") and the
     key check ("coloring key fully colored") on every color_by_code page.

## 5. Layout + PDF (stage 04b)

`tools/ow packet build/<slug>/content.json --out build/<slug> --order <id>`

This renders every page to `build/<slug>/qa/draft.pdf` + `qa/pages/p-NN.png` and runs the
page check (5b). **It does not write `<slug>-packet.pdf` until every page passes** (exit code 3
until then). Layout notes: word-search keys use translucent loops (`AW`), never strike-lines;
mazes are closed perfect mazes (`maze_grid` raises if a maze is open, has loops or no path);
count pages keep pictures >= 44 px and fill the box.

Page order (fixed): 1 cover · 2 What's Included (table: page, activity, skill, key page) ·
3 Thank You & Terms of Use (credits Andika + Caveat, OFL) · 4…(3+N) activities ·
Answer Keys divider · N key pages. For 20 activities = 44 pages.
Every page: Name/Date line, 38 px bold title, 24 px bold directions, footer
`© <store_name from the active brand profile>` centered + page number right.
Then render page images (needed for marketing and review):
`tools/py -c "import sys;sys.path.insert(0,'tools');from pathlib import Path;from oakwonder.common import pdf_pages_to_png as r;b=Path('build/<slug>');r(b/'<slug>-packet.pdf',b/'hi',150);(b/'samples.pdf').exists() and r(b/'samples.pdf',b/'hi',150,'sample')"`

## 5b. Page check (HARD, never skipped) — before the PDF is assembled

1. Automated (done by `packet`): © line + page number, images open, ink inside 0.25 in margins,
   not near-empty, no text collisions; on key pages: the key is a copy of its activity, it has
   answers, answers do not hide printed text, coloring keys are fully colored.
2. Vision: **look at the 2x2 contact sheets in `build/<slug>/qa/sheets/`** (`front.png` = pages 1-3 +
   divider, `pair-01.png`.. = two activity+key pairs per sheet): each sheet holds 4 page renders under
   a bold label banner, so one `vision_analyze` call covers 4 pages instead of 1 — a 28-page packet is
   ~4 calls, not 28. Zoom into the individual `qa/pages/p-NN.png` only when a page looks questionable
   on the sheet (`tools/ow pagecheck show build/<slug>` lists them with what to look for; put the key
   next to its activity). Then record ALL verdicts in one batch, saying what you saw (>= 12 chars):
   `tools/ow pagecheck verdict build/<slug> --file build/<slug>/qa/verdicts.json`
   (`{"7": ["pass", "..."], ...}`). A verdict is tied to the image hash: if the page changes, it must
   be looked at again.
3. Fix any fail, then run step 5 again. Only when `qa/pages.json` says `pass` is the PDF written.
   The progress bar shows these as "check" pages (c1..cN).

## 6. Answer keys

Built in step 5 automatically: one key per activity, same page + red answers + ANSWER KEY tag.
Coloring keys are flat-filled with color. Open every key page next to its activity page and
confirm the answers are correct and in the right place. If wrong, fix `content.json` and rebuild.

## 7. Marketing (stage 07) - CORAL style (default)

Set = 5 square assets, 1600x1600 (+ `-820` previews) and `cover-page.png` (portrait 1632x2112, PDF page 1 AND delivered as the portrait cover).
STORE SIGNATURE (owner 2026-11-04, revised 2026-11-16): if the store's brand file has a `"signature"` block (set by the owner in Admin -> Branding), `marketing_coral` renders that store's own layout template, palette, title + badge fonts, band heights, badge and footer style automatically - write the same marketing-coral.json spec (title `A|B`, sub, scene, pages, hand) and never hand-pick colours or layouts. Never copy another seller's logo, text or artwork. mqa grades signature sets against that store's palette/footer/frame. THIS APPLIES TO OAK & WONDER STUDIO TOO: when `signature_owner` is true the studio renders its own saved signature, and the coral look is only the fallback used when no signature is saved. Never assume the studio is coral-locked; check the brand file.
Colours/fonts: Oak & Wonder Studio uses its saved signature when `signature_owner` is true; coral values below are only the fallback when no signature is saved. Any other store uses its brand file's `header_color`, `strip_color` (pill), `strip_text_color`, `ink_color` (footer/frame) and `heading_font` (`marketing_coral` reads the brand file even if `$OAK_BRAND` was dropped, as long as `OAK_ROOT` is the studio kit):

| asset | title (header) | subtitle (pill) | photo |
|---|---|---|---|
| cover | `<THEME>\|<SUBJECT>` (2 lines) | `NO PREP <GRADE> PACKET` | one real activity page on a sheet stack |
| thumb-1 | `WHAT'S INCLUDED` | `<N> <THEME> ACTIVITIES + ANSWER KEYS` | the What's Included table (page 2) + one real activity page on `@bank/two-a` (derived automatically by `tools/ow thumbs`) |
| thumb-2 | `LOOK INSIDE` | `<N> <SUBJECT> PAGES + ANSWER KEYS` | two real activity pages |
| thumb-3 | `ANSWER KEYS` | `A KEY FOR EVERY ACTIVITY` | one activity + its own key page |
| thumb-4 | `<SUBJECT> SKILLS` | 2-3 skills, e.g. `LETTERS • WORDS • SENTENCES` | two other activity pages (a colored sample if the packet has coloring) |

Titles must match the contents (hard rule). Never show a page twice in the same asset.

**COVER vs COVER-PAGE (owner, Nov 2026):** `cover.png` and the portrait `cover-page.png` (PDF page 1) show
the SAME interior page as the listing cover (handled automatically by `tools/ow thumbs` / `marketing_coral`). `tools/ow mqa` verifies they match. Answer keys stay at the END of the packet.

**CHILD'S HAND = DEFAULT on all 5 assets (Nov 2026).** Every scene shows a realistic hand of a 5-6 year old
(cream knit sweater cuff, pencil or crayon) so the set looks authentic. Rules (hard):
- The hand covers only a SMALL lower corner/side of one sheet - never the title/header/subtitle, never the activity
  title on the page, never the red answers on a key page (thumb-3: the hand goes on the activity page, not the key).
- Exactly 5 fingers, natural grip, short nails, no face, no arm beyond the cuff. Checked in the look verdict.
- Vary the pose per asset so the set never repeats (default plan):
  cover = bottom-right, pencil writing on a trace row · thumb-1 = left, index finger pointing at the left sheet ·
  thumb-2 = bottom-right, pencil writing on the right sheet · thumb-3 = bottom-left, orange crayon on the LEFT (activity) sheet ·
  thumb-4 = right, relaxed hand resting with a pencil.
- The hand and pencil are always ON TOP of the real page (masked from the photo and pasted back over the warped page,
  with a soft shadow on the page). No text on the photo, still. The arm and cuff run off the photo's edge into the
  footer BY DESIGN (the bank photos are shot that way): never fail an asset, re-zoom or re-render for "cuff cut by the
  footer". The thin outer frame is checked in pixels by `tools/ow mqa`; do not re-check it by eye. A pointing or
  resting hand with no pencil is an approved pose (bank slots two-a, two-d).

1. **Desk scenes come from the scene bank - not from the image model.**
   `tools/ow bank` lists the packs; a pack is five approved photos (`hero`, `two-a`..`two-d`) whose
   `meta.json` records the hand, the measured sheet corners and the paper's lightness.
   `tools/ow bank verify <pack>` must say OK. Pick the pack that matches the theme (`autumn`,
   `neutral`, ...); a themed pack with pumpkins or snowflakes on a mismatched product is wrong.
   Generate a new scene ONLY when no pack fits: make a five-scene batch with `tools/ow art`
   (`landscape: true`, hand templates from `shared/prompts/desk_scene_coral_hand_*.txt`), then bank it
   once - `tools/ow bank add <pack> <slot> <png> --template ... --hand`, `tools/ow bank calibrate <pack>`,
   `tools/ow bank verify <pack>` - and every later product reuses it. Never hand-set corners for a build.
2. **The five assets and their spec are generated, not written.** `tools/ow thumbs build/<slug> --pack <pack>`
   renders cover + thumb-1..4 and runs `mqa` in one go: cover = the first activity page, thumb-1 = the
   contents page + an activity, thumb-2 = two activities, thumb-3 = an activity + its own key,
   thumb-4 = the coloured sample + a literacy page. Every page comes from `meta.json` TOC/KEYMAP and
   every page exists, so a wrong page or a wrong page count is impossible. `--check` prints the spec
   without rendering; `--out <dir>` renders elsewhere. Read the spec it wrote before you accept it.
   **Always go through `tools/ow thumbs` (hard)** — it derives the spec, renders from the approved
   scene bank and runs `mqa` in one command. Do NOT hand-zoom or re-debug the child's hand on an
   already-verified `@bank/*` scene unless the `mqa` auto-checks fail; the bank scenes were verified
   once and every product reuses them as-is.
3. What step 2 renders (it calls `tools/ow marketing_coral` for you; run that directly only to re-render a
   spec you edited) -> `marketing/cover.png`, `thumb-1..4.png`, `*-820.png`, `cover-page.png`, `_qa.json`,
   `_coral.json`. The script warps each real page onto its sheet,
   lights it with the photo, crops the photo around the sheets (props never cut by the footer), and sets all text.
   Style (fixed in code, do not change per product):
   - Header: the brand `coral_header`, 470 px tall for a 2-line title, 410 px for 1 line; `coral_ink` 6 px line under it.
   - Title: `title_color` (white on dark headers), Fredoka Bold (700) at width 85 %, tracking -2 %, line height 0.92, all caps, auto-fit to the width (60 px margins).
   - Subtitle: `subtitle_text` Fredoka 700 caps inside a `subtitle_bg` rounded pill.
   - Photo: real pages on the desk, NOTHING drawn on it (no badges, labels, stickers, text).
   - Footer 120 px: left half white with `store_name` in `coral_ink`, right half `coral_ink` with `title_color`
     `<GRADE> • <N> PAGES`; thin ink line over the white half; 6 px ink frame around everything.
   - Font file: `tools/oakwonder/fonts/Fredoka-VariableFont_wdth,wght.ttf` (Google Fonts, OFL).
4. Check each asset at 820 px: title/subtitle readable, page flat and fully inside its sheet, text on pages sharp,
   no prop cut by the footer, nothing on the photo. If wrong, regenerate the scene or give corners.
   Zoom into the hand at full size too: no page lines showing through the hand, no blank-paper wedge or halo
   next to it (= the hand's shadow got into the mask -> `hand_exclude` or raise `hand_sat`), no gray dots, pencil tip intact
   (if the tip vanished, lower `hand_sat`).
5. **7b Marketing check (HARD):** `tools/ow mqa build/<slug>` (detects the coral style from `marketing/_qa.json`):
   1600x1600 size, coral header color, white/charcoal footer, charcoal frame, title + subtitle set, pages inside
   their sheets (no blank sheet edge), colored samples fully colored, title-matches-contents rule. The palette
   it grades against is the one recorded in `marketing/_qa.json` at render time, so it is correct for a seller
   store with or without `OAK_BRAND` set - rerun `marketing_coral` rather than exporting env vars to "fix" a colour
   FAIL. A scene without `.meta.json` reports the hand as `expected-unverified`: that is NOT a failure and is not a
   reason to regenerate the photo, it is confirmed by eye in the verdict below. Then record a
   verdict for each of cover, thumb-1..4:
   `tools/ow mqa verdict build/<slug> thumb-3 pass "title+pill readable, activity and its key flat, nothing on photo"`.
6. Rebuild the PDF with the coral cover page as page 1:
   `tools/ow packet build/<slug>/content.json --out build/<slug> --cover build/<slug>/marketing/cover-page.png --order <id>`
   Page 1 changed, so look at `qa/pages/p-01.png` and give it a new verdict, then run it again.
   **Better (7.6, owner Nov 2026): only page 1 changed -> swap it in place instead of re-running the
   whole packet:** `tools/py tools/scripts/swap_page1.py build/<slug> build/<slug>` — takes 2 seconds,
   keeps the verdicts for pages 2..N intact, and the PDF stays the checked draft.

Legacy teal set (`tools/ow marketing build/<slug>/marketing.json`, Anton, 1632x2112 cover + 1200 thumbs) only if Yassine asks for it.

## 8. Listing (stage 05)

Write `build/<slug>/listing.md` yourself following `shared/prompts/listing_writing.txt`
(optional Gemini draft: `tools/ow text listing build/<slug>/brief.json`). Check: title ≤ 80 chars, real page count,
every activity named, answer keys mentioned, 20 tags, no trademarks, no claims you cannot
prove, no mention of how it was made. Price: compare to the top-10 median you read in step 1.

## 9. QA (stage 06)

`tools/ow qa build/<slug>` must show no FAIL: page count, Letter size, ©+page number
on every page, N key pages that match their activities, banned words, AI words, marketing sizes,
`qa/pages.json` passed and matches the PDF exactly, `qa/marketing.json` passed and matches the
images, and the title rule.
Then the manual list: answers right, art matches words, thumbnails show only real pages,
thumbnail 1 has title + grade + NO PREP + character, no repeats from the activity log.

## 10. Stop for review

Copy the finished set to `products/<slug>/` (PDF, cover.png, cover-page.png (portrait 1632x2112), thumb-1..4.png (coral, 1600x1600), listing.md,
generation-log.jsonl, and the `qa/` folder with pages.json, marketing.json, pages/) and tell Yassine it is ready for review, with the QA output. **Do not
upload or publish** until he approves; then section 11 (fill the TpT form, save as private inactive draft). After he approves: `tools/ow activity_log record build/<slug>/content.json`.

## 11. Upload to TpT as draft (only after Yassine approves the product)

Same mechanism as the Amazon Merch draft upload (`~/.hermes/skills/amazon-merch-draft-upload`):
`browser-harness` attached over CDP to Yassine's everyday signed-in Chrome on port 9222
(remote debugging allowed at `chrome://inspect/#remote-debugging`). Never port 9223 (scan Chrome),
never a Playwright profile, never cookies.

1. **listing.json** - write `products/<slug>/listing.json` if missing, from `listing.md`, the What's
   Included page and `qa/pages.json` (real facts only): `title` (<= 80, matches contents, rule 11),
   `description` (benefit-led opening, WHAT'S INCLUDED list naming every activity, the real page count,
   answer keys, no prep, terms of use; never mention AI), `grades` (TpT labels, max 4, e.g.
   "Kindergarten", "1st Grade"), `subjects` (max 3), `tpt_tags` (TpT Theme/Audience tags, max 6),
   `formats` (["PDF"]), `resource_type`, `keywords` (the 20 listing tags, reference only - TpT has no
   free keyword box), `standards_ccss` (only codes you verified), `page_count` (= qa pages_total),
   `answer_key` ("Included"), `price` 5.99 + `price_approved` true (Yassine's approved default; use another price only if he
   approves it), `files.pdf`, `files.thumbnails` = [cover.png, thumb-1,
   thumb-2, thumb-3] from `marketing/coral-hand/` (slot 1 is TpT's "Main Cover"), `files.preview` = thumb-4.
   Example: `products/thanksgiving-writing-k/listing.json`.
2. **Dry run:** `python3 tools/scripts/tpt_draft_upload.py --slug <slug> --dry-run` must print `[ok]`.
3. **Fill:** `python3 tools/scripts/tpt_draft_upload.py --slug <slug>` (or the Control Center
   Products tab **Upload** button, which runs the same command). It opens
   `https://www.teacherspayteachers.com/My-Products/New/Digital-Next` in a NEW tab, sets title, the PDF,
   "Upload thumbnails now" + 4 thumbnails, preview, description, price ($5.99 default), grade boxes,
   Subject / Tag / Format pickers, Number of Pages, Answer Key, Tax Code = ALWAYS
   "Digital Images - Streaming / Electronic Download" (matched by visible text), and UNCHECKS "Make Listing Active".
   Fields are found by visible label first, TpT ids second. TpT checkboxes are Radix
   `button[role=checkbox]` (grade boxes by aria-label, Make Listing Active = `#makeProductActive`);
   pickers are react-select and need real mouse clicks. Subject names are TpT's own, e.g.
   "Phonics & Phonological Awareness". `--tab <id>` reuses an open form tab. It re-reads Make Listing Active;
   only if verified unticked it clicks Submit once (private inactive draft), else it stops unsubmitted. It writes
   `products/<slug>/upload-status.json`.
4. **Hand-off:** tell Yassine the submit result (draft URL / errors), which fields were filled/skipped, and that
   he revises the draft himself: confirm the copyright statement (TpT pre-selects "original work"), Multiple
   Licenses price, standards, teaching duration, and makes it active when ready. If TpT shows validation
   errors, fix only fields we fill; never resubmit with Make Listing Active ticked. `--no-submit` stops before Submit.
5. `--probe` opens the form and reads its labels without typing - use it if TpT changed the page.

---

### Cost control
Text calls are cheap; images cost money. Typical product: ~15–30 clipart images + ~5 desk
scenes. Always `--dry-run` first, regenerate only the pictures that failed, and never loop.

### Self-test (no credits)
`tools/ow selftest` builds a stamped TEST packet + marketing set into `_test_output/`.

---

## Progress reporting (for the Control Center dashboard)

When the build comes from a dashboard order `orders/<id>.json`, keep `orders/<id>.progress.json`
up to date with `tools/ow progress` (one short command each time; never edit the file by hand):

1. Right after the activity plan (step 2): `tools/ow progress <id> init --activities <N> --slug <slug>`
   This creates the page list: a1..aN (activities), k1..kN (answer keys), cover, thumb-1..thumb-4, listing.
2. At the start of each playbook step: `tools/ow progress <id> step "4 Art" --item "clipart 3 of 9"`
3. Each time a page or asset changes state or finishes:
   - `tools/ow progress <id> set a7 art --item "Activity 7: ten frames - art"` (pictures for that page done)
   - `tools/ow progress <id> set a7 layout` → `set a7 done` once the page renders correctly
   - `tools/ow progress <id> set k7 done` once its answer key is checked (several: `set k1,k2,k3 done`, all: `set "k*" done`)
   - `set cover done`, `set thumb-1 done` … `set listing done`
4. Statuses: pending, art, layout, key, check, done (check = waiting for the page check). The dashboard shows done / total as the progress bar.
