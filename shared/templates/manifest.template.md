# Product Manifest Template

Copy to `products/[slug]/manifest.md`. Stage 04 creates it and stage 06 checks it.

This is the record that answers "where did this asset come from" months later, when a
buyer or the platform asks.

---

```yaml
slug: {{PRODUCT_SLUG}}
built: {{YYYY-MM-DD}}
spec: ../../stages/02-product-spec/output/{{PRODUCT_SLUG}}-spec.md
```

## Files In This Folder

| File | What it is | Pages or size |
|------|-----------|---------------|
| `{{PRODUCT_SLUG}}.pdf` | The buyer download | |
| `{{PRODUCT_SLUG}}-preview.pdf` | Preview file | |
| `{{PRODUCT_SLUG}}-cover.png` | First thumbnail, 750 x 750 or larger | |

## Visual Sources

Every asset used, and its origin. From `brand-vault/ip-and-licensing.md`.

| Asset | Source | Model or creator | Date | Prompt or license |
|-------|--------|------------------|------|-------------------|
| | in-house / generated / purchased | | | |

## Fonts Used

| Font | License | Commercial embedding allowed |
|------|---------|------------------------------|
| | | |

A font without a commercial embedding license does not ship.

## AI Generation Log

| Asset | Model | Date | Prompt |
|-------|-------|------|--------|
| | | | |

## Copyright

```
Copyright (c) {{YEAR}} Oak & Wonder Studio. All rights reserved.
This resource is for single classroom or single family use.
Redistribution, resale, or posting online in whole or in part is not permitted.
```

## Build Notes

Anything stage 04 decided that future-you needs to know: software used, export settings,
what to change if this is revised.
