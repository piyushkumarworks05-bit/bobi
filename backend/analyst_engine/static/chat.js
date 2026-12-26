/* Ask-a-question panel. Every answer is shown with how it was checked. Text only (no innerHTML). */
(() => {
  const anchor = document.getElementById("patternsBox") || document.getElementById("statsBox") || document.getElementById("analysisCard");
  if (!anchor || typeof api !== "function") return;
  const mk = (tag, text, cls) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = text; if (cls) n.className = cls; return n; };
  const project = () => (document.getElementById("analysisProjects") || {}).value;
  const actor = () => ((document.getElementById("actor") || {}).value || "").trim();
  const base = () => "/api/analysis/projects/" + encodeURIComponent(project());
  const box = mk("details", undefined, "topgap"); box.id = "chatBox";
  const log = mk("div"); log.setAttribute("aria-live", "polite");
  const note = mk("p", "", "subtle");
  const input = mk("input"); input.type = "text"; input.maxLength = 500; input.placeholder = "Ask about your data, e.g. Why did March drop?"; input.setAttribute("aria-label", "Your question");
  const send = mk("button", "Ask"); send.type = "button";
  const clear = mk("button", "Clear conversation"); clear.type = "button";
  let last = "";
  const chips = (list) => { const row = mk("p"); (list || []).forEach((o) => { const b = mk("button", o.label); b.type = "button"; b.onclick = () => ask(o.message); row.append(b, " "); }); return row; };
  const render = (m) => {
    if (m.role === "user") { log.append(mk("p", "You: " + m.text, "subtle")); return; }
    const r = m.reply; const wrap = mk("div");
    if (r.message) wrap.append(mk("p", r.message));
    (r.findings || []).forEach((f) => { wrap.append(mk("h4", f.title), mk("p", f.text)); (f.options || []).forEach((o) => wrap.append(mk("p", o.label + ": " + o.text, "subtle"))); });
    (r.assumptions || []).forEach((a) => wrap.append(mk("p", a, "subtle")));
    if (r.verification) wrap.append(mk("p", "Numbers: " + r.verification.status + (r.verification.status === "VERIFIED" ? " (re-checked a second way)" : ""), "subtle"));
    if (r.action && r.action.run) {
      const b = mk("button", r.action.run === "briefing" ? "Run the briefing now" : "Find patterns now"); b.type = "button";
      b.onclick = async () => { b.disabled = true; try { const path = r.action.run === "briefing" ? "/briefing/run" : "/briefing/patterns"; await api(base() + path, { method: "POST", body: JSON.stringify({ actor: actor() }) }); await ask(last); } catch (e) { note.textContent = e.message; b.disabled = false; } };
      wrap.append(b);
    }
    if (r.action && r.action.open) wrap.append(mk("p", r.action.open === "stats" ? "Open the statistics or A/B panels below." : "Confirm the setup in the Briefing panel first.", "subtle"));
    wrap.append(chips(r.options)); log.append(wrap);
  };
  const load = async () => { log.textContent = ""; if (!project()) { note.textContent = "Open a project first."; return; } try { (await api(base() + "/chat")).messages.forEach(render); note.textContent = ""; } catch (e) { note.textContent = e.message; } };
  const ask = async (text) => {
    text = (text || "").trim(); if (!text || !project()) return; last = text; note.textContent = "Working…"; send.disabled = true;
    try { const r = await api(base() + "/chat", { method: "POST", body: JSON.stringify({ actor: actor(), message: text }) }); render({ role: "user", text }); render({ role: "assistant", reply: r }); input.value = ""; note.textContent = ""; }
    catch (e) { note.textContent = e.message; } finally { send.disabled = false; }
  };
  send.onclick = () => ask(input.value);
  input.addEventListener("keydown", (e) => { if (e.key === "Enter") ask(input.value); });
  clear.onclick = async () => { try { await api(base() + "/chat/clear", { method: "POST", body: JSON.stringify({ actor: actor() }) }); log.textContent = ""; } catch (e) { note.textContent = e.message; } };
  box.append(mk("summary", "Ask a question"), mk("p", "Answers come from your confirmed setup. Each one is calculated exactly and checked a second way, and says what it assumed.", "subtle"), log, note, input, send, clear);
  anchor.after(box);
  box.addEventListener("toggle", () => { if (box.open) load(); });
})();
