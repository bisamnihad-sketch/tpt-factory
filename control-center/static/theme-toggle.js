/* Rail theme button: persisted, independent of app.js boot order. */
(function () {
  var btn = document.getElementById("themeBtn");
  if (!btn) return;
  btn.addEventListener("click", function () {
    var now = document.documentElement.getAttribute("data-theme") === "light" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", now);
    try { localStorage.setItem("ow.theme", now); } catch (e) {}
    document.dispatchEvent(new CustomEvent("ow:theme", { detail: now }));
  });
})();
