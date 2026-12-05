/* Rail theme button: persisted, independent of app.js boot order. */
(function () {
  var btn = document.getElementById("themeBtn");
  if (!btn) return;
  function sync() {
    var cur = document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
    var lbl = btn.querySelector(".theme-lbl");
    var ico = btn.querySelector(".theme-ico");
    if (lbl) lbl.textContent = cur === "dark" ? "Light mode" : "Dark mode";
    if (ico) ico.textContent = cur === "dark" ? "☀" : "☾";
    btn.setAttribute("aria-pressed", cur === "dark" ? "true" : "false");
  }
  sync();
  btn.addEventListener("click", function () {
    var now = document.documentElement.getAttribute("data-theme") === "light" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", now);
    try { localStorage.setItem("ow.theme", now); } catch (e) {}
    sync();
    document.dispatchEvent(new CustomEvent("ow:theme", { detail: now }));
  });
})();
