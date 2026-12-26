/* Relationships: correlation, what moves together with a metric, group comparison, unusual values. Text only (no innerHTML). */
(() => {
  const anchor = document.getElementById("toolsBox") || document.getElementById("briefingBox") || document.getElementById("analysisCard");
  if (!anchor || typeof api !== "function") return;
  const mk = (tag, text, cls) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = text; if (cls) n.className = cls; return n; };
  const project = () => (document.getElementById("analysisProjects") || {}).value;
  const actor = () => ((document.getElementById("actor") || {}).value || "").trim();
  const base = () => "/api/analysis/projects/" + encodeURIComponent(project());
  const box = mk("details", undefined, "topgap"); box.id = "statsBox";
  const note = mk("p", "", "subtle"); note.setAttribute("aria-live", "polite");
  const form = mk("div"); const out = mk("div");
  const mode = mk("select"); mode.setAttribute("aria-label", "Analysis");
  [["correlations", "Which columns move together? (correlation)"], ["drivers", "What goes with this metric? (regression)"], ["compare", "Do groups differ? (t-test, ANOVA, chi-square)"], ["outliers", "Unusual values"]].forEach(([v, t]) => { const o = mk("option", t); o.value = v; mode.append(o); });
  const table = mk("select"); table.setAttribute("aria-label", "Table");
  const approve = mk("input"); approve.type = "checkbox";
  const approveLabel = mk("label"); approveLabel.append(approve, document.createTextNode(" I reviewed the table profile and approve it for analysis"));
  const go = mk("button", "Run analysis"); go.type = "button";
  let setup = null; let controls = {};
  const cols = () => { const t = setup.tables.find((x) => x.table === table.value); return t ? t.columns : []; };
  const colSelect = (label, filter, optional) => { const s = mk("select"); s.setAttribute("aria-label", label); if (optional) { const n = mk("option", "(none)"); n.value = ""; s.append(n); } cols().filter(filter).forEach((c) => { const o = mk("option", c.name); o.value = c.id; s.append(o); }); return s; };
  const checks = (label, filter) => {
    const w = mk("div"); w.append(mk("p", label, "subtle")); const boxes = [];
    cols().filter(filter).forEach((c) => { const i = mk("input"); i.type = "checkbox"; i.value = c.id; const l = mk("label"); l.append(i, document.createTextNode(" " + c.name + "  ")); w.append(l); boxes.push(i); });
    w.boxes = boxes; return w;
  };
  const isNum = (c) => c.number || c.binary; const isCat = (c) => c.category;
  const draw = () => {
    form.textContent = ""; controls = {};
    if (!setup) return;
    const m = mode.value;
    if (m === "correlations" || m === "outliers") { controls.cols = checks("Number columns (pick " + (m === "correlations" ? "two or more" : "one or more") + ")", (c) => c.number); form.append(controls.cols); }
    if (m === "drivers") {
      controls.target = colSelect("Metric to explain", (c) => isNum(c));
      controls.preds = checks("Columns to compare against it (up to eight)", (c) => c.number || c.category);
      controls.ia = colSelect("Does the link with this column depend on another? First column", (c) => c.number, true);
      controls.ib = colSelect("Second column", (c) => c.number, true);
      form.append(mk("p", "Metric to explain", "subtle"), controls.target, controls.preds,
        mk("p", "Optional: test whether the effect of one number column changes with another (both must be ticked above)", "subtle"), controls.ia, controls.ib);
    }
    if (m === "compare") {
      controls.value = colSelect("Column to compare", (c) => c.number || c.category); controls.group = colSelect("Split by (groups)", (c) => c.category);
      form.append(mk("p", "Column to compare", "subtle"), controls.value, mk("p", "Split by", "subtle"), controls.group);
    }
  };
  const find = (id) => cols().find((c) => c.id === id);
  const config = () => {
    const m = mode.value; const t = table.value;
    if (m === "correlations" || m === "outliers") return { table: t, columns: controls.cols.boxes.filter((b) => b.checked).map((b) => b.value) };
    if (m === "drivers") {
      const tc = find(controls.target.value);
      return { table: t, target: tc.id, target_kind: tc.binary && !tc.number ? "binary" : (tc.binary && tc.distinct <= 2 ? "binary" : "number"),
        predictors: controls.preds.boxes.filter((b) => b.checked && b.value !== tc.id).map((b) => ({ column: b.value, kind: find(b.value).number ? "number" : "category" })),
        interactions: controls.ia.value && controls.ib.value ? [[controls.ia.value, controls.ib.value]] : [] };
    }
    const v = find(controls.value.value);
    return { table: t, value: v.id, value_kind: v.number && !v.binary ? "number" : (v.number && v.distinct > 2 ? "number" : "category"), group: controls.group.value };
  };
  const show = (e) => {
    out.textContent = "";
    out.append(mk("p", "Numbers: " + e.verification.status + (e.verification.status === "VERIFIED" ? " (re-checked a second way)" : " — do not rely on this result")));
    e.findings.forEach((f) => {
      out.append(mk("h4", f.title), mk("p", f.text));
      f.options.forEach((o) => out.append(mk("p", o.label + ": " + o.text, "subtle")));
    });
    out.append(mk("p", e.note, "subtle"));
    const a = mk("a", "Open the report"); a.href = base() + "/stats/" + encodeURIComponent(e.mode) + "/report.html"; a.target = "_blank"; a.rel = "noopener"; out.append(a);
  };
  go.onclick = async () => {
    try {
      if (!project()) throw Error("Create or open a project first.");
      if (!actor()) throw Error("Enter your name as the reviewer first.");
      note.textContent = "Working…"; go.disabled = true;
      const e = await api(base() + "/stats/run", { method: "POST", body: JSON.stringify({ actor: actor(), confirmed: true, approve_versions: approve.checked, mode: mode.value, config: config() }) });
      note.textContent = ""; show(e);
    } catch (err) { note.textContent = err.message; } finally { go.disabled = false; }
  };
  const load = async () => {
    try {
      if (!project()) { note.textContent = "Create or open a project first."; return; }
      setup = await api(base() + "/stats/setup"); table.textContent = "";
      setup.tables.forEach((t) => { const o = mk("option", t.table); o.value = t.table; table.append(o); });
      note.textContent = setup.approvals_needed ? "A table version still needs approval; tick the box below." : ""; draw();
    } catch (err) { note.textContent = err.message; }
  };
  mode.onchange = draw; table.onchange = draw;
  box.append(mk("summary", "Relationships and statistics"), mk("p", "Find which columns move together, what goes with a metric, whether groups differ, and unusual values. Results show links, never causes.", "subtle"), note, mode, table, form, approveLabel, go, out);
  anchor.after(box);
  box.addEventListener("toggle", () => { if (box.open) load(); });
})();
