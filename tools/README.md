# Tools Setup

For someone who has never run this before. Follow it in order.

## 1. Run the setup script

From the workspace root, which is the folder containing `CLAUDE.md`:

```bash
bash tools/setup.sh
```

That is the whole install. It finds a suitable Python, creates a virtual environment in
`.venv`, installs the packages, and downloads Chromium. It is safe to run twice.

### Why a virtual environment, and not `pip install`

If you try `python3 -m pip install -r tools/requirements.txt` directly you will get:

```
error: externally-managed-environment
```

That is Homebrew's Python enforcing PEP 668. It is protecting itself, and you should not
work around it with `--break-system-packages`, because that can break your Homebrew
Python for everything else on the machine. A virtual environment is the supported answer:
the packages live in `.venv/` inside this project and touch nothing else.

### Two ways to run the scripts

Activate the environment once per terminal window:

```bash
source .venv/bin/activate
python3 tools/scripts/build_product.py --help
```

Or skip activation entirely:

```bash
tools/py tools/scripts/build_product.py --help
```

`tools/py` is a three line wrapper that runs the project's Python directly. The rest of
this file uses `python3` and assumes the environment is active.

Chromium is about 150 MB and does two jobs: rendering your pages to PDF, and driving the
upload browser. That double duty is the main reason this stack was chosen.

By default Playwright puts Chromium in `~/Library/Caches/ms-playwright`. If that download
fails with `EPERM` or a permissions error, or if you would rather keep the whole project
self-contained in one folder, keep the browser inside the workspace instead:

```bash
export PLAYWRIGHT_BROWSERS_PATH="$PWD/.venv/ms-playwright"
.venv/bin/python -m playwright install chromium
```

That variable has to be set in every terminal where you run a build, so add the `export`
line to your `~/.zshrc` if you choose this route. `.venv/` is already gitignored either
way.

## Check everything works

Before building anything real, prove the machinery:

```bash
tools/py tools/scripts/verify_system.py --live
```

That runs eleven checks and prints a pass or fail for each: dependencies, workspace
structure, brand config, secrets being gitignored, the copyright screen, CSS generation,
PDF rendering at both page sizes, thumbnail composition, image generation credentials, and
one real generated image. It takes about a minute and costs roughly $0.034 for the image.

Everything is free and offline without `--live`:

```bash
tools/py tools/scripts/verify_system.py
```

It writes only into a temporary folder and removes it afterward. A check that cannot be
verified reports `skip` with the reason, never a false pass.

## 2. Connect image generation

Two ways to authenticate, both wired up: a service account against Vertex AI, or a Gemini
API key. The default `auto` picks whichever credentials it can find and prefers the
service account.

**Vertex with a service account is what is configured here and it is verified working.**
That makes this step already done. Confirm with:

```bash
tools/py tools/scripts/check_api.py
```

It reports the backend in use, whether the credentials are the right kind, and which image
models the project can reach. It never prints a key or a private key.

To change credentials, switch backends, or debug a 403, see
[API-SETUP.md](API-SETUP.md). It covers both paths, the error codes, the costs, and three
Vertex findings that are not guessable.

If your API key starts with `AQ.`, that is a Vertex AI Express key and it cannot work
against the Gemini API. Path A in `API-SETUP.md` is the answer.

## 3. Confirm the brand values

Open `tools/config/brand.json`. The colors, fonts, and clipart style in there are
sensible defaults that were chosen when the workspace was scaffolded, not decisions you
made. The key `_unconfirmed` lists them.

Change them, then delete the keys you have confirmed from `_unconfirmed`.

You do not have to run anything after editing. The next build picks it up, because no
script has a color or font hardcoded.

## 4. Your first build

Copy the starter files to a build folder and edit them:

```bash
mkdir -p build/my-first-product
cp tools/templates/page.html tools/templates/page.css build/my-first-product/
```

Then edit `build/my-first-product/page.html` and render it:

```bash
python3 tools/scripts/build_product.py \
  --slug my-first-product \
  --html build/my-first-product/page.html
```

You get `products/my-first-product/my-first-product-a4.pdf` and
`products/my-first-product/my-first-product-letter.pdf`, both from the one template.

## The commands

| Command | What it does |
|---------|--------------|
| `build_product.py --slug S --html FILE` | Render both page sizes into `products/S/` |
| `build_product.py ... --placements FILE` | Also check that every image is big enough to print |
| `make_thumbnails.py --slug S` | Compose the cover thumbnail, verify the TPT size limits |
| `make_thumbnails.py --slug S --grid 1,2,3` | Add a grid thumbnail of three interior pages |
| `check_copyright.py --slug S` | Offline trademark screen and provenance audit |
| `check_copyright.py --slug S --images` | Also have a vision model look at the artwork |
| `tpt_upload.py --prepare --slug S` | Print and copy the paste-ready listing block |
| `tpt_upload.py --login` | Sign in to TPT once, saving the browser session |
| `tpt_upload.py --codegen --url URL` | Record the upload form to capture field selectors |
| `tpt_upload.py --fill --slug S` | Open the form and fill what it has selectors for |

## Placements, and why the DPI check works the way it does

The PDF page is vector, so the page itself has no DPI. Only raster images do, and what
matters is their resolution *at the size they are placed*. A 1024 px image stretched
across A4 is about 124 DPI and prints soft, even if the file is tagged 300.

Tell the build what you placed and how wide:

`build/my-first-product/placements.json`

```json
[
  { "image": "products/my-first-product/acorn-color.png", "placed_width_mm": 60 },
  { "image": "products/my-first-product/cover-art.png", "placed_width_mm": 160 }
]
```

Then:

```bash
python3 tools/scripts/build_product.py --slug my-first-product \
  --html build/my-first-product/page.html \
  --placements build/my-first-product/placements.json
```

Anything under 300 effective DPI fails the build with the number it actually got, and
tells you how many pixels it needed.

## About the upload automation

`--fill` and `--codegen` drive a real browser against your real TPT account. Two things
you should know:

1. **TPT's Terms of Service could not be verified when this was written**, because the
   page is behind a bot check that blocked automated retrieval. Read it yourself before
   using those modes: https://www.teacherspayteachers.com/Terms-of-Service
2. **`--prepare` is always safe.** It touches no network and no account. If the terms
   prohibit automation, use `--prepare` and paste by hand.

The script never stores your password. It uses a persistent Chromium profile at
`~/.oak-and-wonder/tpt-profile`, so you sign in once by hand and the session persists
locally. Nothing runs headless, and it always stops before publishing.
