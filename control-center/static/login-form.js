/* Sign-in form: posts to /api/auth/login, shows the server's message, honours ?next=. */
(function () {
  var f = document.getElementById("f"), go = document.getElementById("go"),
      err = document.getElementById("err"), email = document.getElementById("email"),
      password = document.getElementById("password");
  if (!f) return;
  function show(msg) { err.textContent = msg; err.classList.add("on"); }
  f.addEventListener("submit", async function (e) {
    e.preventDefault();
    err.classList.remove("on");
    if (!email.value.trim() || !password.value) { return show("Enter your email and password."); }
    go.disabled = true; go.textContent = "Signing in…";
    try {
      var r = await fetch("/api/auth/login", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: email.value.trim(), password: password.value })
      });
      var d = {}; try { d = await r.json(); } catch (_) {}
      if (r.ok) {
        var next = new URLSearchParams(location.search).get("next") || "/";
        location.replace(/^\/(?!\/)/.test(next) ? next : "/");
        return;
      }
      if (r.status === 429) { show(d.error || "Too many tries. Wait 15 minutes and try again."); }
      else { show(d.error || "Could not sign in."); }
      password.value = "";
    } catch (x) {
      show("Network problem — check your connection and try again.");
    } finally {
      go.disabled = false; go.textContent = "Sign in";
    }
  });
})();
