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
| Math / literacy mix | about half and half |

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

1. Read `shared/activity_log.json` (every activity already sold, by grade).
2. Plan exactly N activities (default 20). Do not repeat the same skill + activity type for an
   overlapping grade band; vary types; about half math, half literacy/readiness for PreK–1st.
3. Every activity must have a checkable answer (or be a coloring page with a colored key).
   Nothing that needs cutting, gluing, or a computer.
4. Available layout types in `oakwonder.packet`: `trace_numbers`, `count_and_circle`,
   `count_and_write`, `match_same`, `maze`, `color_by_code`, `sequence_123`, `trace_words`, and
   `custom_svg` (you write the student SVG and the red answer SVG for anything else: word
   searches, ten frames, patterns, sorting into drawn boxes, I-spy, graphs, etc.).
5. Write `build/<slug>/brief.json` (term, grades, theme, activity_pages, planned activities)
   and the spec to `stages/02-product-spec/output/<slug>-spec.md`.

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
2. `tools/ow activity_log check build/<slug>/content.json` → fix any repeat.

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
2. Vision: open EVERY image in `build/<slug>/qa/pages/` yourself (`tools/ow pagecheck show build/<slug>`
   lists them with what to look for). Put the key next to its activity. Then record a verdict
   per page, saying what you saw (>= 12 chars):
   `tools/ow pagecheck verdict build/<slug> 7 pass "4 words traced, art matches, nothing cut off"`
   or many at once: `--file build/<slug>/qa/verdicts.json` (`{"7": ["pass", "..."], ...}`).
   A verdict is tied to the image hash: if the page changes, it must be looked at again.
3. Fix any fail, then run step 5 again. Only when `qa/pages.json` says `pass` is the PDF written.
   The progress bar shows these as "check" pages (c1..cN).

## 6. Answer keys

Built in step 5 automatically: one key per activity, same page + red answers + ANSWER KEY tag.
Coloring keys are flat-filled with color. Open every key page next to its activity page and
confirm the answers are correct and in the right place. If wrong, fix `content.json` and rebuild.

## 7. Marketing (stage 07) - CORAL style (default)

Set = 5 square assets, 1600x1600 (+ `-820` previews) and `cover-page.png` (portrait 1632x2112, PDF page 1 AND delivered as the portrait cover).
STORE SIGNATURE (owner 2026-11-04): if the store's brand file has a `"signature"` block (set by the owner in Admin -> Branding), `marketing_coral` renders that store's own layout template (band-top / band-bottom / split-side / full-photo-overlay / frame-border / minimal-clean), palette, title + badge fonts, badge and footer style automatically - write the same marketing-coral.json spec (title `A|B`, sub, scene, pages, hand) and never hand-pick colours or layouts. Never copy another seller's logo, text or artwork. mqa grades signature sets against that store's palette/footer/frame. Oak & Wonder Studio never uses a signature: it stays coral.
Colours/fonts: Oak & Wonder Studio = coral values below; any other store = its brand file's `header_color`, `strip_color` (pill), `strip_text_color`, `ink_color` (footer/frame) and `heading_font` (marketing_coral.py does this from $OAK_BRAND automatically):

| asset | title (header) | subtitle (pill) | photo |
|---|---|---|---|
| cover | `<THEME>\|<SUBJECT>` (2 lines) | `NO PREP <GRADE> PACKET` | one real activity page on a sheet stack |
| thumb-1 | same as cover: `<THEME>\|<SUBJECT>` | `NO PREP <GRADE> PACKET` | ONE big, readable real activity page (different from the cover's) on the single-sheet hero scene (reuse `coral-hero`); never the What's Included table (owner 2026-11-04) |
| thumb-2 | `LOOK INSIDE` | `<N> <SUBJECT> PAGES + ANSWER KEYS` | two real activity pages |
| thumb-3 | `ANSWER KEYS` | `A KEY FOR EVERY ACTIVITY` | one activity + its own key page |
| thumb-4 | `<SUBJECT> SKILLS` | 2-3 skills, e.g. `LETTERS • WORDS • SENTENCES` | two other activity pages (a colored sample if the packet has coloring) |

Titles must match the contents (hard rule). Never show a page twice in the same asset.

**COVER vs COVER-PAGE (owner, Nov 2026):** `cover.png` and the portrait `cover-page.png` (PDF page 1) must show
DIFFERENT interior pages. `marketing_coral` picks the cover-page page automatically (first thumbnail page the cover
does not show, never a key or colored sample); set `"cover_page_pages": ["hi/p-NN.png"]` in marketing-coral.json to
choose it yourself. `tools/ow mqa` fails the cover if they repeat. Answer keys stay at the END of the packet.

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
  with a soft shadow on the page). No text on the photo, still. Keep the cuff entering from the frame edge, not chopped
  mid-wrist by the footer.

1. **Desk scenes** (image model, `tools/ow art`): add to `art_plan.json` `scenes`, all with `"landscape": true`:
   - DEFAULT (hand): `{"name": "coral-hero", "template": "desk_scene_coral_hand_single", "props": "...", "hand_side": "bottom-right", "pose": "holding a yellow pencil ... as if writing"}`
     and per thumb `{"name": "coral-t1", "template": "desk_scene_coral_hand_two", "props": "...", "hand_side": "left", "pose": "pointing with the index finger ..."}`
     (one scene per asset - pose variants are listed in `shared/prompts/desk_scene_coral_hand_two.txt`).
   - Hand-free fallback templates (only if a hand scene keeps failing):
   - `{"name": "coral-hero", "template": "desk_scene_coral_single", "props": "..."}` (cover)
   - 2-3 x `{"name": "coral-two-a", "template": "desk_scene_coral_two", "props": "..."}` (thumbnails; reuse a scene for 2 thumbs if needed)
   Prompt text lives in `shared/prompts/desk_scene_coral_*.txt`: warm honey oak desk, soft light from upper left,
   BLANK white letter sheets (no text), props only at the top corners/sides and NEVER near the bottom edge
   (the footer covers it), no tape/logos/hands. Look at each scene: all sheet corners visible, paper blank.
2. Write `build/<slug>/marketing-coral.json` (shape: `shared/templates/marketing-coral.example.json`):
   `grade_label` (e.g. KINDERGARTEN), `pages` (real page count), and the 5 assets with `scene` + `pages` (real `hi/p-NN.png`).
   `corners` are optional: blank sheets are found automatically (left to right) and the page quad is
   grown until the printed page covers the sheet (no white sliver, `ghost` <= 1 %); give them by hand
   (TL, TR, BR, BL in scene px) only if detection picks up the wrong rectangle entirely.
   A ghost over 1 % after that, or a page that is not flat, is a photo problem: regenerate the scene.
   Hand keys per asset in marketing-coral.json (all optional): `"hand_side"` (right|bottom-right|left|bottom-left|none),
   `"hand_box"` [x0,y0,x1,y1] scene px where the hand is, `"hand_sat"` (23 default; 12 when the cream cuff lies on the sheet),
   `"hand_lum"` (110; 100 with sat 12), `"hand_exclude"` [polygons] to cut the hand's own soft shadow out of the mask,
   `"hand": false` to switch it off. Give `corners` by hand for hand scenes (the hand spoils auto detection of that corner).
   If the mask covers <0.3 % or >20 % of the sheets the script falls back to the hand-free composite and logs it
   (`_qa.json` `"hand": "fallback"`) - then fix the keys or regenerate the scene.
3. `tools/ow marketing_coral build/<slug>/marketing-coral.json` -> `marketing/cover.png`, `thumb-1..4.png`,
   `*-820.png`, `cover-page.png`, `_qa.json`, `_coral.json`. The script warps each real page onto its sheet,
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
