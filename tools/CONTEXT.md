# Tools

The code layer. Everything that turns a spec and some images into shippable files.

This is the one folder in the workspace that is not prose. It exists because this store
builds products with code, not by hand.

## Folder Map

```
tools/
├── CONTEXT.md            (you are here)
├── requirements.txt      (python dependencies)
├── README.md             (install and first run, for a non-programmer)
├── API-SETUP.md          (auth paths, error codes, costs, Vertex findings)
├── setup.sh              (one-command install, safe to re-run)
├── py                    (run the project Python without activating the venv)
├── config/
│   └── brand.json        (canonical values the code reads: colors, fonts, page sizes)
├── lib/                  (reusable modules, no side effects on import)
│   ├── config.py         (loads brand.json and .env, refuses unresolved placeholders)
│   ├── render.py         (HTML to PDF at A4 and US Letter)
│   ├── images.py         (effective DPI, line art, resizing)
│   ├── generate.py       (image generation, two backends, provenance logging)
│   ├── thumbnails.py     (compose the 750 x 750 and larger cover images)
│   └── copyright_check.py (trademark scanning and asset provenance)
└── scripts/              (runnable entry points)
    ├── verify_system.py  (prove the whole thing works, one command)
    ├── check_api.py      (diagnose which backend and models actually work)
    ├── build_product.py  (the main build: HTML pages to both PDF sizes)
    ├── make_thumbnails.py
    ├── check_copyright.py
    └── tpt_upload.py     (browser session for the TPT upload form)
```

## Run From The Workspace Root

All scripts assume they are run from the workspace root and use workspace-relative
paths, so they are called like this:

```
python tools/scripts/build_product.py --slug woodland-alphabet-tracing-k
```

Not from inside `tools/`. The workspace root is the working directory by convention,
the same way the stage folders assume it.

## Who Reads This

| Reader | Goes to |
|--------|---------|
| Checking everything works | `scripts/verify_system.py` |
| Something is not working | `scripts/check_api.py` first, then `API-SETUP.md` |
| Setting up for the first time | `README.md` |
| Changing credentials or backend | `API-SETUP.md` |
| Stage 04, building files | `lib/render.py`, `lib/images.py`, `lib/generate.py` |
| Stage 05, making thumbnails | `lib/thumbnails.py`, `scripts/make_thumbnails.py` |
| Stage 06, checking before upload | `lib/copyright_check.py`, `scripts/check_copyright.py` |
| Stage 06, uploading | `scripts/tpt_upload.py` |
| Changing a brand color or font | `config/brand.json`, then re-run the build |

## Rules

1. **`config/brand.json` is canonical for values.** Colors, fonts, page sizes, margins,
   and the DPI floor live there and nowhere else. `brand-vault/visual-system.md` holds
   the rules and the reasoning and points here.
2. **No hardcoded colors or fonts in any script.** Import them from `config.py`. A hex
   code typed into a script is a bug, because changing the brand then means editing code.
3. **Never overwrite a build silently.** `build_product.py` writes into
   `products/[slug]/` and prints what it replaced.
4. **Lib modules do not run on import.** Side effects belong in `scripts/`.
5. **Every failure is loud.** A check that cannot verify something says so. It never
   returns a pass it did not earn.
