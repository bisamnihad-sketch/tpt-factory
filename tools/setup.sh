#!/usr/bin/env bash
#
# One-time setup for the Oak & Wonder Studio build tools.
#
# Safe to re-run. It checks before it does anything, so running it twice is harmless.
#
# Why a virtual environment: Homebrew's Python refuses system-wide package installs
# (PEP 668, "externally-managed-environment"). A venv sidesteps that completely and
# also keeps this project's packages from colliding with anything else on the machine.
# Never pass --break-system-packages to work around that error.

set -euo pipefail

WORKSPACE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$WORKSPACE"

echo "Workspace: $WORKSPACE"
echo

# ---------------------------------------------------------------------------
# 1. Find a usable Python
# ---------------------------------------------------------------------------
PYTHON=""
for candidate in python3.13 python3.12 python3.11 python3 python; do
  if command -v "$candidate" >/dev/null 2>&1; then
    version="$("$candidate" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || echo "0.0")"
    major="${version%%.*}"
    minor="${version##*.}"
    if [ "$major" -eq 3 ] && [ "$minor" -ge 10 ]; then
      PYTHON="$candidate"
      echo "Found $candidate (Python $version)"
      break
    fi
  fi
done

if [ -z "$PYTHON" ]; then
  echo "ERROR: no Python 3.10 or newer found." >&2
  echo "Install one from https://www.python.org/downloads/ and run this again." >&2
  exit 1
fi

# ---------------------------------------------------------------------------
# 2. Create the virtual environment
# ---------------------------------------------------------------------------
if [ -d .venv ] && [ -x .venv/bin/python ]; then
  echo ".venv already exists, reusing it"
else
  echo "Creating .venv ..."
  "$PYTHON" -m venv .venv
fi

VENV_PY=".venv/bin/python"
[ -x "$VENV_PY" ] || VENV_PY=".venv/Scripts/python.exe"
if [ ! -x "$VENV_PY" ]; then
  echo "ERROR: could not create the virtual environment at .venv" >&2
  exit 1
fi

# ---------------------------------------------------------------------------
# 3. Install the packages
# ---------------------------------------------------------------------------
echo
echo "Installing packages ..."
"$VENV_PY" -m pip install --quiet --upgrade pip
"$VENV_PY" -m pip install -r tools/requirements.txt

# ---------------------------------------------------------------------------
# 4. Install the browser Playwright drives
# ---------------------------------------------------------------------------
echo
echo "Installing Chromium for Playwright."
echo "About 150 MB. It does two jobs: rendering pages to PDF, and the upload browser."
"$VENV_PY" -m playwright install chromium

echo
echo "Setup complete."
echo
echo "Two ways to run things from now on:"
echo
echo "  Activate once per terminal, then use python3 normally:"
echo "      source .venv/bin/activate"
echo "      python3 tools/scripts/build_product.py --help"
echo
echo "  Or skip activation entirely:"
echo "      tools/py tools/scripts/build_product.py --help"
echo
echo "Next:"
echo "  1. Open the .env file in the workspace root and paste your GEMINI_API_KEY"
echo "     after the equals sign, OR point brand.json at a service account."
echo "     See API-SETUP.md. A key starting with 'AQ.' will not work here."
echo "  2. Prove the whole system works:"
echo "       tools/py tools/scripts/verify_system.py --live"
