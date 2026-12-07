(function () {
  "use strict";
  var nativeFetch = window.fetch.bind(window);
  var panel = null;
  var hadSession = false;

  function el(tag, attrs, text) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) { node.setAttribute(k, attrs[k]); });
    if (text) node.textContent = text;
    return node;
  }

  function showLogin(message) {
    // Never overwrite a message the person is looking at (e.g. "Incorrect password").
    if (panel) return;
    panel = el("div", { role: "dialog", "aria-modal": "true", "aria-label": "Sign in",
      style: "position:fixed;inset:0;background:#0c1018;z-index:9999;display:flex;align-items:center;justify-content:center;padding:16px" });
    var form = el("form", { style: "background:#161d2b;border:1px solid #2a3550;border-radius:12px;padding:24px;width:min(380px,100%);color:#e5eaf4" });
    form.appendChild(el("h2", { style: "margin:0 0 4px" }, "Sign in"));
    form.appendChild(el("p", { style: "margin:0 0 16px;color:#9fb0cc" }, "Your data is private to your account."));
    var u = el("input", { id: "authUser", autocomplete: "username", required: "", style: "width:100%;margin:4px 0 12px;padding:10px;border-radius:7px;border:1px solid #2a3550;background:#0c1018;color:#e5eaf4" });
    var pw = el("input", { id: "authPass", type: "password", autocomplete: "current-password", required: "", style: "width:100%;margin:4px 0 12px;padding:10px;border-radius:7px;border:1px solid #2a3550;background:#0c1018;color:#e5eaf4" });
    var l1 = el("label", { for: "authUser" }, "Username");
    var l2 = el("label", { for: "authPass" }, "Password");
    var err = el("p", { role: "alert", style: "color:#ff9b9b;min-height:1.2em;margin:0 0 8px" }, message || "");
    var btn = el("button", { type: "submit" }, "Sign in");
    [l1, u, l2, pw, err, btn].forEach(function (n) { form.appendChild(n); });
    form.onsubmit = function (event) {
      event.preventDefault();
      btn.disabled = true;
      nativeFetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Review-Intent": "local-review" },
        body: JSON.stringify({ username: u.value, password: pw.value })
      }).then(function (r) { return r.json().then(function (v) { return { ok: r.ok, v: v }; }); })
        .then(function (res) {
          if (res.ok) { location.reload(); return; }
          err.textContent = res.v.error || "Could not sign in.";
          btn.disabled = false;
        }).catch(function () { err.textContent = "Network error. Try again."; btn.disabled = false; });
    };
    panel.appendChild(form);
    document.body.appendChild(panel);
    u.focus();
  }

  function showUser(user) {
    var bar = el("div", { style: "position:fixed;top:8px;right:12px;z-index:50;font-size:12px;color:#9fb0cc;display:flex;gap:8px;align-items:center" });
    bar.appendChild(el("span", {}, "Signed in as " + user.username));
    var out = el("button", { type: "button", class: "secondary", style: "padding:4px 10px" }, "Sign out");
    out.onclick = function () {
      nativeFetch("/api/auth/logout", { method: "POST", headers: { "X-Review-Intent": "local-review" } })
        .then(function () { location.reload(); });
    };
    bar.appendChild(out);
    document.body.appendChild(bar);
  }

  window.fetch = function () {
    return nativeFetch.apply(null, arguments).then(function (response) {
      if (response.status === 401) {
        response.clone().json().then(function (v) {
          if (v && v.login_required) showLogin(hadSession ? "Your session ended. Sign in again." : "");
        }).catch(function () {});
      }
      return response;
    });
  };

  function start() {
    nativeFetch("/api/auth/status").then(function (r) { return r.json(); }).then(function (s) {
      if (!s.login_required) return;
      if (s.user) { hadSession = true; showUser(s.user); } else showLogin("");
    }).catch(function () {});
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
