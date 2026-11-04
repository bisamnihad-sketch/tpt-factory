# Brand Vault

Layer 3 reference material for the store. These files are the factory: they are
configured once and stay stable across every product. Load only what a stage Inputs
table names.

## What Is Here

| File | Contains | Used By |
|------|----------|---------|
| `identity.md` | Who the store is, who it serves, what it sells, what it refuses to be | Nearly every stage |
| `visual-system.md` | Colors, fonts, clipart style, page layout and print rules | 04-visual-build, 05-listing-seo |
| `voice-and-tone.md` | How the store writes, with concrete examples | 02, 03, 05, 07 |
| `ip-and-licensing.md` | Copyright, trademarks, clipart terms, AI content rules | 02, 04, 06, 07 |

## Rules

1. These files are canonical. If a fact lives here, no other file restates it. Other
   files point here instead.
2. Nothing here describes a specific product. Product detail belongs in a stage output.
3. Values in double curly braces are unresolved. Run `setup` to fill them. An agent that
   needs an unresolved value must stop and say so rather than inventing one. The syntax
   itself is defined once, in `../shared/conventions.md`.
4. Keep each file under 200 lines. If one grows past that, split it and add the new
   file to the table above.
