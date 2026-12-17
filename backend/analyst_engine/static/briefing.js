/* Business briefing: confirm a few plain choices, then read verified findings. Text only (no innerHTML). */
(() => {
  const card = document.getElementById("analysisCard");
  if (!card || typeof api !== "function") return;
  const box = document.createElement("details");
  box.className = "topgap";
  box.id = "briefingBox";
  box.open = true;
  const summary = document.createElement("summary");
  summary.textContent = "Business briefing: what happened, what changed, and why";
  const intro = document.createElement("p");
  intro.textContent =
    "Answer a few plain questions about your business and which columns mean what. You get a short " +
    "briefing in plain language. Every number is calculated twice and checked. Suggestions are labelled " +
    "as options, never as facts.";
  const startBtn = document.createElement("button");
  startBtn.textContent = "Set up my briefing";
  const form = document.createElement("div");
  const out = document.createElement("div");
  out.setAttribute("aria-live", "polite");
  const note = document.createElement("p");
  note.className = "subtle";
  box.append(summary, intro, startBtn, note, form, out);
  const anchor = document.getElementById("quickBox") || document.getElementById("analysisApprovals");
  (anchor || card.firstElementChild).after(box);

  const project = () => (document.getElementById("analysisProjects") || {}).value;
  const actor = () => ((document.getElementById("actor") || {}).value || "").trim();
  const base = () => "/api/analysis/projects/" + encodeURIComponent(project());
  const say = (t) => { note.textContent = t || ""; };
  const mk = (tag, text, cls) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = text; if (cls) n.className = cls; return n; };

  function field(labelText, control, hint) {
    const wrap = mk("div");
    wrap.style.margin = "8px 0";
    const label = mk("label", labelText);
    label.style.display = "block";
    wrap.append(label, control);
    if (hint) wrap.append(mk("div", hint, "subtle"));
    return wrap;
  }
  function select(options, value, blank) {
    const s = document.createElement("select");
    if (blank) { const o = mk("option", blank); o.value = ""; s.append(o); }
    options.forEach(([v, t]) => { const o = mk("option", t); o.value = v; s.append(o); });
    s.value = value === null || value === undefined ? "" : value;
    return s;
  }
  function input(value, max) {
    const i = document.createElement("input");
    i.value = value || "";
    if (max) i.maxLength = max;
    return i;
  }

  let plan = null;
  function renderForm(p) {
    plan = p;
    form.replaceChildren();
    if (!p.tables.length) { form.append(mk("p", "This project has no tables yet.")); return; }
    const saved = p.saved;
    const ctx = saved ? saved.context : {};
    const name = input(ctx.business_name, 80);
    const type = select([["ecommerce_retail", "Online or retail sales"], ["services", "Services"], ["subscription", "Subscriptions"], ["finance", "Finance or lending"], ["other", "Something else"]], ctx.business_type || "other");
    const goal = select([["understand_performance", "Understand how the business is doing"], ["grow_revenue", "Grow revenue"], ["cut_costs", "Cut costs"], ["keep_customers", "Keep customers"]], ctx.goal || "understand_performance");
    const currency = input(ctx.currency, 8);
    currency.placeholder = "₹ or INR or $";
    const tableSel = select(p.tables.map((t) => [t.table, t.table + " (" + t.rows.toLocaleString() + " rows)"]), saved ? saved.mapping.table : p.tables[0].table);
    const mapBox = mk("div");
    const approve = document.createElement("input"); approve.type = "checkbox";
    const approveWrap = mk("label"); approveWrap.append(approve, document.createTextNode(" I reviewed the table profile and approve its latest version for analysis")); approveWrap.hidden = !p.approvals_needed.length;
    const confirm = document.createElement("input"); confirm.type = "checkbox";
    const confirmWrap = mk("label"); confirmWrap.append(confirm, document.createTextNode(" I checked these choices. Amounts will be used exactly as written, with no currency conversion."));
    const go = mk("button", "Confirm and build my briefing");
    go.disabled = true;
    confirm.onchange = () => { go.disabled = !confirm.checked; };
    form.append(
      field("Business name (optional)", name),
      field("Kind of business", type),
      field("Main goal", goal),
      field("Currency symbol or code (optional)", currency, "Only used as a label. Nothing is converted."),
      field("Which table?", tableSel),
      mapBox, approveWrap, confirmWrap, go,
    );
    let pick = {};
    function renderMap() {
      const t = p.tables.find((x) => x.table === tableSel.value);
      const s = saved && saved.mapping.table === t.table ? saved.mapping : t.suggested;
      mapBox.replaceChildren();
      const measure = select(t.measures.map((m) => [m.id, m.name]), s.measure, "Choose the amount column");
      const label = input(s.measure_label, 40);
      const kind = select([["money", "Money"], ["number", "A plain number"]], s.measure_kind || "money");
      const dateSel = select(t.dates.map((d) => [d.id, d.name]), s.date, "No date column");
      const fmtSel = select([["iso", "Year-month-day (2026-03-31)"], ["dmy", "Day/month/year (31/03/2026)"], ["mdy", "Month/day/year (03/31/2026)"]], s.date_format, "Choose how dates are written");
      const dimBox = mk("div");
      const dimChecks = t.dimensions.map((d) => {
        const c = document.createElement("input"); c.type = "checkbox"; c.value = d.id; c.checked = (s.dimensions || []).includes(d.id);
        const l = mk("label"); l.style.marginRight = "12px"; l.append(c, document.createTextNode(" " + d.name + " (" + d.distinct + " values)"));
        dimBox.append(l); return c;
      });
      const custSel = select((t.customers || []).map((c) => [c.id, c.name + " (" + c.distinct.toLocaleString() + " values)"]), s.customer, "No customer column");
      const linkBox = mk("div");
      const linkInfo = [];
      (p.link_suggestions || []).filter((x) => x.table === t.table).forEach((x) => {
        const r = x.report, head = mk("div", "Also use columns from \u201c" + x.right_table + "\u201d (looked up by key; rows are never added or repeated). " + r.matched.toLocaleString() + " of " + r.left_rows.toLocaleString() + " rows find a match" + (r.orphans ? "; " + r.orphans.toLocaleString() + " do not." : "."), "subtle");
        linkBox.append(head);
        const checks = x.dimensions.map((d) => {
          const c = document.createElement("input"); c.type = "checkbox"; c.value = d.id;
          const l = mk("label"); l.style.marginRight = "12px"; l.append(c, document.createTextNode(" " + d.name + " (" + d.distinct + " values)")); linkBox.append(l);
          return { c, d };
        });
        let accept = null;
        if (r.orphans) {
          accept = document.createElement("input"); accept.type = "checkbox";
          const l = mk("label"); l.style.display = "block"; l.append(accept, document.createTextNode(" I accept the " + r.orphans.toLocaleString() + " rows with no match; show them as \u201c(no match)\u201d."));
          linkBox.append(l);
        }
        linkInfo.push({ x, checks, accept });
      });
      const qty = select(t.quantities.map((q) => [q.id, q.name]).concat(t.measures.map((m) => [m.id, m.name]).filter(([id]) => !t.quantities.some((q) => q.id === id))), s.quantity, "No quantity column");
      const dateInfo = mk("div", "", "subtle");
      const upd = () => {
        const d = t.dates.find((x) => x.id === dateSel.value);
        fmtSel.disabled = !d;
        const names = { iso: "year-month-day", dmy: "day/month/year", mdy: "month/day/year" };
        dateInfo.textContent = d ? (d.format_default ? "All " + d.values_checked + " dates read as " + names[d.format_default] + "." : "The format is not obvious from the data (" + Object.keys(names).map((k) => d.format_matches[k] + " read as " + names[k]).join(", ") + "). Please choose it; it is not guessed.") : "";
      };
      dateSel.onchange = upd; upd();
      mapBox.append(
        field("Amount to analyse", measure, "For example revenue, sales or order value."),
        field("What to call it in the briefing", label, "Shown in sentences, such as 'revenue'."),
        field("Is it money?", kind),
        field("Date column", dateSel), field("How the dates are written", fmtSel), dateInfo,
        field("Break it down by (pick up to 3)", dimBox),
        ...(linkInfo.length ? [field("Other tables", linkBox)] : []),
        field("Quantity column (optional, enables units versus price)", qty),
        field("Customer column (optional, enables repeat-buyer analysis)", custSel, "Customers are counted, never named in reports."),
      );
      pick = { measure, label, kind, dateSel, fmtSel, dimChecks, qty, linkInfo, custSel };
    }
    tableSel.onchange = renderMap; renderMap();
    go.onclick = async () => {
      try {
        if (!actor()) throw Error("Enter your reviewer name above.");
        if (p.approvals_needed.length && !approve.checked) throw Error("Tick the approval box after reviewing the table.");
        const links = [], linkedDims = [];
        pick.linkInfo.forEach((li) => {
          const on = li.checks.filter((k) => k.c.checked);
          if (!on.length) return;
          on.forEach((k) => linkedDims.push(k.d.id));
          links.push({ right_table: li.x.right_table, left_key: li.x.left_key, right_key: li.x.right_key, columns: on.map((k) => k.d.column), accept_orphans: !!(li.accept && li.accept.checked) });
        });
        const dims = pick.dimChecks.filter((c) => c.checked).map((c) => c.value).concat(linkedDims);
        if (dims.length > 3) throw Error("Pick at most 3 columns to break the amount down by.");
        go.disabled = true; say("Checking your choices…");
        const body = {
          actor: actor(), confirmed: true, approve_versions: approve.checked,
          context: { business_name: name.value.trim(), business_type: type.value, goal: goal.value, currency: currency.value.trim() },
          mapping: { table: tableSel.value, measure: pick.measure.value, measure_label: pick.label.value.trim(), measure_kind: pick.kind.value, date: pick.dateSel.value || null, date_format: pick.dateSel.value ? (pick.fmtSel.value || null) : null, dimensions: dims, quantity: pick.qty.value || null, customer: pick.custSel.value || null, links },
        };
        await api(base() + "/briefing/confirm", { method: "POST", body: JSON.stringify(body) });
        say("Building the briefing and double-checking every number…");
        renderBriefing(await api(base() + "/briefing/run", { method: "POST", body: JSON.stringify({ actor: actor() }) }));
        say("");
      } catch (error) { say(error.message); go.disabled = !confirm.checked; }
    };
  }

  function renderBriefing(b) {
    out.replaceChildren();
    const badge = mk("p");
    const tag = mk("strong", b.verification.status);
    badge.append(tag, document.createTextNode(" " + (b.verification.status === "VERIFIED" ? "Every number was calculated twice by independent routes and both agree (" + b.verification.checks_run + " checks)." : b.verification.reason)));
    out.append(badge);
    b.findings.forEach((f) => {
      const d = mk("div"); d.style.margin = "14px 0";
      d.append(mk("h4", f.title), mk("p", f.text));
      f.options.forEach((o) => {
        const opt = mk("div"); opt.style.cssText = "margin:4px 0 0 14px;padding:6px 10px;background:rgba(138,164,189,.14);border-left:3px solid #8aa4bd;color:inherit";
        opt.append(mk("small", o.label), mk("div", o.text));
        d.append(opt);
      });
      out.append(d);
    });
    if (b.kpis.length) {
      const grid = mk("div"); grid.style.cssText = "display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px;margin:12px 0";
      b.kpis.forEach((k) => { const c = mk("div"); c.style.cssText = "border:1px solid rgba(138,164,189,.4);border-radius:8px;padding:8px"; const v = mk("div", k.display); v.style.fontSize = "1.2rem"; v.style.fontWeight = "600"; c.append(v, mk("div", k.label), mk("div", k.definition, "subtle")); grid.append(c); });
      out.append(grid);
    }
    const showNarrative = (n) => {
      narrativeBox.replaceChildren();
      if (!n) return;
      narrativeBox.append(mk("h4", "Summary"));
      if (!n.paragraphs.length) narrativeBox.append(mk("p", "The AI wording failed the number check, so nothing is shown (" + n.withheld.length + " paragraph(s) withheld).", "subtle"));
      n.paragraphs.forEach((p) => narrativeBox.append(mk("p", p.text)));
      narrativeBox.append(mk("p", n.label + " Sent to the AI provider: " + n.sent_to_provider, "subtle"));
    };
    const narrativeBox = mk("div");
    if (b.verification.status === "VERIFIED" && b.findings.length) {
      const wb = mk("button", b.narrative ? "Write the summary again with AI" : "Write a short summary with AI");
      wb.onclick = async () => {
        try {
          wb.disabled = true; say("Asking the AI provider to word the summary, then checking every number…");
          const r = await api(base() + "/briefing/narrative", { method: "POST", body: JSON.stringify({ actor: actor() }) });
          showNarrative(r.narrative); say("");
        } catch (error) { say(error.message); }
        wb.disabled = false;
      };
      out.append(wb, narrativeBox);
      showNarrative(b.narrative);
    }
    const links = mk("p");
    [["report.html", "Open the report"], ["report.pdf", "Download PDF"]].forEach(([path, text]) => {
      const a = mk("a", text); a.href = base() + "/briefing/" + path; a.target = "_blank"; a.rel = "noopener"; a.style.marginRight = "16px"; links.append(a);
    });
    out.append(links, mk("p", b.honesty.join(" "), "subtle"));
  }

  startBtn.onclick = async () => {
    try {
      if (!project()) throw Error("Create or open a project first.");
      say("Reading the tables…");
      renderForm(await api(base() + "/briefing/setup"));
      const last = await api(base() + "/briefing");
      if (last.schema) renderBriefing(last);
      say("");
    } catch (error) { say(error.message); }
  };
})();
