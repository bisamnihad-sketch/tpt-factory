"use strict";

/* Discover Store Builder — Per-Grade Roadmap, Full-Year 2027 Calendar,
   Untapped Gaps (Hot Now sorting), and All Niches (existing discover.js).
   Zero fabricated TpT metrics: competitor numbers render only when scanned. */
(function () {
  const OW = window.OW;
  if (!OW) return;
  const { $, esc, api, toast } = OW;

  const panel = document.getElementById("discover");
  if (!panel) return;

  const GRADE_LABELS = { PreK: "PreK", K: "Kindergarten", "1st": "1st Grade", "2nd": "2nd Grade" };
  const GRADES = ["PreK", "K", "1st", "2nd"];

  const state = {
    tab: "roadmap",
    roadmap: null,
    roadmapGrade: "K",
    roadmapFilter: "all",
    calendar: null,
    calMonth: "all",
    calGrade: "K",
    feed: null,
    gapSort: "hot",
    gapFilter: "all",
    scanning: false,
  };

  /* ── Top 4-Pill Switcher ───────────────────────────────────────────────── */
  const head = panel.querySelector(".page-head");
  const bar = document.createElement("div");
  bar.className = "di-tabs";
  bar.setAttribute("role", "tablist");
  bar.setAttribute("aria-label", "Discover Store Builder views");
  bar.innerHTML =
    '<button type="button" class="di-tab on" role="tab" data-di="roadmap" aria-selected="true">Store Roadmap</button>' +
    '<button type="button" class="di-tab" role="tab" data-di="calendar" aria-selected="false">2027 Calendar <span class="di-tab-badge" id="diCalBadge" hidden></span></button>' +
    '<button type="button" class="di-tab" role="tab" data-di="gaps" aria-selected="false">Untapped Gaps</button>' +
    '<button type="button" class="di-tab" role="tab" data-di="niches" aria-selected="false">All Niches</button>';
  if (head && head.nextSibling) panel.insertBefore(bar, head.nextSibling);
  else panel.appendChild(bar);

  /* ── Containers for the 3 Store Builder views ──────────────────────────── */
  const roadmapEl = document.createElement("div");
  roadmapEl.id = "diRoadmap";
  roadmapEl.className = "di-view";
  roadmapEl.innerHTML = '<div class="di-loading">Loading your Store Roadmap…</div>';
  panel.appendChild(roadmapEl);

  const calEl = document.createElement("div");
  calEl.id = "diCalendar";
  calEl.className = "di-view";
  calEl.hidden = true;
  calEl.innerHTML = '<div class="di-loading">Loading 2027 Events &amp; Holidays Calendar…</div>';
  panel.appendChild(calEl);

  const gapsEl = document.createElement("div");
  gapsEl.id = "diGaps";
  gapsEl.className = "di-view";
  gapsEl.hidden = true;
  gapsEl.innerHTML =
    '<p class="di-helper">Find buildable niches with weak top-5 competitors — missing answer keys, low reviews, or prep-heavy listings — sorted by what is <strong>Hot Now</strong>.</p>' +
    '<div class="di-scanbar">' +
      '<input id="diTerm" class="field" type="text" maxlength="120" placeholder="Scan any keyword live, e.g. ten frames math" aria-label="Keyword to scan">' +
      '<select id="diGrade" class="field" aria-label="Grade">' +
        '<option value="PreK">PreK</option><option value="K" selected>Kindergarten</option><option value="1st">1st Grade</option><option value="2nd">2nd Grade</option>' +
      '</select>' +
      '<button type="button" class="btn btn-primary" id="diScanBtn">Scan Top 5</button>' +
    '</div>' +
    '<div id="diScanResult"></div>' +
    '<div class="di-sortbar" id="diSortBar" role="group" aria-label="Sort opportunities">' +
      '<span class="di-bar-label">Sort by</span>' +
      '<button type="button" class="di-sort-pill on" data-sort="hot">🔥 Hot Now</button>' +
      '<button type="button" class="di-sort-pill" data-sort="easy">🎯 Untapped / Easy Beat</button>' +
      '<button type="button" class="di-sort-pill" data-sort="demand">📈 Highest Demand</button>' +
      '<button type="button" class="di-sort-pill" data-sort="open">✨ Open for Your Store</button>' +
    '</div>' +
    '<div class="di-filters" id="diFilters" role="group" aria-label="Gap filters">' +
      '<button type="button" class="di-pill on" data-f="all">All</button>' +
      '<button type="button" class="di-pill" data-f="seasonal">🔥 Seasonal Hot Now</button>' +
      '<button type="button" class="di-pill" data-f="easy">Easy Beat (70+)</button>' +
      '<button type="button" class="di-pill" data-f="keys">No Answer Keys</button>' +
      '<button type="button" class="di-pill" data-f="moat">Small Review Lead</button>' +
      '<button type="button" class="di-pill" data-f="prep">Prep-Heavy Competitors</button>' +
      '<button type="button" class="di-pill" data-f="unbuilt">Not Built Yet</button>' +
    '</div>' +
    '<div class="di-meta" id="diFeedMeta"></div>' +
    '<div class="di-grid" id="diFeed"><div class="di-loading">Loading untapped gaps…</div></div>';
  panel.appendChild(gapsEl);

  const nichesBits = Array.from(panel.children).filter(
    el => el !== bar && el !== roadmapEl && el !== calEl && el !== gapsEl && !el.classList.contains("page-head")
  );

  function setCreateNowBadge(n) {
    const badge = $("#diCalBadge");
    if (!badge) return;
    if (n && n > 0) {
      badge.textContent = n + " hot";
      badge.hidden = false;
    } else {
      badge.hidden = true;
    }
  }

  function showTab(name) {
    state.tab = name;
    bar.querySelectorAll(".di-tab").forEach(b => {
      const on = b.dataset.di === name;
      b.classList.toggle("on", on);
      b.setAttribute("aria-selected", on ? "true" : "false");
    });
    roadmapEl.hidden = name !== "roadmap";
    calEl.hidden = name !== "calendar";
    gapsEl.hidden = name !== "gaps";
    nichesBits.forEach(el => { el.hidden = name !== "niches"; });

    if (name === "roadmap" && !state.roadmap) loadRoadmap();
    if (name === "calendar" && !state.calendar) loadCalendar();
    if (name === "gaps" && !state.feed) loadFeed();
  }

  bar.addEventListener("click", e => {
    const b = e.target.closest("[data-di]");
    if (b) showTab(b.dataset.di);
  });

  /* ── Shared Helpers ────────────────────────────────────────────────────── */
  function money(n) {
    if (n == null || n === "") return "—";
    return "$" + Number(n).toFixed(2).replace(/\.00$/, "");
  }
  function num(n) { return n == null || n === "" ? "—" : String(n); }

  function scoreBadge(item) {
    if (!item || item.scanned === false || item.beatable_score == null) {
      return '<span class="di-score unscanned">Not scanned</span>';
    }
    const n = Math.round(item.beatable_score);
    const tone = n >= 70 ? "easy" : n >= 50 ? "strong" : n >= 35 ? "mid" : "hard";
    return '<span class="di-score ' + tone + '" title="' + esc(item.verdict || "") + '"><b>' + n + "</b> " + esc(item.verdict || "") + "</span>";
  }

  function chipsHtml(item, maxChips) {
    let list = (item && item.chips) || [];
    if (maxChips) list = list.slice(0, maxChips);
    if (!list.length) return "";
    return '<div class="di-chips">' + list.map(c => '<span class="di-chip">' + esc(c) + "</span>").join("") + "</div>";
  }

  function queue(term, grade, pages) {
    if (!term) return;
    if (OW.orders && typeof OW.orders.setTerm === "function") {
      OW.orders.setTerm(term, grade && grade !== "Seasonal" ? grade : "");
      if (pages && Number(pages) > 0) {
        const pInput = document.getElementById("oPages") || document.getElementById("ordPages");
        if (pInput) {
          pInput.value = String(pages);
          pInput.dispatchEvent(new Event("input", { bubbles: true }));
        }
      }
      if (typeof OW.showPanel === "function") OW.showPanel("orders");
      toast("Ready in Orders — review pages and queue the build", "ok");
    } else {
      toast("Orders panel is not ready", "error");
    }
  }

  async function batchQueueItems(items, title, body, btnEl) {
    if (!items || !items.length) {
      toast("Nothing buildable left to queue", "warn");
      return;
    }
    const payloadItems = items.slice(0, 5).map(it => {
      const row = {
        term: it.term,
        grades: [it.grade],
        pages: Number(it.pages) || 20,
        notes: it.notes || "",
      };
      return row;
    });
    let go = false;
    if (typeof OW.confirm === "function") {
      go = await OW.confirm({ title, body, ok: "Queue " + payloadItems.length + " build" + (payloadItems.length === 1 ? "" : "s") });
    } else {
      go = window.confirm(body);
    }
    if (!go) return;
    const origTxt = btnEl ? btnEl.textContent : "";
    if (btnEl) { btnEl.disabled = true; btnEl.textContent = "Queuing…"; }
    try {
      const r = await api("/api/orders/batch", "POST", { items: payloadItems });
      const n = (r.orders || []).length;
      const bad = (r.errors || []).length;
      toast(
        bad ? ("Queued " + n + " build" + (n === 1 ? "" : "s") + ". " + bad + " blueprint" + (bad === 1 ? "" : "s") + " did not start.")
            : ("Queued " + n + " build" + (n === 1 ? "" : "s") + ". Smart auto-build enabled."),
        bad ? "warn" : "ok"
      );
      if (OW.orders && typeof OW.orders.load === "function") {
        await OW.orders.load();
      }
      if (typeof OW.showPanel === "function") OW.showPanel("orders");
    } catch (e) {
      toast(e.message || "Could not queue builds", "error");
    } finally {
      if (btnEl) { btnEl.disabled = false; btnEl.textContent = origTxt; }
    }
  }

  async function runScan(term, grade, statusEl) {
    term = String(term || "").trim();
    if (!term) { toast("Enter a keyword to scan", "warn"); return null; }
    if (state.scanning) { toast("A TpT scan is already running", "warn"); return null; }
    state.scanning = true;
    if (statusEl) statusEl.innerHTML = '<p class="muted">Scanning TpT for the real top 5…</p>';
    try {
      const item = await api("/api/discover/scan-gaps", "POST", { term, grade });
      return item;
    } catch (e) {
      if (statusEl) statusEl.innerHTML = '<p class="di-note">Scan failed: ' + esc(e.message || e) + "</p>";
      else toast(e.message || "Scan failed", "error");
      return null;
    } finally {
      state.scanning = false;
    }
  }

  /* ── TAB 1: Per-Grade Store Roadmap ────────────────────────────────────── */
  async function loadRoadmap() {
    try {
      state.roadmap = await api("/api/discover/roadmap");
      if (state.roadmap && state.roadmap.create_now_count) {
        setCreateNowBadge(state.roadmap.create_now_count);
      }
      renderRoadmap();
    } catch (e) {
      roadmapEl.innerHTML = '<p class="muted">Could not load Store Roadmap: ' + esc(e.message || e) + "</p>";
    }
  }

  function renderRoadmap() {
    if (!state.roadmap || !state.roadmap.grades) return;
    const grades = state.roadmap.grades;
    const gObj = grades.find(g => g.grade === state.roadmapGrade) || grades[0];
    if (!gObj) return;

    const gradeSwitcher =
      '<div class="di-grade-bar" role="group" aria-label="Select grade">' +
      grades.map(g => {
        const on = g.grade === gObj.grade;
        return '<button type="button" class="di-grade-btn' + (on ? " on" : "") + '" data-rg="' + esc(g.grade) + '">' +
          '<span>' + esc(g.label) + '</span>' +
          '<em class="di-grade-count">' + g.built_packs + "/" + g.total_packs + "</em>" +
        "</button>";
      }).join("") +
      "</div>";

    const catChips = gObj.categories.map(c => {
      const active = state.roadmapFilter === c.id;
      return '<button type="button" class="di-cat-chip cat-' + esc(c.id) + (active ? " on" : "") + '" data-rf="' + esc(c.id) + '">' +
        '<i class="di-dot"></i>' +
        '<span>' + esc(c.label) + "</span>" +
        '<b>' + c.built + "/" + c.total + "</b>" +
      "</button>";
    }).join("");

    let recHtml = "";
    if (gObj.recommended_next) {
      const rn = gObj.recommended_next;
      recHtml =
        '<div class="di-rec-card">' +
          '<div class="di-rec-top">' +
            '<span class="di-kicker">Recommended Next Pack</span>' +
            '<span class="di-cat-tag cat-' + esc(rn.category) + '">' + esc(rn.category_label) + "</span>" +
          "</div>" +
          '<h3 class="di-rec-title">' + esc(rn.title) + "</h3>" +
          '<p class="di-rec-why">' + esc(rn.why) + "</p>" +
          '<div class="di-rec-foot">' +
            '<div class="di-rec-meta">' +
              '<span class="di-cap-pill">Up to ' + esc(String(rn.max_pages)) + " pages</span>" +
              (rn.scanned && rn.beatable_score != null ? scoreBadge(rn) : "") +
            "</div>" +
            '<button type="button" class="btn btn-primary btn-sm" data-queue="' + esc(rn.term) + '" data-g="' + esc(rn.grade) + '" data-p="' + esc(String(rn.recommended_pages || "")) + '">Queue Now &rarr;</button>' +
          "</div>" +
        "</div>";
    } else {
      recHtml =
        '<div class="di-rec-card di-rec-done">' +
          '<span class="di-kicker">Grade Complete</span>' +
          '<h3 class="di-rec-title">All core ' + esc(gObj.label) + ' packs built!</h3>' +
          '<p class="di-rec-why">Switch to another grade or jump to the 2027 Calendar to add seasonal bestsellers.</p>' +
        "</div>";
    }

    const hero =
      '<div class="di-hero">' +
        '<div class="di-hero-main">' +
          '<span class="di-kicker">Per-Grade Store Roadmap</span>' +
          '<h2 class="di-hero-title">' + esc(gObj.label) + ' Evergreen Store</h2>' +
          '<div class="di-prog-row">' +
            '<span class="di-prog-text"><strong>' + gObj.built_packs + "</strong> of <strong>" + gObj.total_packs + "</strong> core packs built</span>" +
            '<span class="di-prog-pct">' + gObj.pct + "%</span>" +
          "</div>" +
          '<div class="di-prog-track" role="progressbar" aria-valuenow="' + gObj.pct + '" aria-valuemin="0" aria-valuemax="100">' +
            '<div class="di-prog-fill" style="width:' + gObj.pct + '%"></div>' +
          "</div>" +
          '<div class="di-cat-chips">' + catChips + "</div>" +
        "</div>" +
        recHtml +
      "</div>";

    let sprintHtml = "";
    const sprintList = Array.isArray(gObj.weekly_sprint) ? gObj.weekly_sprint : [];
    const buildableSprint = sprintList.filter(s => s.buildable);
    if (sprintList.length) {
      const roleIcon = (r) => {
        const s = String(r || "").toLowerCase();
        if (s.includes("seasonal")) return "🔥 ";
        if (s.includes("core")) return "📘 ";
        return "✨ ";
      };
      sprintHtml =
        '<section class="di-sprint-card" aria-label="Weekly 3-Pack Sprint">' +
          '<div class="di-sprint-head">' +
            '<div>' +
              '<span class="di-kicker">Weekly Sprint</span>' +
              '<h3 class="di-sprint-title">Build Your Next ' + sprintList.length + ' Packs</h3>' +
              '<p class="di-sprint-sub">A balanced weekly target for ' + esc(gObj.label) + ': 1 seasonal Create-Now pack, 1 core academic skill, and 1 classroom essential.</p>' +
            '</div>' +
            (buildableSprint.length
              ? '<button type="button" class="btn btn-primary btn-sm di-sprint-cta" data-queue-sprint="' + esc(gObj.grade) + '">Queue All ' + buildableSprint.length + ' &rarr;</button>'
              : '') +
          '</div>' +
          '<div class="di-sprint-grid">' +
            sprintList.map(s => {
              const scHtml = s.score != null ? scoreBadge({ beatable_score: s.score, verdict: s.verdict }) : "";
              return '<div class="di-sprint-slot cat-' + esc(s.category || "essentials") + '">' +
                '<div class="di-sprint-slot-top">' +
                  '<span class="di-sprint-role">' + roleIcon(s.role) + esc(s.role) + '</span>' +
                  '<span class="di-cap-pill">' + esc(String(s.pages || 20)) + ' pages</span>' +
                '</div>' +
                '<div class="di-sprint-slot-title">' + esc(s.title) + '</div>' +
                '<div class="di-sprint-slot-term">' + esc(s.term) + '</div>' +
                '<div class="di-sprint-slot-foot">' +
                  (scHtml || '<span class="di-sprint-hint">Ready to build</span>') +
                  '<button type="button" class="btn btn-secondary btn-sm" data-queue="' + esc(s.term) + '" data-g="' + esc(s.grade) + '" data-p="' + esc(String(s.pages || 20)) + '">Queue</button>' +
                '</div>' +
              '</div>';
            }).join("") +
          '</div>' +
        '</section>';
    }

    let bundlesHtml = "";
    const bundleList = []; // Bundles are disabled on iTPT
    if (bundleList.length) {
      bundlesHtml =
        '<section class="di-bundles-sec" aria-label="Bundle-Unlock Progress">' +
          '<div class="di-bundles-head">' +
            '<div>' +
              '<span class="di-kicker">Compound Revenue</span>' +
              '<h3 class="di-bundles-title">' + esc(gObj.label) + ' Bundle-Unlock Progress</h3>' +
            '</div>' +
            '<span class="di-bundles-sub">Finish 4–5 roadmap packs to unlock a high-ticket TpT bundle</span>' +
          '</div>' +
          '<div class="di-bundle-grid">' +
            bundleList.map(b => {
              const bpct = b.total ? Math.round((b.built / b.total) * 100) : 0;
              const statusTxt = b.unlocked
                ? '✓ Bundle Unlocked! Ready for ' + esc(b.price_range)
                : b.built + '/' + b.total + ' built · Build ' + b.remaining + ' more to unlock a ' + esc(b.price_range) + ' bundle';
              const chips = (b.packs || []).map(pk =>
                '<span class="di-bundle-chip' + (pk.built ? ' built' : '') + '">' + (pk.built ? '✓ ' : '') + esc(pk.title) + '</span>'
              ).join("");
              const actionBtn = b.unlocked
                ? '<span class="di-bundle-unlocked">✓ Bundle Unlocked</span>'
                : (b.next_missing
                    ? '<button type="button" class="btn btn-secondary btn-sm" data-queue="' + esc(b.next_missing.term) + '" data-g="' + esc(b.next_missing.grade) + '" data-p="' + esc(String(b.next_missing.pages || 20)) + '"' + (b.next_missing.buildable ? '' : ' disabled') + '>Build Next Missing &rarr;</button>'
                    : '');
              return '<article class="di-bundle-card cat-' + esc(b.category) + (b.unlocked ? ' is-unlocked' : '') + '">' +
                '<div class="di-bundle-top">' +
                  '<div class="di-bundle-name-wrap"><i class="di-dot"></i><h4>' + esc(b.name) + '</h4></div>' +
                  '<span class="di-bundle-price">' + esc(b.price_range) + '</span>' +
                '</div>' +
                '<div class="di-bundle-prog-track"><div class="di-bundle-prog-fill" style="width:' + bpct + '%"></div></div>' +
                '<div class="di-bundle-status">' + statusTxt + '</div>' +
                '<div class="di-bundle-packs">' + chips + '</div>' +
                '<div class="di-bundle-foot">' + actionBtn + '</div>' +
              '</article>';
            }).join("") +
          '</div>' +
        '</section>';
    }

    const filterDefs = [
      ["all", "All"],
      ["unbuilt", "Not Built Yet"],
      ["built", "Built ✓"],
      ["math", "Math"],
      ["ela", "ELA & Literacy"],
      ["science", "Science & Social Studies"],
      ["essentials", "Classroom Essentials"],
    ];
    const filterBar =
      '<div class="di-filters" role="group" aria-label="Filter roadmap packs">' +
      filterDefs.map(([k, lbl]) =>
        '<button type="button" class="di-pill' + (state.roadmapFilter === k ? " on" : "") + '" data-rf="' + k + '">' + esc(lbl) + "</button>"
      ).join("") +
      "</div>";

    let sectionsHtml = "";
    let shownCount = 0;
    for (const cat of gObj.categories) {
      if (["math", "ela", "science", "essentials"].includes(state.roadmapFilter) && state.roadmapFilter !== cat.id) {
        continue;
      }
      const packs = cat.packs.filter(p => {
        if (state.roadmapFilter === "unbuilt") return !p.already_built;
        if (state.roadmapFilter === "built") return p.already_built;
        return true;
      });
      if (!packs.length) continue;
      shownCount += packs.length;

      sectionsHtml +=
        '<section class="di-cat-section cat-' + esc(cat.id) + '">' +
          '<div class="di-cat-head">' +
            '<div class="di-cat-title-wrap"><i class="di-dot"></i><h3>' + esc(cat.label) + "</h3></div>" +
            '<span class="di-cat-stat">' + cat.built + " / " + cat.total + " built</span>" +
          "</div>" +
          '<div class="di-pack-grid">' +
            packs.map(p => renderPackCard(p)).join("") +
          "</div>" +
        "</section>";
    }

    if (!shownCount) {
      sectionsHtml = '<div class="di-empty">No packs match this filter for ' + esc(gObj.label) + ".</div>";
    }

    roadmapEl.innerHTML = gradeSwitcher + hero + sprintHtml + bundlesHtml + filterBar + sectionsHtml;
  }

  function renderPackCard(p) {
    const status = p.already_built
      ? '<span class="di-status-pill built">Built ✓</span>'
      : '<span class="di-status-pill next">Build Next</span>';
    const capTxt = p.buildable
      ? "Up to " + p.max_pages + " pages"
      : (p.blocked ? "Blocked: " + p.blocked : "Check capacity");
    const score = p.scanned
      ? scoreBadge(p)
      : '<span class="di-score unscanned">Not scanned</span>';
    const extraChips = p.scanned ? chipsHtml(p, 2) : "";

    return '<article class="di-pack-card' + (p.already_built ? " is-built" : "") + '" data-pack-id="' + esc(p.id) + '">' +
      '<div class="di-pack-top">' +
        '<h4>' + esc(p.title) + "</h4>" +
        status +
      "</div>" +
      '<div class="di-pack-term">' + esc(p.term) + "</div>" +
      '<div class="di-pack-meta">' +
        '<span class="di-cap-pill' + (p.buildable ? "" : " no") + '">' + esc(capTxt) + "</span>" +
        score +
      "</div>" +
      extraChips +
      '<div class="di-pack-actions">' +
        '<button type="button" class="btn btn-primary btn-sm" data-queue="' + esc(p.term) + '" data-g="' + esc(p.grade) + '" data-p="' + esc(String(p.recommended_pages || "")) + '"' + (p.buildable ? "" : " disabled") + '>' + (p.already_built ? "Queue Again" : "Queue") + "</button>" +
        ((Array.isArray(p.series) ? p.series.filter(s => !s.built && s.buildable).length : 0) >= 2
          ? '<button type="button" class="btn btn-secondary btn-sm di-series-btn" data-series-pack="' + esc(p.id) + '">Series (' + p.series.filter(s => !s.built && s.buildable).length + ' grades)</button>'
          : "") +
        '<button type="button" class="btn btn-secondary btn-sm" data-scan-pack="' + esc(p.id) + '" data-term="' + esc(p.term) + '" data-g="' + esc(p.grade) + '">Scan live</button>' +
      "</div>" +
    "</article>";
  }

  roadmapEl.addEventListener("click", async e => {
    const gBtn = e.target.closest("[data-rg]");
    if (gBtn) {
      state.roadmapGrade = gBtn.dataset.rg;
      renderRoadmap();
      return;
    }
    const fBtn = e.target.closest("[data-rf]");
    if (fBtn) {
      const f = fBtn.dataset.rf;
      state.roadmapFilter = (state.roadmapFilter === f && f !== "all") ? "all" : f;
      renderRoadmap();
      return;
    }
    const sprintBtn = e.target.closest("[data-queue-sprint]");
    if (sprintBtn && state.roadmap && state.roadmap.grades) {
      const gObj = state.roadmap.grades.find(g => g.grade === sprintBtn.dataset.queueSprint);
      const items = (gObj && Array.isArray(gObj.weekly_sprint) ? gObj.weekly_sprint : [])
        .filter(s => s.buildable)
        .map(s => ({ term: s.term, grade: s.grade, pages: s.pages || 20, notes: "Weekly Sprint: " + s.role }));
      if (!items.length) return;
      const summary = items.map(it => "• " + it.term + " (" + it.grade + ", " + it.pages + "p)").join("\n");
      await batchQueueItems(
        items,
        "Queue Weekly Sprint (" + items.length + " packs)?",
        "Queue all " + items.length + " balanced packs with Smart auto-build?\n\n" + summary,
        sprintBtn
      );
      return;
    }
    const seriesBtn = e.target.closest("[data-series-pack]");
    if (seriesBtn && state.roadmap && state.roadmap.grades) {
      const pid = seriesBtn.dataset.seriesPack;
      let foundPack = null;
      for (const g of state.roadmap.grades) {
        for (const c of (g.categories || [])) {
          const hit = (c.packs || []).find(p => p.id === pid);
          if (hit) { foundPack = hit; break; }
        }
        if (foundPack) break;
      }
      if (!foundPack || !Array.isArray(foundPack.series)) return;
      const unbuilt = foundPack.series.filter(s => !s.built && s.buildable);
      if (unbuilt.length < 2) {
        toast("Fewer than 2 unbuilt grades remaining for this series", "warn");
        return;
      }
      const gradeNames = unbuilt.map(s => GRADE_LABELS[s.grade] || s.grade).join(", ");
      const items = unbuilt.map(s => ({
        term: s.term,
        grade: s.grade,
        pages: s.pages || 20,
        notes: "Grade Series: " + foundPack.title,
      }));
      await batchQueueItems(
        items,
        "Queue Grade Series?",
        "Queue " + foundPack.title + " across " + gradeNames + " (" + items.length + " packs) with Smart auto-build?",
        seriesBtn
      );
      return;
    }
    const qBtn = e.target.closest("[data-queue]");
    if (qBtn) {
      queue(qBtn.dataset.queue, qBtn.dataset.g, qBtn.dataset.p);
      return;
    }
    const sBtn = e.target.closest("[data-scan-pack]");
    if (sBtn) {
      const origTxt = sBtn.textContent;
      sBtn.disabled = true;
      sBtn.textContent = "Scanning…";
      const item = await runScan(sBtn.dataset.term, sBtn.dataset.g, null);
      sBtn.disabled = false;
      sBtn.textContent = origTxt;
      if (!item) return;
      toast("Live scan saved for " + sBtn.dataset.term + " (score " + Math.round(item.beatable_score || 0) + ")", "ok");
      state.feed = null;
      await loadRoadmap();
    }
  });

  /* ── TAB 2: Full-Year 2027 Events & Holidays Calendar ──────────────────── */
  async function loadCalendar() {
    try {
      state.calendar = await api("/api/discover/calendar?year=2027");
      if (state.calendar && state.calendar.create_now_count) {
        setCreateNowBadge(state.calendar.create_now_count);
      }
      renderCalendar();
    } catch (e) {
      calEl.innerHTML = '<p class="muted">Could not load 2027 Calendar: ' + esc(e.message || e) + "</p>";
    }
  }

  function daysLabel(days) {
    if (days < 0) return Math.abs(days) + "d ago";
    if (days === 0) return "Today";
    if (days === 1) return "Tomorrow";
    return "in " + days + " days";
  }

  function windowBadge(ev) {
    if (ev.window === "create_now") return '<span class="di-win-badge hot">🔥 Create Now</span>';
    if (ev.window === "live_now") return '<span class="di-win-badge live">⚡ Live Peak</span>';
    if (ev.window === "opening_soon") return '<span class="di-win-badge soon">Opening Soon</span>';
    return '<span class="di-win-badge upcoming">Upcoming</span>';
  }

  function renderCalendar() {
    if (!state.calendar) return;
    const cal = state.calendar;
    const grade = state.calGrade;

    // Top Hot Create Window Right Now spotlight strip
    let spotlightHtml = "";
    if (cal.create_now && cal.create_now.length) {
      spotlightHtml =
        '<div class="di-hot-strip">' +
          '<div class="di-hot-strip-head">' +
            '<div>' +
              '<span class="di-kicker hot">🔥 Hot Create Window Right Now</span>' +
              '<h3>Publish these ' + cal.create_now.length + ' events now for peak ' + cal.year + ' sales</h3>' +
            '</div>' +
            '<span class="di-hot-tip">Teachers buy 4–6 weeks early · Grade: <strong>' + esc(GRADE_LABELS[grade] || grade) + "</strong></span>" +
          "</div>" +
          '<div class="di-hot-cards">' +
            cal.create_now.map(ev => {
              const packs = (ev.packs_by_grade && ev.packs_by_grade[grade]) || [];
              const firstPack = packs.find(p => p.buildable && !p.already_built) || packs.find(p => p.buildable) || packs[0];
              return '<div class="di-hot-mini">' +
                '<div class="di-hot-mini-top">' +
                  '<span class="di-hot-date">' + esc(ev.date_label) + "</span>" +
                  '<span class="di-hot-days">' + esc(daysLabel(ev.days_until)) + "</span>" +
                "</div>" +
                '<h4>' + esc(ev.name) + "</h4>" +
                (firstPack
                  ? '<button type="button" class="btn btn-primary btn-xs" data-queue="' + esc(firstPack.term) + '" data-g="' + esc(grade) + '" data-p="' + esc(String(firstPack.recommended_pages || "")) + '">Queue ' + esc(firstPack.label) + " &rarr;</button>"
                  : "") +
              "</div>";
            }).join("") +
          "</div>" +
        "</div>";
    }

    // Controls: Grade Selector + Month Strip
    const gradeBar =
      '<div class="di-cal-grade-row">' +
        '<span class="di-bar-label">Pack Grade</span>' +
        '<div class="di-grade-pills" role="group" aria-label="Calendar pack grade">' +
          GRADES.map(g =>
            '<button type="button" class="di-pill' + (grade === g ? " on" : "") + '" data-cg="' + g + '">' + esc(GRADE_LABELS[g]) + "</button>"
          ).join("") +
        "</div>" +
      "</div>";

    const monthStrip =
      '<div class="di-month-strip" role="group" aria-label="Filter by month">' +
        '<button type="button" class="di-month-pill' + (state.calMonth === "all" ? " on" : "") + '" data-cm="all">All 12 Months</button>' +
        '<button type="button" class="di-month-pill hot' + (state.calMonth === "create_now" ? " on" : "") + '" data-cm="create_now">🔥 Create Now (' + cal.create_now_count + ")</button>" +
        cal.months.map(m =>
          '<button type="button" class="di-month-pill' + (String(state.calMonth) === String(m.month) ? " on" : "") + (m.create_now_count > 0 ? " has-hot" : "") + '" data-cm="' + m.month + '">' + esc(m.short) + "</button>"
        ).join("") +
      "</div>";

    // Month groups
    let monthsHtml = "";
    for (const m of cal.months) {
      if (state.calMonth !== "all" && state.calMonth !== "create_now" && String(state.calMonth) !== String(m.month)) {
        continue;
      }
      const evs = state.calMonth === "create_now"
        ? m.events.filter(ev => ev.window === "create_now")
        : m.events;
      if (!evs.length) continue;

      monthsHtml +=
        '<section class="di-month-group">' +
          '<div class="di-month-head">' +
            '<h3>' + esc(m.name) + " " + cal.year + "</h3>" +
            '<div class="di-month-badges">' +
              (m.create_now_count > 0 ? '<span class="di-win-badge hot">🔥 ' + m.create_now_count + " Create Now</span>" : "") +
              '<span class="di-cat-stat">' + evs.length + (evs.length === 1 ? " event" : " events") + "</span>" +
            "</div>" +
          "</div>" +
          '<div class="di-event-grid">' +
            evs.map(ev => renderEventCard(ev, grade)).join("") +
          "</div>" +
        "</section>";
    }

    if (!monthsHtml) {
      monthsHtml = '<div class="di-empty">No events match this filter.</div>';
    }

    calEl.innerHTML = spotlightHtml + '<div class="di-cal-controls">' + gradeBar + monthStrip + "</div>" + monthsHtml;
  }

  function renderEventCard(ev, grade) {
    const packs = (ev.packs_by_grade && ev.packs_by_grade[grade]) || [];
    const packBtns = packs.map(p => {
      const cls = p.already_built ? "di-ev-pack built" : "di-ev-pack";
      const icon = p.already_built ? "✓ " : "+ ";
      const pages = p.max_pages ? " · " + p.max_pages + "p" : "";
      return '<button type="button" class="' + cls + '" data-queue="' + esc(p.term) + '" data-g="' + esc(grade) + '" data-p="' + esc(String(p.recommended_pages || "")) + '"' + (p.buildable ? "" : " disabled") + ' title="Queue ' + esc(p.term) + '">' +
        esc(icon + p.label + pages) +
      "</button>";
    }).join("");

    return '<article class="di-event-card win-' + esc(ev.window) + '">' +
      '<div class="di-event-top">' +
        '<div>' +
          '<h4>' + esc(ev.name) + "</h4>" +
          '<div class="di-event-date">' + esc(ev.date_label) + " · <span>" + esc(daysLabel(ev.days_until)) + "</span></div>" +
        "</div>" +
        windowBadge(ev) +
      "</div>" +
      '<p class="di-event-note">' + esc(ev.note) + "</p>" +
      '<div class="di-ev-packs">' + packBtns + "</div>" +
    "</article>";
  }

  calEl.addEventListener("click", e => {
    const mBtn = e.target.closest("[data-cm]");
    if (mBtn) {
      state.calMonth = mBtn.dataset.cm;
      renderCalendar();
      return;
    }
    const gBtn = e.target.closest("[data-cg]");
    if (gBtn) {
      state.calGrade = gBtn.dataset.cg;
      renderCalendar();
      return;
    }
    const qBtn = e.target.closest("[data-queue]");
    if (qBtn) {
      queue(qBtn.dataset.queue, qBtn.dataset.g, qBtn.dataset.p);
    }
  });

  /* ── TAB 3: Untapped Gaps (with Hot Now Sorting) ───────────────────────── */
  function top5Html(item) {
    const rows = (item && item.top5) || [];
    if (!rows.length) return '<p class="muted">No saved top listings for this term.</p>';
    return '<ol class="di-top">' + rows.map(p => {
      const title = esc(p.title || "Untitled");
      const link = p.url ? '<a href="' + esc(p.url) + '" target="_blank" rel="noopener noreferrer">' + title + "</a>" : title;
      const rev = p.reviews == null ? "reviews not in saved record" : (p.reviews + " reviews");
      const price = p.price == null ? "" : " · " + money(p.price);
      const seller = p.seller ? " · " + esc(p.seller) : "";
      return "<li>" + link + '<span class="di-topmeta">' + esc(rev) + price + seller + "</span></li>";
    }).join("") + "</ol>";
  }

  function gapCard(item, open) {
    const grade = item.grade ? '<span class="di-grade">' + esc(item.grade) + "</span>" : "";
    const built = item.already_built
      ? '<span class="di-status-pill built">In your store</span>'
      : '<span class="di-status-pill open">Open gap</span>';
    const seasonal = item.seasonal_event
      ? '<span class="di-win-badge ' + (item.is_seasonal_hot ? "hot" : "soon") + '">' +
          (item.is_seasonal_hot ? "🔥 " : "") + esc(item.seasonal_event) +
          (item.seasonal_window_label ? " · " + esc(item.seasonal_window_label) : "") +
        "</span>"
      : "";
    const pages = item.max_pages != null ? item.max_pages + " pages" : "—";
    const build = item.buildable ? "Buildable · up to " + pages : (item.blocked ? "Blocked: " + item.blocked : "Not buildable");
    const note = item.note ? '<p class="di-note">' + esc(item.note) + "</p>" : "";
    const when = item.scanned_at || item.fetched_at || "";
    const hotBadge = item.hot_now_score != null
      ? '<span class="di-hot-score" title="Hot Now score combines seasonal Create Window + Beatable Score + demand">🔥 <b>' + Math.round(item.hot_now_score) + "</b> Hot</span>"
      : "";

    return '<article class="di-card">' +
      '<div class="di-card-top">' +
        '<div>' +
          '<h3>' + esc(item.term || "") + "</h3>" +
          '<div class="di-card-sub">' + grade + built + seasonal +
            '<span class="di-build' + (item.buildable ? "" : " no") + '">' + esc(build) + "</span>" +
          "</div>" +
        "</div>" +
        '<div class="di-score-stack">' + hotBadge + scoreBadge(item) + "</div>" +
      "</div>" +
      chipsHtml(item) +
      '<div class="di-stats">' +
        "<span>Median reviews <b>" + esc(num(item.median_reviews)) + "</b></span>" +
        "<span>Median price <b>" + esc(money(item.median_price)) + "</b></span>" +
        "<span>Max pages <b>" + esc(num(item.max_pages)) + "</b></span>" +
        (item.sample ? "<span>Top listings read <b>" + esc(String(item.sample)) + "</b></span>" : "") +
      "</div>" +
      note +
      '<details class="di-more"' + (open ? " open" : "") + "><summary>Top-5 competitor breakdown</summary>" + top5Html(item) +
        (when ? '<p class="di-note">Saved ' + esc(String(when)) + (item.source ? " · " + esc(item.source) : "") + "</p>" : "") +
      "</details>" +
      '<div class="di-actions">' +
        '<button type="button" class="btn btn-primary btn-sm" data-queue="' + esc(item.term || "") + '" data-g="' + esc(item.grade || "") + '">Queue</button>' +
      "</div>" +
    "</article>";
  }

  function filteredGaps() {
    let items = ((state.feed && state.feed.items) || []).slice();
    items = items.filter(it => {
      if (state.gapSort === "open" && it.already_built) return false;
      if (state.gapFilter === "seasonal") return !!it.is_seasonal_hot;
      if (state.gapFilter === "easy") return (it.beatable_score || 0) >= 70;
      if (state.gapFilter === "keys") return (it.gaps && it.gaps.no_answer_key > 0) || (it.chips || []).some(c => /answer keys/i.test(c));
      if (state.gapFilter === "moat") return it.median_reviews != null && it.median_reviews < 25;
      if (state.gapFilter === "prep") return (it.gaps && it.gaps.prep_heavy > 0) || (it.chips || []).some(c => /prep|craft|digital/i.test(c));
      if (state.gapFilter === "unbuilt") return !it.already_built;
      return true;
    });

    items.sort((a, b) => {
      const ba = a.buildable ? 1 : 0;
      const bb = b.buildable ? 1 : 0;
      if (bb !== ba) return bb - ba;
      if (state.gapSort === "easy") {
        return (b.beatable_score || 0) - (a.beatable_score || 0) || (b.hot_now_score || 0) - (a.hot_now_score || 0);
      }
      if (state.gapSort === "demand") {
        const da = (a.result_count || 0) + (a.median_reviews || 0) * 10;
        const db = (b.result_count || 0) + (b.median_reviews || 0) * 10;
        return db - da || (b.hot_now_score || 0) - (a.hot_now_score || 0);
      }
      // "hot" and "open" both sort by hot_now_score desc
      return (b.hot_now_score || 0) - (a.hot_now_score || 0) || (b.beatable_score || 0) - (a.beatable_score || 0);
    });
    return items;
  }

  function renderFeed() {
    const box = $("#diFeed");
    const rows = filteredGaps();
    const meta = $("#diFeedMeta");
    const total = (state.feed && state.feed.total) || 0;
    meta.textContent = rows.length + " shown · " + total + " cached TpT opportunities" +
      (state.feed && state.feed.cached_at ? " · updated " + state.feed.cached_at : "");
    if (!rows.length) {
      box.innerHTML = '<div class="di-empty">No cached opportunities match this filter. Try scanning a keyword live above!</div>';
      return;
    }
    box.innerHTML = rows.slice(0, 80).map(it => gapCard(it, false)).join("");
  }

  async function loadFeed() {
    try {
      state.feed = await api("/api/discover/blue-ocean");
      if (state.feed && state.feed.create_now_count) {
        setCreateNowBadge(state.feed.create_now_count);
      }
      renderFeed();
    } catch (e) {
      $("#diFeed").innerHTML = '<p class="muted">Could not load untapped gaps: ' + esc(e.message || e) + "</p>";
    }
  }

  $("#diSortBar").addEventListener("click", e => {
    const b = e.target.closest("[data-sort]");
    if (!b) return;
    state.gapSort = b.dataset.sort;
    $("#diSortBar").querySelectorAll(".di-sort-pill").forEach(x => x.classList.toggle("on", x === b));
    renderFeed();
  });

  $("#diFilters").addEventListener("click", e => {
    const b = e.target.closest("[data-f]");
    if (!b) return;
    state.gapFilter = b.dataset.f;
    $("#diFilters").querySelectorAll(".di-pill").forEach(x => x.classList.toggle("on", x === b));
    renderFeed();
  });

  $("#diScanBtn").addEventListener("click", async () => {
    const term = $("#diTerm").value;
    const grade = $("#diGrade").value;
    const btn = $("#diScanBtn");
    btn.disabled = true;
    const item = await runScan(term, grade, $("#diScanResult"));
    btn.disabled = false;
    if (!item) return;
    $("#diScanResult").innerHTML = gapCard(item, true);
    state.feed = null;
    state.roadmap = null;
    await loadFeed();
  });

  gapsEl.addEventListener("click", e => {
    const q = e.target.closest("[data-queue]");
    if (q) queue(q.dataset.queue, q.dataset.g);
  });

  /* ── Initialize on Store Roadmap ───────────────────────────────────────── */
  showTab("roadmap");
})();
