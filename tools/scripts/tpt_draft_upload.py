#!/usr/bin/env python3
"""Fill TpT's "Upload New Product" (Digital Download) form for one product, in Yassine's OWN
signed-in Chrome, through the same mechanism as the Amazon Merch draft upload:
`browser-harness` attached over CDP to the everyday Chrome (port 9222, chrome://inspect
remote debugging). No Playwright profile, no stealth browser, no cookies read, no CAPTCHA tools.

HARD RULES (enforced in code):
* Saves a PRIVATE DRAFT only (approved by Yassine 2026-11-02). TpT has no "Save draft" button:
  its own hint says a draft = uncheck "Make Listing Active" then Submit. So this script unchecks
  it, RE-READS its real on/off state (aria-checked), and ONLY if it is verified "false" clicks
  Submit exactly once. If it cannot be verified unticked it STOPS without submitting.
  Never submits an active listing; never clicks Publish/Post/Cancel. Activation is Yassine's job.
* Never ticks the copyright attestation radio (Yassine's legal choice).
* Tax Code is ALWAYS 'Digital Images - Streaming / Electronic Download' (Yassine's rule, matched by text).
* Price = listing.json price when "price_approved" is true, else the approved default $5.99.

Usage (from the TPT project root):
  python3 tools/scripts/tpt_draft_upload.py --slug <slug> --dry-run   # files + listing only, no browser
  python3 tools/scripts/tpt_draft_upload.py --slug <slug> --probe     # open form, read labels, type nothing
  python3 tools/scripts/tpt_draft_upload.py --slug <slug>             # fill, verify Active unticked, Submit once as private draft
  add --no-submit to fill and stop before Submit
"""
from __future__ import annotations
import argparse, base64, json, os, re, socket, struct, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FORM_URL = "https://www.teacherspayteachers.com/My-Products/New/Digital-Next"
BH = Path.home() / ".local" / "bin" / "browser-harness"
POD_PORT = 9223            # scan-only Chrome, never used for uploads
GRADES = ["Preschool", "Kindergarten", "1st Grade", "2nd Grade", "3rd Grade", "4th Grade", "5th Grade",
          "6th Grade", "7th Grade", "8th Grade", "9th Grade", "10th Grade", "11th Grade", "12th Grade",
          "Higher Education", "Adult Education", "Not Grade Specific"]
DEFAULT_PRICE = "5.99"   # Yassine approved this default (Nov 2026)
BANNED = re.compile(r"\b(AI|A\.I\.|artificial intelligence|chatgpt|gemini|midjourney|generated|nano[- ]?banana)\b", re.I)

# ------------------------------------------------------------------ validation (no browser)
def png_size(p: Path):
    h = p.read_bytes()[:24]
    if h[:8] != b"\x89PNG\r\n\x1a\n": raise ValueError(f"not a PNG: {p}")
    return struct.unpack(">II", h[16:24])

def load(slug: str):
    d = ROOT / "products" / slug
    f = d / "listing.json"
    if not f.is_file(): raise SystemExit(f"ERROR: {f} is missing. Write it first (playbook section 11).")
    return d, json.loads(f.read_text(encoding="utf-8"))

def validate(d: Path, L: dict):
    errs, warns = [], []
    t = (L.get("title") or "").strip(); desc = (L.get("description") or "").strip()
    if not t: errs.append("title is empty")
    elif len(t) > 80: errs.append(f"title is {len(t)} chars (max 80)")
    if len(desc) < 200: errs.append("description is missing or too short")
    for k in ("title", "description"):
        m = BANNED.search(L.get(k) or "")
        if m: errs.append(f"{k} mentions '{m.group(0)}' (never mention how it was made)")
    g = L.get("grades") or []
    if not g or len(g) > 4: errs.append("grades: pick 1-4")
    for x in g:
        if x not in GRADES: errs.append(f"grade '{x}' is not a TpT grade label")
    if not L.get("subjects") or len(L["subjects"]) > 3: errs.append("subjects: pick 1-3")
    if len(L.get("tpt_tags") or []) > 6: errs.append("tpt_tags: max 6")
    if not L.get("tpt_tags"): warns.append("no tpt_tags (TpT requires at least one Tag)")
    if L.get("price") and not L.get("price_approved"):
        warns.append("listing price is not approved: the default %s is used instead" % DEFAULT_PRICE)
    files = L.get("files") or {}
    pdf = d / (files.get("pdf") or "")
    if not files.get("pdf") or not pdf.is_file(): errs.append(f"PDF not found: {pdf}")
    thumbs = [d / x for x in files.get("thumbnails") or []]
    if len(thumbs) != 4: errs.append("need exactly 4 thumbnails")
    for p in thumbs:
        if not p.is_file(): errs.append(f"thumbnail missing: {p}"); continue
        if p.stat().st_size > 4 * 1024 * 1024: errs.append(f"{p.name} is over TpT's 4 MB thumbnail limit")
        try:
            if png_size(p) != (1600, 1600): warns.append(f"{p.name} is {png_size(p)}, expected 1600x1600")
        except ValueError as e: errs.append(str(e))
    if files.get("preview") and not (d / files["preview"]).is_file(): errs.append(f"preview missing: {files['preview']}")
    qa = d / "qa" / "pages.json"
    if qa.is_file():
        n = json.loads(qa.read_text()).get("pages_total")
        if n and L.get("page_count") != n: errs.append(f"page_count {L.get('page_count')} != qa/pages.json pages_total {n}")
    else: warns.append("no qa/pages.json to confirm page_count")
    if str(L.get("page_count")) not in desc: warns.append("page count not stated in description")
    return errs, warns

# ------------------------------------------------------------------ Chrome attach (same rule as upload_merch_draft.py)
def _ws_ok():
    key = base64.b64encode(os.urandom(16)).decode()
    req = ("GET /devtools/browser/? HTTP/1.1\r\nHost: 127.0.0.1:9222\r\nUpgrade: websocket\r\n"
           f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
    try:
        with socket.create_connection(("127.0.0.1", 9222), timeout=2) as s:
            s.sendall(req.encode()); return s.recv(64).startswith(b"HTTP/1.1 101")
    except OSError: return False

def _port_open():
    # the websocket handshake check fails while the harness daemon already holds the session, so only test the port
    try: socket.create_connection(("127.0.0.1", 9222), timeout=2).close(); return True
    except OSError: return False

def bh(code: str, timeout=180) -> str:
    if not _port_open():
        raise SystemExit("ERROR: your normal Chrome is not open for remote debugging on 9222. Open "
                         "chrome://inspect/#remote-debugging in Chrome, allow it, stay signed in to TpT, retry.")
    env = os.environ.copy(); env.pop("BU_CDP_URL", None)
    env["BU_CDP_WS"] = "ws://127.0.0.1:9222/devtools/browser/?"
    env["PATH"] = f"{Path.home()/'.local'/'bin'}:/opt/homebrew/bin:{env.get('PATH','')}"
    r = subprocess.run([str(BH) if BH.exists() else "browser-harness"], input=code, text=True,
                       capture_output=True, timeout=timeout, env=env)
    if r.returncode: raise SystemExit(f"browser-harness failed:\n{r.stderr or r.stdout}")
    return r.stdout

# Shared in-page helpers. They find things by VISIBLE LABEL text, ids only as a fallback.
PAGE_LIB = r'''
import re
LIB = r"""
window.__ow = {
  norm: s => (s||'').replace(/\s+/g,' ').trim(),
  setVal(el, v){ const s=Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el),'value').set; s.call(el,v);
    ['input','change','blur'].forEach(e=>el.dispatchEvent(new Event(e,{bubbles:true}))); },
  byLabel(txt, sel){ txt=txt.toLowerCase();
    for (const l of document.querySelectorAll('label')) {
      if (!__ow.norm(l.innerText).toLowerCase().startsWith(txt)) continue;
      const el = l.htmlFor ? document.getElementById(l.htmlFor) : l.querySelector(sel||'input,textarea');
      if (el) return el; }
    return null; },
  checkboxByText(txt){ for (const l of document.querySelectorAll('label')) {
      if (__ow.norm(l.innerText) !== txt) continue;
      const el = l.htmlFor ? document.getElementById(l.htmlFor) : l.querySelector('input[type=checkbox]');
      if (el && el.type==='checkbox') return el;
      const near = l.parentElement && l.parentElement.querySelector('input[type=checkbox]'); if (near) return near; }
    return null; },
  forbidden(el){ const t=__ow.norm(el.innerText||el.value).toLowerCase(); return /^(submit|publish|post|cancel)$/.test(t) || el.type==='submit'; }
};
true
"""
js(LIB)
'''

def tab_header(tab):
    return f"import json, time\nswitch_tab({json.dumps(tab)})\n" + PAGE_LIB

# ------------------------------------------------------------------ steps
def open_form() -> str:
    out = bh(f"""
import json, time
tab = new_tab({json.dumps(FORM_URL)})
wait_for_load(); time.sleep(5)
u = page_info().get('url','')
print('TAB:' + str(tab)); print('URL:' + u)
ok = js("!!document.querySelector('#ItemName') || !!document.querySelector('[data-testid=upload-form-item-name]')")
print('FORM:' + ('yes' if ok else 'no'))
""", timeout=90)
    tab = next((l[4:].strip() for l in out.splitlines() if l.startswith("TAB:")), "")
    if "FORM:yes" not in out:
        raise SystemExit("ERROR: the TpT upload form did not load (signed out? captcha? page changed?). "
                         "Look at the Chrome tab, sign in yourself if asked, and retry.\n" + out)
    return tab

def probe(tab):
    out = bh(tab_header(tab) + r'''
print(json.dumps(js("""JSON.stringify({labels:[...document.querySelectorAll('label,legend,h2,h3')].map(e=>__ow.norm(e.innerText).slice(0,70)).filter(Boolean).slice(0,120),
 buttons:[...document.querySelectorAll('button,input[type=submit]')].map(b=>__ow.norm(b.innerText||b.value)).filter(Boolean)})""")))
''')
    print(out)

def fill(tab, d: Path, L: dict):
    f = L["files"]; pdf = str(d / f["pdf"]); thumbs = [str(d / x) for x in f["thumbnails"]]
    prev = str(d / f["preview"]) if f.get("preview") else ""
    price = str(L["price"]) if L.get("price_approved") and L.get("price") else DEFAULT_PRICE
    data = {"title": L["title"], "description": L["description"], "grades": L["grades"],
            "subjects": L.get("subjects") or [], "tags": L.get("tpt_tags") or [], "formats": L.get("formats") or [],
            "pages": str(L.get("page_count") or ""), "answer_key": L.get("answer_key") or "", "price": price}
    code = tab_header(tab) + "D = " + json.dumps(data) + "\nPDF = " + json.dumps(pdf) + "\nPREV = " + json.dumps(prev) + "\nT = " + json.dumps(thumbs) + "\n" + FILL_BODY
    out = bh(code, timeout=600)
    res = next((json.loads(l[7:]) for l in out.splitlines() if l.startswith("RESULT:")), None)
    if not res: raise SystemExit("ERROR: no result from the fill step:\n" + out)
    return res


FILL_BODY = r"""
R = {"filled": [], "skipped": [], "untested": []}
def setfile(sel, path):
    doc = cdp("DOM.getDocument", depth=-1)
    nid = cdp("DOM.querySelector", nodeId=doc["root"]["nodeId"], selector=sel)["nodeId"]
    if not nid: R["skipped"].append("file input " + sel + " not found"); return False
    cdp("DOM.setFileInputFiles", files=[path], nodeId=nid); return True
def click_el(expr):
    # real mouse click on an element (React widgets ignore el.click()); never on a forbidden button
    r = js("(()=>{const e=%s; if(!e||__ow.forbidden(e)) return null; e.scrollIntoView({block:'center'}); const b=e.getBoundingClientRect(); return [b.x+b.width/2,b.y+b.height/2]})()" % expr)
    if r: click_at_xy(*r); time.sleep(0.6)
    return bool(r)
def busy():
    return js("/uploading|processing/i.test(document.querySelector('main')?document.querySelector('main').innerText:document.body.innerText)")

# 1 title
ok = js("(()=>{const el=document.querySelector('#ItemName')||__ow.byLabel('title'); if(!el) return false; __ow.setVal(el, %s); return el.value})()" % json.dumps(D["title"]))
(R["filled"] if ok else R["skipped"]).append("title")

# 2 product file, wait until TpT finishes processing it
if setfile("#ItemDigitalProduct", PDF): R["filled"].append("PDF file")
time.sleep(3)
for i in range(150):
    if not busy(): break
    time.sleep(2)

# 3 preview
if PREV and setfile("#ItemDigitalPreview", PREV): R["filled"].append("preview image")
time.sleep(3)

# 4 thumbnails: "Upload thumbnails now", then #ItemDigitalThumb1 (= Main Cover) .. 4 (max 4 MB each)
click_el("document.querySelector('#ItemGenerateThumbnail2')"); time.sleep(1)
for i, p in enumerate(T, 1):
    if setfile("#ItemDigitalThumb%d" % i, p): R["filled"].append("thumbnail %d" % i)
    time.sleep(3)
    for k in range(30):
        if not busy(): break
        time.sleep(1)

# 5 description: one paragraph per line via the editor's own commands
if click_el("document.querySelector('[contenteditable=true][aria-label=Description]')||document.querySelector('[contenteditable=true]')"):
    js("document.execCommand('selectAll'); document.execCommand('delete')")
    lines = D["description"].split("\n")
    for j, line in enumerate(lines):
        if line: js("document.execCommand('insertText', false, %s)" % json.dumps(line))
        if j < len(lines) - 1: press_key("Enter")
    R["filled"].append("description")
else: R["skipped"].append("description box not found")

# 6 price only if approved
if D["price"]:
    js("(()=>{const el=document.querySelector('#item-price'); if(el) __ow.setVal(el, %s)})()" % json.dumps(D["price"]))
    R["filled"].append("price " + D["price"])
else: R["skipped"].append("price (no approved price: fill it yourself)")

# 7 Tax Code: ALWAYS 'Digital Images - Streaming / Electronic Download' (matched by visible text)
TAX_RX = r"^digital images\s*-?\s*streaming\s*/\s*electronic download$"
if js("document.querySelector('#taxCode-toggle-button')?.getAttribute('aria-expanded')") != "true":
    click_el("document.querySelector('#taxCode-toggle-button')")
ok = click_el("[...document.querySelectorAll('[role=option]')].find(o=>o.offsetParent&&new RegExp(%s,'i').test(__ow.norm(o.innerText)))" % json.dumps(TAX_RX))
R["tax_code"] = js("__ow.norm(document.querySelector('#taxCode-toggle-button').innerText)")
(R["filled"] if ok and re.match(TAX_RX, R["tax_code"] or "", re.I) else R["skipped"]).append("tax code: " + str(R["tax_code"]))

# 8 grade checkboxes: TpT uses Radix <button role=checkbox aria-label=...>; the <input> beside it is a hidden mirror
for g in D["grades"]:
    sel = "document.querySelector('button[role=checkbox][aria-label=%s]')" % json.dumps(g)
    if js(sel + "?.getAttribute('aria-checked')") != "true": click_el(sel)
    ok = js(sel + "?.getAttribute('aria-checked')") == "true"
    (R["filled"] if ok else R["skipped"]).append("grade " + g)

# 9 react-select pickers: type, then real-click the exact (enabled) option
def pick(sel, value):
    click_el("document.querySelector(%s)" % json.dumps(sel))
    type_text(value); time.sleep(1.5)
    ok = click_el("[...document.querySelectorAll('[role=option]')].find(o=>o.offsetParent&&o.getAttribute('aria-disabled')!=='true'&&__ow.norm(o.innerText).toLowerCase()===%s)" % json.dumps(value.lower()))
    if not ok:
        opts = js("JSON.stringify([...document.querySelectorAll('[role=option]')].filter(o=>o.offsetParent).map(o=>__ow.norm(o.innerText)).slice(0,12))")
        press_key("Escape"); js("(()=>{const el=document.querySelector(%s); if(el) __ow.setVal(el,'')})()" % json.dumps(sel))
        return False, opts
    press_key("Escape"); return True, ""
for sel, key, name in (("#subject-areas","subjects","subject"),("#tags","tags","tag"),("#formats","formats","format")):
    for v in D[key]:
        ok, opts = pick(sel, v)
        (R["filled"] if ok else R["skipped"]).append(name + " " + v + ("" if ok else " (no exact option; shown: " + str(opts) + ")"))

# 10 pages
ok = js("(()=>{const el=document.querySelector('#numberOfPagesOrSlides'); if(!el) return false; __ow.setVal(el,%s); return el.value})()" % json.dumps(D["pages"]))
(R["filled"] if ok else R["skipped"]).append("pages " + D["pages"])

# 11 Answer Key dropdown
if D["answer_key"]:
    click_el("document.querySelector('#answerKey-toggle-button')")
    ok = click_el("[...document.querySelectorAll('[role=option]')].find(o=>o.offsetParent&&__ow.norm(o.innerText)===%s)" % json.dumps(D["answer_key"]))
    R["answer_key"] = js("__ow.norm(document.querySelector('#answerKey-toggle-button').innerText)")
    (R["filled"] if ok else R["skipped"]).append("answer key: " + str(R["answer_key"]))

# 12 UNCHECK Make Listing Active (draft) via its Radix button #makeProductActive; never touch Submit or the copyright radios
AB = "(document.getElementById('makeProductActive')||[...document.querySelectorAll('button[role=checkbox]')].find(b=>/make listing active/i.test((b.closest('label')||b.parentElement.parentElement).innerText)))"
if js(AB + "?.getAttribute('aria-checked')") == "true": click_el(AB)
st = js(AB + "?.getAttribute('aria-checked')")
act = "unchecked" if st == "false" else ("missing" if st is None else "still-checked")
R["make_listing_active"] = act
R["left_for_you"] = ["Multiple Licenses price", "Copyright attestation (pick the right statement)", "Education Standards (CCSS)", "Teaching Duration", "making the listing active (Publish) when ready"]
R["url"] = page_info().get("url")
print("RESULT:" + json.dumps(R))
"""

SUBMIT_BODY = r"""
import time
AB = "(document.getElementById('makeProductActive')||[...document.querySelectorAll('button[role=checkbox]')].find(b=>/make listing active/i.test((b.closest('label')||b.parentElement.parentElement).innerText)))"
st = js(AB + "?.getAttribute('aria-checked')")
if st != "false":
    print("SUBMIT:" + json.dumps({"submitted": False, "reason": "Make Listing Active not verified unticked (aria-checked=%r)" % st})); raise SystemExit
pos = json.loads(js("(()=>{const s=[...document.querySelectorAll('button')].filter(x=>/^\\s*submit\\s*$/i.test(x.innerText));if(s.length!==1)return JSON.stringify(null);s[0].scrollIntoView({block:'center'});const r=s[0].getBoundingClientRect();return JSON.stringify([r.x+r.width/2,r.y+r.height/2])})()"))
if js(AB + "?.getAttribute('aria-checked')") != "false" or not pos:
    print("SUBMIT:" + json.dumps({"submitted": False, "reason": "re-check failed or Submit button not unique"})); raise SystemExit
click_at_xy(pos[0], pos[1])
url = None
for _ in range(30):
    time.sleep(2)
    try: url = js("location.href")
    except Exception: continue
    if url and "/New/" not in url: break
errs = []
try: errs = json.loads(js("JSON.stringify([...document.querySelectorAll('[role=alert],[class*=rror]')].map(e=>e.innerText.trim()).filter(Boolean).slice(0,10))"))
except Exception: pass
print("SUBMIT:" + json.dumps({"submitted": True, "url": url, "errors": errs if url and "/New/" in url else []}))
"""

def submit_draft(tab):
    out = bh(tab_header(tab) + SUBMIT_BODY, timeout=120)
    return next((json.loads(l[7:]) for l in out.splitlines() if l.startswith("SUBMIT:")), {"submitted": False, "reason": "no result"})

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--slug", required=True)
    ap.add_argument("--dry-run", action="store_true", help="validate listing.json and files only")
    ap.add_argument("--tab", default="", help="reuse this already-open TpT form tab id instead of opening a new one")
    ap.add_argument("--no-submit", action="store_true", help="fill the form but stop before Submit")
    ap.add_argument("--probe", action="store_true", help="open the TpT form and read its labels; types nothing")
    a = ap.parse_args()
    d, L = load(a.slug)
    errs, warns = validate(d, L)
    for w in warns: print("WARN:", w)
    for e in errs: print("ERROR:", e)
    if errs: return 2
    print(f"[ok] listing.json + files valid for {a.slug}: '{L['title']}'")
    if a.dry_run: return 0
    tab = a.tab or open_form(); print("[ok] TpT form open in your Chrome, tab", tab)
    if a.probe: probe(tab); return 0
    r = fill(tab, d, L)
    print(json.dumps(r, indent=2))
    if r.get("make_listing_active") != "unchecked" or a.no_submit:
        if r.get("make_listing_active") != "unchecked":
            print("STOPPED: could not verify 'Make Listing Active' is unticked, so NOTHING was submitted. Untick it yourself before any Submit.")
        print("Not submitted. Review the TpT tab; still for you:", ", ".join(r["left_for_you"]))
        (d / "upload-status.json").write_text(json.dumps({"status": "form_filled_not_submitted", "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), **r}, indent=2))
        return 0
    s = submit_draft(tab); r["submit"] = s
    print(json.dumps(s, indent=2))
    ok = s.get("submitted") and not s.get("errors") and "/New/" not in (s.get("url") or "/New/")
    print("\nSAVED as a private inactive draft in My Products." if ok else "\nSubmit did not complete cleanly - check the TpT tab (never resubmit with Make Listing Active ticked).",
          "\nStill for Yassine:", ", ".join(r["left_for_you"]))
    (d / "upload-status.json").write_text(json.dumps({"status": "draft_saved_inactive" if ok else "submit_problem", "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), **r}, indent=2))
    return 0

if __name__ == "__main__":
    sys.exit(main())
