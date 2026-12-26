/* A/B test readout and funnel screens. Text only (no innerHTML). */
(() => {
  const anchor = document.getElementById("statsBox") || document.getElementById("toolsBox") || document.getElementById("analysisCard");
  if (!anchor || typeof api !== "function") return;
  const mk = (tag, text, cls) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = text; if (cls) n.className = cls; return n; };
  const project = () => (document.getElementById("analysisProjects") || {}).value;
  const actor = () => ((document.getElementById("actor") || {}).value || "").trim();
  const base = () => "/api/analysis/projects/" + encodeURIComponent(project());
  const box = mk("details", undefined, "topgap"); box.id = "abBox";
  const note = mk("p", "", "subtle"); note.setAttribute("aria-live", "polite");
  const mode = mk("select"); mode.setAttribute("aria-label", "Analysis");
  [["ab", "A/B test readout: did the new version win?"], ["funnel", "Funnel: where do people drop off?"]].forEach(([v, t]) => { const o = mk("option", t); o.value = v; mode.append(o); });
  const table = mk("select"); table.setAttribute("aria-label", "Table");
  const form = mk("div"); const out = mk("div");
  const approve = mk("input"); approve.type = "checkbox";
  const approveLabel = mk("label"); approveLabel.append(approve, document.createTextNode(" I reviewed the table profile and approve it for analysis"));
  const go = mk("button", "Run"); go.type = "button";
  let setup = null; let ui = {};
  const cols = () => { const t = setup.tables.find((x) => x.table === table.value); return t ? t.columns : []; };
  const find = (id) => cols().find((c) => c.id === id);
  const sel = (label, filter, optional) => { const s = mk("select"); s.setAttribute("aria-label", label); if (optional) { const o = mk("option", "(none)"); o.value = ""; s.append(o); } cols().filter(filter).forEach((c) => { const o = mk("option", c.name); o.value = c.id; s.append(o); }); return s; };
  const labelled = (text, el) => { const w = mk("div"); w.append(mk("p", text, "subtle"), el); return w; };
  const draw = () => {
    form.textContent = ""; ui = {}; if (!setup) return;
    if (mode.value === "ab") {
      ui.group = sel("Group column", (c) => c.group_like); ui.control = mk("select"); ui.control.setAttribute("aria-label", "Control group");
      const fill = () => { ui.control.textContent = ""; const c = find(ui.group.value); ((c && c.values) || []).forEach((v) => { const o = mk("option", v); o.value = v; ui.control.append(o); }); };
      ui.group.onchange = fill; fill();
      ui.user = sel("User column", (c) => true, true);
      ui.metric = sel("Main metric", (c) => c.number || c.binary);
      ui.better = mk("select"); ui.better.setAttribute("aria-label", "Better means");
      [["higher", "Higher is better"], ["lower", "Lower is better"]].forEach(([v, t]) => { const o = mk("option", t); o.value = v; ui.better.append(o); });
      ui.guard = mk("div"); ui.guards = [];
      cols().filter((c) => c.number || c.binary).forEach((c) => { const i = mk("input"); i.type = "checkbox"; i.value = c.id; const l = mk("label"); l.append(i, document.createTextNode(" " + c.name + "  ")); ui.guard.append(l); ui.guards.push(i); });
      ui.date = sel("Date column", (c) => true, true); ui.fmt = mk("select"); ui.fmt.setAttribute("aria-label", "Date layout");
      [["iso", "Year-month-day"], ["dmy", "Day first"], ["mdy", "Month first"]].forEach(([v, t]) => { const o = mk("option", t); o.value = v; ui.fmt.append(o); });
      ui.segment = sel("Segment column", (c) => c.distinct >= 2 && c.distinct <= 8, true);
      form.append(labelled("Group column (which version each user saw)", ui.group), labelled("Control group (the old version)", ui.control), labelled("User column (leave empty if every row is one user)", ui.user),
        labelled("Main metric", ui.metric), ui.better, labelled("Guardrail metrics that must not get worse (tick any; the main metric is ignored)", ui.guard),
        labelled("Date column (optional, to check whether the effect fades)", ui.date), ui.fmt, labelled("Compare by group of users (optional, exploratory)", ui.segment));
    } else {
      ui.user = sel("User column", (c) => true, true); ui.steps = [];
      const w = mk("div"); w.append(mk("p", "Number the yes/no columns in the order people go through them (1, 2, 3…). Leave others empty.", "subtle"));
      cols().filter((c) => c.binary).forEach((c) => { const n = mk("input"); n.type = "number"; n.min = 1; n.max = 8; n.style.width = "4em"; n.setAttribute("aria-label", "Step number for " + c.name); const l = mk("label"); l.append(n, document.createTextNode(" " + c.name + "  ")); w.append(l); ui.steps.push([c.id, n]); });
      form.append(labelled("User column (leave empty if every row is one person)", ui.user), w);
    }
  };
  const show = (e) => {
    out.textContent = "";
    out.append(mk("p", "Numbers: " + e.verification.status + (e.verification.status === "VERIFIED" ? " (re-checked a second way)" : " — do not rely on this result")));
    e.findings.forEach((f) => { out.append(mk("h4", f.title), mk("p", f.text)); f.options.forEach((o) => out.append(mk("p", o.label + ": " + o.text, "subtle"))); });
    (e.honesty || []).forEach((h) => out.append(mk("p", h, "subtle")));
  };
  const cfg = () => {
    const t = table.value;
    if (mode.value === "funnel") {
      const steps = ui.steps.filter(([, n]) => n.value).sort((a, b) => Number(a[1].value) - Number(b[1].value)).map(([id]) => id);
      return { path: "/funnel/run", config: { table: t, steps, user: ui.user.value || null } };
    }
    const m = find(ui.metric.value);
    const c = { table: t, group: ui.group.value, control: ui.control.value, user: ui.user.value || null,
      primary: { column: m.id, kind: m.binary ? "binary" : "number", better: ui.better.value },
      guardrails: ui.guards.filter((g) => g.checked && g.value !== m.id).map((g) => ({ column: g.value, kind: find(g.value).binary ? "binary" : "number", better: "higher" })),
      date: ui.date.value || null, date_format: ui.date.value ? ui.fmt.value : null, segment: ui.segment.value || null };
    return { path: "/experiment/run", config: c };
  };
  go.onclick = async () => {
    try {
      if (!project()) throw Error("Create or open a project first.");
      if (!actor()) throw Error("Enter your name as the reviewer first.");
      note.textContent = "Working…"; go.disabled = true;
      const c = cfg();
      const e = await api(base() + c.path, { method: "POST", body: JSON.stringify({ actor: actor(), confirmed: true, approve_versions: approve.checked, config: c.config }) });
      note.textContent = ""; show(e);
    } catch (err) { note.textContent = err.message; } finally { go.disabled = false; }
  };
  const load = async () => {
    try {
      if (!project()) { note.textContent = "Create or open a project first."; return; }
      setup = await api(base() + "/experiment/setup"); table.textContent = "";
      setup.tables.forEach((t) => { const o = mk("option", t.table); o.value = t.table; table.append(o); });
      note.textContent = setup.approvals_needed ? "A table version still needs approval; tick the box below." : ""; draw();
    } catch (err) { note.textContent = err.message; }
  };
  mode.onchange = draw; table.onchange = draw;
  box.append(mk("summary", "A/B tests and funnels"), mk("p", "Check whether a new version really won, or see where people drop off. The readout refuses to name a winner when the test itself cannot be trusted.", "subtle"), note, mode, table, form, approveLabel, go, out);
  anchor.after(box);
  box.addEventListener("toggle", () => { if (box.open) load(); });
})();
