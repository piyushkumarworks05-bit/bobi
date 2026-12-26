/* Seasonality, customer groups and cohort retention. Text only (no innerHTML). */
(() => {
  const anchor = document.getElementById("abBox") || document.getElementById("statsBox") || document.getElementById("analysisCard");
  if (!anchor || typeof api !== "function") return;
  const mk = (tag, text, cls) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = text; if (cls) n.className = cls; return n; };
  const project = () => (document.getElementById("analysisProjects") || {}).value;
  const actor = () => ((document.getElementById("actor") || {}).value || "").trim();
  const base = () => "/api/analysis/projects/" + encodeURIComponent(project()) + "/briefing/patterns";
  const box = mk("details", undefined, "topgap"); box.id = "patternsBox";
  const note = mk("p", "", "subtle"); note.setAttribute("aria-live", "polite");
  const out = mk("div"); const go = mk("button", "Find patterns"); go.type = "button";
  const show = (r) => {
    out.textContent = "";
    if (r.exists === false) return;
    out.append(mk("p", "Numbers: " + r.verification.status + (r.verification.status === "VERIFIED" ? " (re-checked a second way)" : " — do not rely on this result")));
    r.findings.forEach((f) => { out.append(mk("h4", f.title), mk("p", f.text)); f.options.forEach((o) => out.append(mk("p", o.label + ": " + o.text, "subtle"))); });
    const g = r.customer_groups;
    if (g && g.enough) {
      const t = mk("table"); const h = mk("tr"); ["Group", "Customers", "Share of customers", "Share of total", "Meaning"].forEach((x) => h.append(mk("th", x))); t.append(h);
      g.segments.forEach((s) => { const tr = mk("tr"); [s.segment, s.customers, s.share_of_customers_pct + "%", s.share_of_total_pct + "%", s.meaning].forEach((x) => tr.append(mk("td", String(x)))); t.append(tr); });
      out.append(t);
    }
    const c = r.cohorts;
    if (c && c.enough) {
      const t = mk("table"); const h = mk("tr"); ["First-order month", "Customers", "+1 mo", "+2", "+3", "+4", "+5"].forEach((x) => h.append(mk("th", x))); t.append(h);
      c.rows.forEach((s) => { const tr = mk("tr"); tr.append(mk("td", s.cohort), mk("td", String(s.size))); s.again_after_months.forEach((v) => tr.append(mk("td", v === null ? "–" : v + " (" + Math.round(100 * v / s.size) + "%)"))); t.append(tr); });
      out.append(mk("h4", "Customers still ordering, by first-order month"), t);
    }
    (r.honesty || []).forEach((x) => out.append(mk("p", x, "subtle")));
  };
  const load = async () => { try { if (!project()) { note.textContent = "Create or open a project and run the briefing first."; return; } show(await api(base())); } catch (e) { note.textContent = e.message; } };
  go.onclick = async () => { note.textContent = "Working…"; try { show(await api(base(), { method: "POST", body: JSON.stringify({ actor: actor() }) })); note.textContent = ""; } catch (e) { note.textContent = e.message; } };
  box.append(mk("summary", "Patterns: seasons, weekdays, customer groups"), mk("p", "Needs a confirmed briefing setup. Seasonality needs 24 complete months; customer groups need 30 customers. Customers are counted, never named.", "subtle"), note, go, out);
  anchor.after(box);
  box.addEventListener("toggle", () => { if (box.open) load(); });
})();
