/* Finds TpT's search box and the suggestion dropdown it shows. Several selector fallbacks
   because TpT's class names change. Pure DOM reading; no network. */
(function (root) {
  const INPUT_SEL = [
    'header input[type="search"]', 'input[type="search"]', '[role="combobox"] input', 'input[role="combobox"]',
    'input[name="search"]', 'input[name*="search" i]', 'input[aria-label*="search" i]', 'input[placeholder*="search" i]',
    'input[data-testid*="search" i]', 'form[action*="browse"] input[type="text"]'
  ];
  const LIST_SEL = [
    '[role="listbox"]', '[id*="autocomplete" i]', '[class*="Autocomplete" i]', '[class*="autocomplete" i]',
    '[class*="Suggestion" i]', '[data-testid*="suggest" i]', '[data-testid*="autocomplete" i]', '[class*="SearchDropdown" i]',
    '[class*="searchDropdown" i]', '[class*="TypeAhead" i]', '[class*="typeahead" i]'
  ];
  const ITEM_SEL = ['[role="option"]', 'li a', 'li button', 'li', 'a[href*="search="]', 'button'];
  const visible = el => !!el && (el.offsetParent !== null || (el.getClientRects && el.getClientRects().length > 0) || el._visible === true);

  function findSearchInput(doc) {
    for (const s of INPUT_SEL) {
      const els = [...doc.querySelectorAll(s)].filter(visible);
      if (els.length) return { el: els[0], selector: s };
    }
    return { el: null, selector: null };
  }
  function groupLabel(el) {
    // Heading of the section an item sits in, e.g. "Popular searches" / "Recent searches".
    let n = el;
    for (let i = 0; i < 6 && n; i++, n = n.parentElement) {
      const lab = n.getAttribute && (n.getAttribute("aria-label") || "");
      if (lab && /search/i.test(lab)) return lab;
      let p = n.previousElementSibling;
      while (p) {
        const t = (p.textContent || "").trim();
        if (t && t.length < 40 && /^(h\d|p|span|div|li)$/i.test(p.tagName) && /popular|trending|recent|suggest|top/i.test(t)) return t;
        p = p.previousElementSibling;
      }
    }
    return "";
  }
  function clean(t) { return (t || "").replace(/\s+/g, " ").trim().toLowerCase(); }
  function findSuggestions(doc) {
    for (const ls of LIST_SEL) {
      const lists = [...doc.querySelectorAll(ls)].filter(visible);
      for (const list of lists) {
        for (const is of ITEM_SEL) {
          const items = [...list.querySelectorAll(is)].filter(visible);
          const out = [], seen = new Set();
          for (const it of items) {
            const t = clean(it.getAttribute("data-value") || it.textContent);
            if (!t || t.length > 80 || seen.has(t) || /^(clear|see all|view all|search)$/.test(t)) continue;
            const g = groupLabel(it);
            if (/recent/i.test(g)) continue;              // the user's own history, not TpT's list
            seen.add(t); out.push({ text: t, group: g });
          }
          if (out.length >= 2) return { items: out, selector: ls + " " + is };
        }
      }
    }
    return { items: [], selector: null };
  }
  const api = { findSearchInput, findSuggestions, clean };
  if (typeof module !== "undefined") module.exports = api; else root.OWSuggest = api;
})(this);
