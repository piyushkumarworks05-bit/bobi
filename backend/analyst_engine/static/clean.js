/* Guided cleaning: review what looks wrong, preview it, then approve. Text only (no innerHTML). */
(() => {
  const anchor = document.getElementById("analysisCard") || document.getElementById("upload");
  if (!anchor || typeof api !== "function") return;
  const mk = (tag, text, cls) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = text; if (cls) n.className = cls; return n; };
  const actor = () => ((document.getElementById("actor") || {}).value || "").trim();
  const box = mk("details", undefined, "topgap"); box.id = "cleanBox";
  const note = mk("p", "", "subtle"); note.setAttribute("aria-live", "polite");
  const pick = mk("select"); pick.setAttribute("aria-label", "Dataset to clean");
  const dayFirst = mk("select"); dayFirst.setAttribute("aria-label", "Date order");
  const list = mk("div"); const out = mk("div");
  const preview = mk("button", "Preview the changes"); preview.type = "button";
  const apply = mk("button", "Approve and apply"); apply.type = "button"; apply.hidden = true;
  let plan = null; let proposal = null; const checks = [];
  const load = async () => {
    try {
      note.textContent = "Looking at the data…"; list.textContent = ""; out.textContent = ""; apply.hidden = true; checks.length = 0; proposal = null;
      plan = await api("/api/datasets/" + encodeURIComponent(pick.value) + "/autoclean?day_first=" + dayFirst.value);
      note.textContent = plan.items.length ? plan.items.length + " things to review. Nothing changes until you approve." : "Nothing looks wrong. No cleaning needed.";
      plan.items.forEach((it) => {
        const row = mk("div"); const cb = mk("input"); cb.type = "checkbox"; cb.checked = it.default_selected; cb.value = it.id;
        const label = mk("label"); label.append(cb, document.createTextNode(" " + it.title + " (" + it.rows_affected + " rows" + (it.risk === "check" ? ", please check" : "") + ")"));
        row.append(label, mk("p", it.why + (it.note ? " " + it.note : ""), "subtle"));
        if (it.examples.length) row.append(mk("p", "For example: " + it.examples.map((e) => e.before + " → " + e.after).join("; "), "subtle"));
        list.append(row); checks.push(cb);
      });
      (plan.questions || []).forEach((q) => { note.textContent += " " + q.question + " (detected: " + q.detected + ")"; });
    } catch (e) { note.textContent = e.message; }
  };
  const selected = () => checks.filter((c) => c.checked).map((c) => c.value);
  preview.onclick = async () => {
    try {
      if (!plan) throw Error("Pick a dataset first.");
      note.textContent = "Building the preview…"; apply.hidden = true;
      const s = await api("/api/datasets/" + encodeURIComponent(pick.value) + "/autoclean/steps", { method: "POST", body: JSON.stringify({ item_ids: selected(), base_version: plan.base_version, day_first: dayFirst.value === "true" }) });
      proposal = await api("/api/datasets/" + encodeURIComponent(pick.value) + "/proposals", { method: "POST", body: JSON.stringify({ base_version: s.base_version, steps: s.steps }) });
      out.textContent = "";
      proposal.steps.forEach((st, i) => out.append(mk("p", (i + 1) + ". " + st.step.reason + " — " + st.rows_affected + " rows changed.")));
      note.textContent = "This is a preview. Nothing has been changed yet."; apply.hidden = false;
    } catch (e) { note.textContent = e.message; }
  };
  apply.onclick = async () => {
    try {
      if (!actor()) throw Error("Enter your name as the reviewer first.");
      if (!proposal || !confirm("Apply these changes as a new version? You can restore the earlier version any time.")) return;
      await api("/api/proposals/" + encodeURIComponent(proposal.proposal_id) + "/decision", { method: "POST", body: JSON.stringify({ decision: "apply", actor: actor(), confirmed: true }) });
      note.textContent = "Applied as a new version. Reloading…"; setTimeout(() => location.reload(), 1000);
    } catch (e) { note.textContent = e.message; }
  };
  [["true", "Dates like 05/06/2026 are day first (5 June)"], ["false", "Dates like 05/06/2026 are month first (6 May)"]].forEach(([v, t]) => { const o = mk("option", t); o.value = v; dayFirst.append(o); });
  dayFirst.onchange = load; pick.onchange = load;
  box.append(mk("summary", "Clean this data (guided)"), mk("p", "Finds amounts written as text, mixed date layouts, repeated rows, total rows and spelling variants, and proposes a fix for each. You choose what to apply.", "subtle"), note, pick, dayFirst, list, preview, apply, out);
  anchor.after(box);
  box.addEventListener("toggle", async () => {
    if (!box.open) return;
    try {
      const ds = await api("/api/datasets"); pick.textContent = "";
      ds.forEach((d) => { const o = mk("option", (d.filename || d.table || d.dataset_id) + " — " + d.dataset_id.slice(0, 6)); o.value = d.dataset_id; pick.append(o); });
      if (ds.length) await load(); else note.textContent = "Import a file first.";
    } catch (e) { note.textContent = e.message; }
  });
})();
