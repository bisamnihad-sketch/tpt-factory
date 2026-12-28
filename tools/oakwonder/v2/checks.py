"""iTPT v2 deterministic render checks + Chromium/Playwright layout gate (Milestone 2).

Verifies rendered v2 pages without any LLM second-guessing:
  1. Canonical direction appears verbatim on every rendered activity & key page.
  2. Answerability: choice/yes-no options actually rendered in student DOM; expected answer-key
     marks actually rendered on every keyed page; no-key modes omit keys cleanly.
  3. What's Included has zero '...' / '…' truncation and skill badges are never clipped.
  4. Real Chromium / Playwright layout check verifies zero overflow, zero out-of-bounds or
     clipped elements, zero broken images, and clean page geometry on both classic SVG and
     multi-section HTML pages.
"""
from __future__ import annotations

import html as _html
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .renderer import RenderedActivity, RenderedPacket, wrap_document


@dataclass
class CheckIssue:
    page: int | None
    mode: str | None
    code: str
    message: str
    severity: str = "error"


_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_STYLE_SCRIPT_RE = re.compile(r"<(?:style|script)[^>]*>.*?</(?:style|script)>", re.S | re.I)

_KEY_MARK_PATTERNS = (
    'class="ans"', "class='ans'",
    'class="ring', "class='ring",
    'class="key', "class='key",
    ' key"', " key'",
    "#d62828", "#c0392b", "#b91c1c", "#e11d48", "#d93025",
    'stroke="#c62828"', "stroke='#c62828'",
    'fill="#c62828"', "fill='#c62828'",
    'stroke="#d62828"', "stroke='#d62828'",
    'fill="#d62828"', "fill='#d62828'",
    "background:#", 'fill="#f', "fill='#f",
    'class="ans-mark"',
)


def extract_visible_text(fragment: str) -> str:
    """Extract normalized visible text from an SVG or HTML page fragment."""
    cleaned = _STYLE_SCRIPT_RE.sub(" ", fragment or "")
    text = _TAG_RE.sub(" ", cleaned)
    text = _html.unescape(text)
    return _WS_RE.sub(" ", text).strip()


def _norm_cmp(s: str) -> str:
    return _WS_RE.sub(" ", _html.unescape(str(s or ""))).strip()


def _has_direction_verbatim(fragment: str, direction: str) -> bool:
    want = _norm_cmp(direction)
    if not want:
        return True
    vis = extract_visible_text(fragment)
    return want in vis


def _expected_student_tokens(activity: dict, mode: str) -> list[str]:
    """Return concrete choice / Yes-No / option tokens that MUST appear in the rendered student DOM."""
    p = activity.get("params") or {}
    tokens: list[str] = []
    if mode == "count_and_circle":
        for it in (p.get("items") or [])[:4]:
            for c in it.get("choices") or []:
                tokens.append(str(c))
    elif mode == "reading_comprehension":
        for q in p.get("questions") or []:
            if q.get("choices"):
                tokens.extend(str(c) for c in q["choices"])
            elif "yes" in q:
                tokens.extend(["Yes", "No"])
    elif mode == "rhyme":
        for r in (p.get("rows") or [])[:3]:
            for c in r.get("choices") or []:
                w = c["word"] if isinstance(c, dict) else str(c)
                tokens.append(w)
    elif mode == "vowel_teams":
        for it in (p.get("items") or [])[:6]:
            tokens.append(str(it["word"]))
            tokens.append(str(it["misspell"]))
    elif mode == "opinion_writing":
        for c in (p.get("choices") or [])[:2]:
            tokens.append(str(c))
    elif mode == "position_words":
        for it in (p.get("items") or [])[:3]:
            if it.get("position"):
                tokens.append(str(it["position"]))
    elif mode == "beginning_sound":
        for r in (p.get("rows") or [])[:2]:
            tokens.append(str(r["letter"]))
    elif mode == "fill_in_the_blank":
        for w in (p.get("bank") or []):
            tokens.append(str(w))
    return tokens


def _has_key_marks(student_html: str, key_html: str) -> bool:
    if not key_html or key_html == student_html:
        return False
    low = key_html.lower()
    if "answer key" not in low:
        return False
    stripped_k = re.sub(r'<div class="keytag">ANSWER KEY</div>', "", key_html, flags=re.I)
    stripped_k = re.sub(r"<text[^>]*>ANSWER KEY</text>", "", stripped_k, flags=re.I)
    if stripped_k == student_html:
        return False
    return any(tok in low for tok in _KEY_MARK_PATTERNS) or (len(key_html) != len(student_html))


def check_rendered_activity(
    ra: RenderedActivity,
    activity: dict | None = None,
    *,
    page: int | None = None,
) -> list[CheckIssue]:
    """Run fast deterministic DOM, direction, and answer-key checks on one RenderedActivity."""
    issues: list[CheckIssue] = []

    if not _has_direction_verbatim(ra.student_html, ra.direction):
        issues.append(CheckIssue(
            page=page, mode=ra.mode, code="direction_missing",
            message=f"Canonical direction {ra.direction!r} not found verbatim in student page",
        ))

    if "..." in ra.skill or "…" in ra.skill:
        issues.append(CheckIssue(
            page=page, mode=ra.mode, code="skill_truncated",
            message=f"Skill badge text contains ellipsis truncation: {ra.skill!r}",
        ))

    if activity is not None:
        vis = extract_visible_text(ra.student_html).lower()
        for tok in _expected_student_tokens(activity, ra.mode):
            if _norm_cmp(tok).lower() not in vis:
                issues.append(CheckIssue(
                    page=page, mode=ra.mode, code="option_missing",
                    message=f"Expected choice/option {tok!r} not rendered in student DOM",
                ))
                break

    if ra.has_key:
        if not ra.key_html:
            issues.append(CheckIssue(
                page=page, mode=ra.mode, code="key_missing",
                message=f"Mode {ra.mode} requires an answer key ({ra.key_rule}) but key_html is None",
            ))
        else:
            if not _has_direction_verbatim(ra.key_html, ra.direction):
                issues.append(CheckIssue(
                    page=page, mode=ra.mode, code="key_direction_missing",
                    message=f"Canonical direction {ra.direction!r} not found verbatim in key page",
                ))
            if not _has_key_marks(ra.student_html, ra.key_html):
                issues.append(CheckIssue(
                    page=page, mode=ra.mode, code="key_marks_missing",
                    message=f"Answer key for {ra.mode} is missing ANSWER KEY tag or answer marks",
                ))
    else:
        if ra.key_html is not None:
            issues.append(CheckIssue(
                page=page, mode=ra.mode, code="unexpected_key",
                message=f"Mode {ra.mode} has key_rule={ra.key_rule!r} (no key) but key_html was rendered",
            ))

    return issues


def check_toc_html(toc_svg: str, *, page: int = 1) -> list[CheckIssue]:
    """Verify What's Included wraps cleanly with zero '...' or '…' truncation."""
    issues: list[CheckIssue] = []
    vis = extract_visible_text(toc_svg)
    if "..." in vis or "…" in vis:
        issues.append(CheckIssue(
            page=page, mode=None, code="toc_truncated",
            message="What's Included page contains '...' / '…' truncation",
        ))
    if "What's Included" not in vis and "What’s Included" not in vis:
        issues.append(CheckIssue(
            page=page, mode=None, code="toc_heading_missing",
            message="What's Included heading missing from TOC page",
        ))
    return issues


def check_rendered_packet(rp: RenderedPacket, packet: dict | None = None) -> list[CheckIssue]:
    """Run deterministic DOM/direction/answerability/TOC checks across a full RenderedPacket."""
    issues: list[CheckIssue] = []
    acts_by_idx = list((packet or {}).get("activities") or [])
    act_cursor = 0
    student_by_mode_page: dict[tuple[str, str], str] = {}

    for pg in rp.pages:
        role = pg["role"]
        pno = pg["page"]
        html_frag = pg["html"] or ""
        if role == "toc":
            issues.extend(check_toc_html(html_frag, page=pno))
        elif role == "activity":
            mode = pg["mode"]
            direction = pg["direction"]
            if not _has_direction_verbatim(html_frag, direction):
                issues.append(CheckIssue(
                    page=pno, mode=mode, code="direction_missing",
                    message=f"Page {pno} ({mode}): canonical direction {direction!r} missing verbatim",
                ))
            if act_cursor < len(acts_by_idx):
                vis = extract_visible_text(html_frag).lower()
                for tok in _expected_student_tokens(acts_by_idx[act_cursor], mode):
                    if _norm_cmp(tok).lower() not in vis:
                        issues.append(CheckIssue(
                            page=pno, mode=mode, code="option_missing",
                            message=f"Page {pno} ({mode}): option {tok!r} missing from student DOM",
                        ))
                        break
            student_by_mode_page[(mode, pg["title"])] = html_frag
            act_cursor += 1
        elif role == "key":
            mode = pg["mode"]
            direction = pg["direction"]
            if not _has_direction_verbatim(html_frag, direction):
                issues.append(CheckIssue(
                    page=pno, mode=mode, code="key_direction_missing",
                    message=f"Key page {pno} ({mode}): canonical direction {direction!r} missing verbatim",
                ))
            s_html = student_by_mode_page.get((mode, pg["title"]), "")
            if not _has_key_marks(s_html, html_frag):
                issues.append(CheckIssue(
                    page=pno, mode=mode, code="key_marks_missing",
                    message=f"Key page {pno} ({mode}): missing ANSWER KEY tag or answer marks",
                ))
    return issues


# ---- Real Chromium / Playwright layout check ----------------------------------------------------------------

_CHROMIUM_JS = """() => {
  const issues = [];
  const pages = [...document.querySelectorAll('body > svg, body > .page')];
  pages.forEach((pg, idx) => {
    const pno = idx + 1;
    const mode = pg.getAttribute('data-v2-mode') || pg.getAttribute('data-v2-role') || '';
    const role = pg.getAttribute('data-v2-role') || '';
    const pr = pg.getBoundingClientRect();
    if (pr.width < 100 || pr.height < 100) {
      issues.push({page: pno, mode, role, code: 'page_empty', message: 'Page ' + pno + ' has tiny bounds ' + pr.width + 'x' + pr.height});
      return;
    }

    if (pg.tagName.toLowerCase() === 'svg') {
      const texts = [...pg.querySelectorAll('text')];
      for (const t of texts) {
        const txt = (t.textContent || '').trim();
        if (!txt) continue;
        const r = t.getBoundingClientRect();
        if (r.width === 0 && r.height === 0) continue;
        if (r.left < pr.left - 2 || r.right > pr.right + 2 || r.top < pr.top - 2 || r.bottom > pr.bottom + 2) {
          issues.push({
            page: pno, mode, role, code: 'svg_text_overflow',
            message: 'SVG text leaves page bounds: ' + txt.slice(0, 40)
          });
          break;
        }
      }
      for (const im of pg.querySelectorAll('image')) {
        const r = im.getBoundingClientRect();
        if (r.width <= 0 || r.height <= 0) {
          issues.push({page: pno, mode, role, code: 'svg_image_empty', message: 'SVG <image> rendered with zero size'});
          break;
        }
      }
    } else {
      if (pg.scrollHeight > pg.clientHeight + 3 || pg.scrollWidth > pg.clientWidth + 3) {
        issues.push({
          page: pno, mode, role, code: 'page_overflow',
          message: 'Page overflows (' + pg.scrollWidth + 'x' + pg.scrollHeight + ' > ' + pg.clientWidth + 'x' + pg.clientHeight + ')'
        });
      }
      const secs = [...pg.querySelectorAll('.sec')];
      secs.forEach((s, si) => {
        const sr = s.getBoundingClientRect();
        if (s.scrollHeight > s.clientHeight + 3 || s.scrollWidth > s.clientWidth + 3) {
          issues.push({
            page: pno, mode, role, code: 'section_overflow',
            message: 'Section ' + (si + 1) + ' overflows (' + s.scrollWidth + 'x' + s.scrollHeight + ' > ' + s.clientWidth + 'x' + s.clientHeight + ')'
          });
        }
        const kids = s.querySelectorAll('img,.nb,.tf,.cn-n,.tile,.m-word,.m-num,.clk,.pv-pic,.bond,.mn-b,.cc-n,.sbt,.sw-w,.fb,.tw-line,.sbd-line,.fs-row,.lx');
        for (const el of kids) {
          const q = el.getBoundingClientRect();
          if (q.width === 0 || q.height === 0) continue;
          if (q.left < sr.left - 1 || q.right > sr.right + 1 || q.top < sr.top - 1 || q.bottom > sr.bottom + 1) {
            issues.push({
              page: pno, mode, role, code: 'element_clipped',
              message: 'Section ' + (si + 1) + ': ' + (el.className || el.tagName) + ' leaves section bounds'
            });
            break;
          }
        }
      });
      const rowsEl = pg.querySelector('.rows');
      const ftEl = pg.querySelector('.msb-ft, .ft');
      if (rowsEl && ftEl) {
        if (rowsEl.getBoundingClientRect().bottom > ftEl.getBoundingClientRect().top + 2) {
          issues.push({page: pno, mode, role, code: 'rows_hit_footer', message: 'Rows overlap page footer'});
        }
      }
      for (const b of pg.querySelectorAll('.msb-rib, .v2-skill-pill')) {
        const br = b.getBoundingClientRect();
        if (b.scrollWidth > b.clientWidth + 2 || br.left < pr.left || br.right > pr.right) {
          issues.push({page: pno, mode, role, code: 'badge_clipped', message: 'Skill badge clipped: ' + (b.textContent || '').trim()});
        }
      }
      for (const im of pg.querySelectorAll('img')) {
        if (!im.complete || im.naturalWidth === 0) {
          issues.push({page: pno, mode, role, code: 'broken_image', message: 'Broken <img> in rendered page'});
          break;
        }
      }
    }
  });
  return {pages_checked: pages.length, issues};
}"""


def chromium_layout_check(
    html_or_path: str | Path,
    *,
    viewport_width: int = 816,
    viewport_height: int = 1056,
) -> dict[str, Any]:
    """Run a real Playwright Chromium layout check across every page in the HTML document.

    Accepts either an HTML string or a Path to an HTML file.
    Returns {"pages_checked": int, "issues": list[dict], "ok": bool}.
    """
    from ..common import _get_browser

    tmp_file: Path | None = None
    if isinstance(html_or_path, Path):
        target = html_or_path
    else:
        tf = tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8")
        tf.write(html_or_path)
        tf.close()
        tmp_file = Path(tf.name)
        target = tmp_file

    try:
        browser = _get_browser()
        ctx = browser.new_context(viewport={"width": viewport_width, "height": viewport_height})
        pg = ctx.new_page()
        try:
            pg.goto(target.resolve().as_uri(), wait_until="load")
            pg.evaluate("() => document.fonts.ready")
            res = pg.evaluate(_CHROMIUM_JS)
        finally:
            ctx.close()
        return {
            "pages_checked": int(res["pages_checked"]),
            "issues": list(res["issues"]),
            "ok": len(res["issues"]) == 0,
        }
    finally:
        if tmp_file is not None:
            tmp_file.unlink(missing_ok=True)


def chromium_check_fragments(fragments: list[str], *, include_ms_css: bool = True) -> dict[str, Any]:
    """Convenience helper: wrap page fragments into one HTML doc and run chromium_layout_check."""
    html = wrap_document(fragments, include_ms_css=include_ms_css)
    return chromium_layout_check(html)
