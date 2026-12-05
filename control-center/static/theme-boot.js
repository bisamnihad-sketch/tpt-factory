/* Runs before first paint so the shell never flashes the wrong theme. */
(function () {
  var t = null;
  try { t = localStorage.getItem("ow.theme"); } catch (e) {}
  if (t !== "light" && t !== "dark") { t = "light"; }
  document.documentElement.setAttribute("data-theme", t);
})();
