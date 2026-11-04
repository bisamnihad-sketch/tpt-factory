<!-- OWNER REFERENCE ONLY. This file describes Oak & Wonder Studio's own brand and must never be
     read into a tenant build. Tenant assets read <workspace>/brand/brand.json. -->

## DEFAULT marketing style: CORAL (Nov 2026) - see HERMES_PLAYBOOK.md section 7
Coral header `#DE5234` · white title Fredoka 700 width 85 %, tracking -2 %, line height 0.92 · cream `#FFF4E0` subtitle in brick `#A0301A` pill · real pages on wooden desk photo, no text on photo · footer white left `OAK & WONDER STUDIO` (charcoal `#282828`) / charcoal right `<GRADE> • <N> PAGES` (white) · 6 px charcoal frame · all 5 assets 1600x1600. Tool: `tools/ow marketing_coral`.
**Child's hand (default, all 5 assets):** realistic 5-6 year old hand, cream chunky knit sweater cuff, yellow pencil or orange crayon; pose varies per asset (pencil writing / pointing / crayon / resting); covers only a small lower corner, never titles or answer-key answers; 5 fingers, no face; always on top of the real page with a soft shadow. Prompts: `shared/prompts/desk_scene_coral_hand_*.txt`.

## Legacy (teal) style below

# Brand tokens (current, matches HERMES_PLAYBOOK.md and tools/config/brand.json -> oak_wonder)

**Logo text:** `Oak & Wonder Studio` (marketing bar: `OAK & WONDER STUDIO`, Anton, all caps)
**Copyright line (every PDF page footer, centered, Andika 15px):** `© Oak & Wonder Studio` + page number bottom-right.

## Product pages
- US Letter 8.5 x 11 in only. Pure black and white. Andika. Answer marks on key pages: red `#D62828` (Caveat).
- Colored answer keys for coloring pages: flat crayon colors `#E03A2F` red, `#F28C28` orange, `#F6D23A` yellow, `#4CAF50` green, `#3B7DD8` blue, `#8E5CC4` purple, `#8B5A2B` brown.

## Marketing (cover 1632x2112, thumbnails 1200x1200)
| Token | Value |
|---|---|
| Title band | teal `#14878C`, white Anton caps |
| Sub strip | yellow `#F8D878`, text `#222222` |
| Dividers / dark bar | `#111111` |
| Bottom bar | left 52% white with `OAK & WONDER STUDIO` in #111, right 48% black with `<N> PAGES • <GRADE>` in white (cover: 50/50, `<N> PAGES` | `© OAK & WONDER STUDIO`) |
| Mats in desk photos | mint (190,222,214), blue (184,206,232), lavender (205,196,232) |
| Font | Anton (brand-vault/fonts) |

The older palette in visual-system.md (#218987, #D39132, #F3D16F...) is kept for reference; where it conflicts, this file wins.
