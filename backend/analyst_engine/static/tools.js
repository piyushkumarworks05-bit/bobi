/* Sign-off, refresh/swap and alerts. Text only (no innerHTML). */
(() => {
  const anchor = document.getElementById("briefingBox") || document.getElementById("analysisCard");
  if (!anchor || typeof api !== "function") return;
  const mk = (tag, text, cls) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = text; if (cls) n.className = cls; return n; };
  const project = () => (document.getElementById("analysisProjects") || {}).value;
  const actor = () => ((document.getElementById("actor") || {}).value || "").trim();
  const base = () => "/api/analysis/projects/" + encodeURIComponent(project());
  const box = mk("details", undefined, "topgap"); box.id = "toolsBox";
  const note = mk("p", "", "subtle"); note.setAttribute("aria-live", "polite");
  const say = (t) => { note.textContent = t || ""; };
  const post = (path, body, method) => api(path, { method: method || "POST", body: JSON.stringify(body || {}) });
  const need = () => { if (!project()) throw Error("Create or open a project first."); if (!actor()) throw Error("Enter your name as the reviewer first."); };
  const guard = (fn) => async () => { try { say("Working…"); await fn(); } catch (e) { say(e.message); } };

  // ----- sign-off -----
  const review = mk("div"); const state = mk("p");
  const reviewNote = mk("input"); reviewNote.maxLength = 500; reviewNote.setAttribute("aria-label", "Note for the sign-off");
  reviewNote.placeholder = "Note (required when sending back)";
  const names = { not_requested: "Nobody has asked for a sign-off yet.", requested: "Waiting for a second person to check it.", approved: "Approved.", changes_requested: "Sent back with changes requested.", stale: "The briefing was run again since the last sign-off. Ask again.", no_briefing: "Run the briefing first." };
  const refreshState = async () => {
    const r = await api(base() + "/briefing/review");
    state.textContent = (names[r.status] || r.status) + (r.requested_by ? " Asked by " + r.requested_by + "." : "") + (r.decided_by ? " Decided by " + r.decided_by + (r.decision_note ? ": " + r.decision_note : ".") : "");
  };
  const b = (text, fn) => { const x = mk("button", text); x.type = "button"; x.onclick = guard(async () => { need(); await fn(); say("Done."); await refreshState(); }); return x; };
  review.append(mk("h4", "Second-person sign-off"), mk("p", "One person asks for the briefing to be checked; a different person approves it or sends it back.", "subtle"), state, reviewNote,
    b("Ask for sign-off", () => post(base() + "/briefing/review/request", { actor: actor(), note: reviewNote.value })),
    b("Approve", () => post(base() + "/briefing/review/decision", { actor: actor(), approve: true, note: reviewNote.value })),
    b("Send back", () => post(base() + "/briefing/review/decision", { actor: actor(), approve: false, note: reviewNote.value })));

  // ----- refresh and swap -----
  const fresh = mk("div"); const pick = mk("select"); pick.setAttribute("aria-label", "Table to refresh");
  const result = mk("p"); let found = null;
  const loadTables = async () => {
    pick.textContent = "";
    const ps = await api("/api/analysis/projects"); const p = ps.find((x) => x.id === project());
    Object.entries((p && p.tables) || {}).forEach(([alias, ds]) => { const o = mk("option", alias); o.value = alias + "|" + ds; pick.append(o); });
  };
  const rb = mk("button", "Download the link again"); rb.type = "button";
  const sb = mk("button", "Swap into this project"); sb.type = "button"; sb.hidden = true;
  rb.onclick = guard(async () => {
    if (!project()) throw Error("Create or open a project first.");
    const [alias, ds] = pick.value.split("|");
    const r = await post("/api/datasets/" + encodeURIComponent(ds) + "/refresh");
    found = { alias, id: r.new_dataset_id, same: r.same_columns };
    result.textContent = (r.unchanged_file ? "The file has not changed. " : "") + "Rows " + r.rows_before + " → " + r.rows_after + ". " +
      (r.same_columns ? "Same columns." : "Columns changed (added: " + (r.columns_added.join(", ") || "none") + "; removed: " + (r.columns_removed.join(", ") || "none") + ").");
    sb.hidden = !r.same_columns || r.unchanged_file; say(r.same_columns ? "Review the new table, approve it, then swap." : "Columns changed, so it cannot be swapped in. Create a new project instead.");
  });
  sb.onclick = guard(async () => {
    need(); if (!found) throw Error("Download the link again first.");
    if (!confirm("Replace the table '" + found.alias + "' with the new download? The old version stays in the audit trail.")) { say(""); return; }
    await post(base() + "/tables/" + encodeURIComponent(found.alias) + "/replace", { dataset_id: found.id, actor: actor(), confirmed: true });
    say("Swapped. Reloading…"); setTimeout(() => location.reload(), 1000);
  });
  fresh.append(mk("h4", "Refresh a table from its link"), mk("p", "Only tables imported with 'Remember this link'. A refresh makes a new copy; nothing changes until you swap it in.", "subtle"), pick, rb, sb, result);

  // ----- alerts -----
  const alerts = mk("div"); const list = mk("ul");
  const showAlerts = async () => {
    const r = await api("/api/alerts"); list.textContent = "";
    if (!r.alerts.length) list.append(mk("li", "No open alerts."));
    r.alerts.forEach((a) => {
      const li = mk("li", a.created_at.slice(0, 16).replace("T", " ") + " — " + a.reason + " ");
      const x = mk("button", "Mark as seen"); x.type = "button";
      x.onclick = guard(async () => { if (!actor()) throw Error("Enter your name as the reviewer first."); await post("/api/alerts/" + encodeURIComponent(a.id) + "/acknowledge", { actor: actor() }); await showAlerts(); say(""); });
      li.append(x); list.append(li);
    });
  };
  alerts.append(mk("h4", "Alerts from scheduled refreshes"), list);

  const intro = mk("summary", "Sign-off, refresh and alerts");
  box.append(intro, note, review, fresh, alerts);
  anchor.after(box);
  box.addEventListener("toggle", () => { if (box.open) { guard(async () => { await loadTables(); await refreshState(); await showAlerts(); say(""); })(); } });
})();
