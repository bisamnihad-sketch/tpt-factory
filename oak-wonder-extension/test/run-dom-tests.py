"""Offline DOM tests for suggest.js against fixture-dropdown.html (Playwright, file:// only, no network)."""
import pathlib, sys
from playwright.sync_api import sync_playwright
here = pathlib.Path(__file__).parent
src = (here.parent / "suggest.js").read_text()
fails = 0
def eq(n, a, b):
    global fails
    ok = a == b; fails += not ok
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else f" got {a!r} want {b!r}"))
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page()
    pg.route("**/*", lambda r: r.continue_() if r.request.url.startswith("file:") else r.abort())
    pg.goto((here / "fixture-dropdown.html").as_uri()); pg.add_script_tag(content=src)
    eq("input found", pg.evaluate("OWSuggest.findSearchInput(document).selector"), 'header input[type="search"]')
    eq("hidden dropdown -> none", pg.evaluate("OWSuggest.findSuggestions(document).items.length"), 0)
    pg.evaluate("document.getElementById('A').style.display='block'")
    eq("aria listbox, recent skipped, deduped, cleaned", pg.evaluate("OWSuggest.findSuggestions(document).items.map(i=>i.text)"), ["thanksgiving activities", "fall math", "veterans day"])
    pg.evaluate("document.getElementById('A').style.display='none';document.getElementById('B').style.display='block'")
    r = pg.evaluate("OWSuggest.findSuggestions(document)")
    eq("class-named fallback, 'see all' dropped", [i["text"] for i in r["items"]], ["snowman", "winter math"])
    eq("fallback selector reported", r["selector"].startswith("[class*=\"Autocomplete\" i]"), True)
    pg.evaluate("document.querySelector('header').remove()")
    eq("no input -> null", pg.evaluate("OWSuggest.findSearchInput(document).el"), None)
    b.close()
sys.exit(1 if fails else 0)
