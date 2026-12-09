# cover-v10 - Oak & Wonder Studio's locked cover set (design master: Canva)

The studio's default TpT image set is the **v10** look: cover + 4 thumbnails.
Builds run on the VPS without Canva access, so `tools/oakwonder/marketing_v10.py` reproduces the Canva template from
the same numbers. **Canva stays the design master**: change the look there first, then port the numbers below.

## Canva master (do not delete either design)
| What | Canva id | Links |
|---|---|---|
| Template "TpT Cover Template v10 - lighter honey wood, no crayon scribble (autofill)" | `DAHdJ1uLALA` | edit https://www.canva.com/d/PhQTIZUl8Ek7CNV  view https://www.canva.com/d/u0K9ms20AIAxvaI |
| Sample "Sample v10 - december-morning-work-kindergarten-k cover" | `DAHdJxq6yiM` | edit https://www.canva.com/d/LwsE5syU_56-JL9  view https://www.canva.com/d/rYxLexDvhgoJ07X |
| Earlier looks (kept, unchanged) | v9 template `DAHdJm2oKe0`, v9 sample `DAHdJmeKKts`, v8 template `DAHdJdWEKUU`, v8 sample `DAHdJU0RYtU` | |

Approved export: `cover-canva-v10-no-scribble.png` (2000x2000). Owner approved v10 on 2026-12-09.

## Template fields (autofill data-field labels) -> what the renderer fills
| Canva field | element | renderer |
|---|---|---|
| `title_line_1`, `title_line_2` | white Chewy 180px, centred, tops 14 / 187 | cover title split on `|` (thumbs.derive) |
| `grade_pill_text` | black Chewy 100px in the lime pill (1000x130, r65, top 390) | `NO PREP <GRADE> PACKET` |
| `footer_grade_pages` | white 60px Barlow Condensed Bold, right-aligned in the charcoal half | `<GRADE> \u2022 <N> PAGES` |
| `main_panel` | 1194x1311 at (0,592): the hand photo with the worksheet mapped onto its sheet | hand_panel.build |
| `desk_background_top` / `desk_background_bottom` | 796x650.5 at (1204,592) / (1204,1252.5), image box left -7.3 width 810.6 | honey desks |
| `page_top` / `page_bottom` | 386x500 flat pages at (1409,667) / (1409,1328) with three stepped #140a04 shadows (.16/.24/.38, offsets +6/+10, +3/+6, +1/+2) | add_page |

Geometry (design units, page 2000x2000): band #FF4316 0-587; 8px white line at 587; panels 592-1903; 10px white dividers at x=1194 and y=1242.5;
footer 97px at 1903 (white left half, #282828 right half, 8px charcoal rule at 1900 over the left half); 14px #282828 frame; lime #E6FF2E.
Fonts: Chewy (titles, pill; Google Fonts, OFL) and Barlow Condensed Bold (footer), both in tools/oakwonder/fonts.

## Files here
- `photo_honey_clean_src.png` - the child's hand colouring on honey oak, **crayon scribble removed** (v10); source of `main_panel`.
- `desk_top_honey_matched.jpg`, `desk_bottom_honey.jpg` - the two honey desk photos (top one blue-matched to the others).
Provenance: the v9 lighter-wood tone curve, then the scribble inpainted (harmonic fill, crayon pixels protected).

## The five images
cover = hand panel + 2 flat pages. The four thumbnails use the SAME panel structure as the cover: one big panel + two stacked panels, separated by the same white dividers (10px vertical, 11px horizontal), one page per panel on its own honey-wood desk section. thumb-1 WHAT'S INCLUDED and thumb-3 ANSWER KEYS = big desk page (left) + two stacked desk pages (right); thumb-2 LOOK INSIDE = big hand panel (left) + two stacked desk pages; thumb-4 SKILLS INSIDE = mirrored, two stacked desk pages (left) + big hand panel (right). Thumbnails use a tilted white sticker subtitle (generated per product) instead of the lime pill; the cover is unchanged.
Output: build/<slug>/marketing/{cover,thumb-1..4}.png (1600x1600) + -820 previews + cover-page.png (PDF page 1, 1632x2112) + _coral.json/_qa.json (same shape as marketing_coral, so mqa/swap_page1 are unchanged).

## Where it is wired
- `tools/oakwonder/thumbs.py`: `--style v10` is the default (`OAK_COVER_STYLE=coral` or `--style coral` gives the old set).
- `tools/oakwonder/autobuild.py` step 7: `MV.render` replaces `MC.render` when `marketing_v10.use_v10()` (brand store_name is Oak & Wonder Studio and OAK_COVER_STYLE is not coral). Other stores' brands (SaaS tenants) still use their own look.
- `_RENDER_CODE` + `assets_fingerprint()` make a change to this look force a fresh render.
- The child's hand is part of v10 on purpose (owner request 2026-12-08, v7 onward); it supersedes the 2026-11-28 "no hand" default for this set.
