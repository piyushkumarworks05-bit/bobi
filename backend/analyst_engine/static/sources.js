/* Import from a web link (HTTPS only, files shared as "anyone with the link"). Text only (no innerHTML). */
(() => {
  const anchor = document.getElementById("upload");
  if (!anchor || typeof api !== "function") return;
  const box = document.createElement("details");
  box.className = "topgap";
  const summary = document.createElement("summary");
  summary.textContent = "Or import from a web link (for example a Google Sheet shared with 'anyone with the link')";
  const mk = (tag, text, cls) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = text; if (cls) n.className = cls; return n; };
  const url = document.createElement("input"); url.placeholder = "https://docs.google.com/spreadsheets/d/…"; url.maxLength = 2000; url.setAttribute("aria-label", "Web link");
  const header = document.createElement("select"); header.setAttribute("aria-label", "Does the first row hold column names?");
  [["", "Ask me about the first row"], ["yes", "First row holds column names"], ["no", "First row is data"]].forEach(([v, t]) => { const o = mk("option", t); o.value = v; header.append(o); });
  const remember = document.createElement("input"); remember.type = "checkbox";
  const rememberLabel = mk("label"); rememberLabel.append(remember, document.createTextNode(" Remember this link so I can refresh the data later (the link is stored on the server; do not use links that contain secrets)"));
  const go = mk("button", "Import from link"); go.type = "button";
  const note = mk("p", "", "subtle"); note.setAttribute("aria-live", "polite");
  box.append(summary, mk("p", "Only https links to public files work. No sign-in or cookies are ever sent. The file goes through the same review as an uploaded file.", "subtle"), url, header, rememberLabel, go, note);
  anchor.after(box);
  go.onclick = async () => {
    try {
      go.disabled = true; note.textContent = "Downloading…";
      const options = header.value ? { header: header.value === "yes" } : {};
      const r = await api("/api/import-url", { method: "POST", body: JSON.stringify({ url: url.value.trim(), options, remember: remember.checked }) });
      note.textContent = "Imported " + r.datasets.length + " table(s) from " + r.source.link + ". Reloading…";
      setTimeout(() => location.reload(), 1200);
    } catch (error) { note.textContent = error.message; go.disabled = false; }
  };
})();
