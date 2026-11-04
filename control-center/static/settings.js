/* Settings → studio webhook. Owner-only: the server refuses everyone else. */
(function () {
  const OW = window.OW || (window.OW = {});
  const $ = s => document.querySelector(s);

  function say(msg, bad) {
    const el = $("#whState");
    if (!el) return;
    el.textContent = msg;
    el.className = "muted small" + (bad ? " bad" : "");
  }

  function fillBrand(p) {
    if (!p) return;
    const set = (id, v) => { const el = $(id); if (el && v) el.value = v; };
    set("#brName", p.store_name);
    set("#brHeader", p.header_color);
    set("#brStrip", p.strip_color);
    set("#brCoral", p.coral_header);
    set("#brCream", p.coral_cream);
  }

  async function loadBrand() {
    if (!OW.me || !$("#brName")) return;
    try { fillBrand((await OW.api("/api/brand")).profile); }
    catch (e) { /* the panel still works without a prefill */ }
  }

  async function load() {
    if (!OW.me || OW.me.role !== "owner") return;
    const url = $("#whUrl");
    if (!url) return;
    try {
      const w = await OW.api("/api/webhook");
      url.value = w.url || "";
      say(w.configured ? "Webhook saved and ready." : "No webhook yet.");
    } catch (e) {
      say(e.message || "Could not read the webhook.", true);
    }
  }

  function wire() {
    const save = $("#whSave");
    if (!save) return;
    save.addEventListener("click", async () => {
      save.disabled = true;
      say("Saving…");
      try {
        const w = await OW.api("/api/webhook", "POST", {
          url: ($("#whUrl").value || "").trim(),
          key: ($("#whKey").value || "").trim(),
        });
        $("#whKey").value = "";
        say(w.configured ? "Saved — the webhook is live." : "Saved, but no URL yet.", !w.configured);
      } catch (e) {
        say(e.message || "Save failed.", true);
      } finally {
        save.disabled = false;
      }
    });

    const test = $("#whTest");
    if (test) test.addEventListener("click", async () => {
      test.disabled = true;
      say("Sending a test…");
      try {
        const r = await OW.api("/api/webhook/test", "POST", {});
        if (r.ok) say("Test delivered (HTTP " + r.status + ").");
        else say("Test failed: " + (r.error || ("HTTP " + r.status)), true);
      } catch (e) {
        say(e.message || "Test failed.", true);
      } finally {
        test.disabled = false;
      }
    });

    const brSave = $("#brSave");
    if (brSave) brSave.addEventListener("click", async () => {
      brSave.disabled = true;
      const el = $("#brState");
      try {
        const saved = await OW.api("/api/brand", "POST", {
          store_name: ($("#brName").value || "").trim(),
          header_color: $("#brHeader").value,
          strip_color: $("#brStrip").value,
          coral_header: $("#brCoral").value,
          coral_cream: $("#brCream").value,
        });
        el.textContent = "Saved — your next build ships with this brand.";
        el.className = "muted small";
        if (saved && saved.profile) fillBrand(saved.profile);
      } catch (e) {
        el.textContent = e.message || "Save failed.";
        el.className = "muted small bad";
      } finally { brSave.disabled = false; }
    });

    document.addEventListener("ow:panel", e => { if (e.detail === "settings") { load(); loadBrand(); } });
    load(); loadBrand();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", wire);
  else wire();
})();
