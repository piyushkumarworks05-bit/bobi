/* Quick start: shows deterministic suggestions; nothing is defined until the reviewer confirms. */
(() => {
  const card = document.getElementById("analysisCard");
  if (!card || typeof api !== "function") return;
  const box = document.createElement("details");
  box.className = "topgap";
  box.id = "quickBox";
  box.open = true;
  const summary = document.createElement("summary");
  summary.textContent = "Quick start: suggest definitions for me";
  box.append(summary);
  const intro = document.createElement("p");
  intro.textContent =
    "Reads the approved tables and proposes metrics, joins and starter questions. No filters, " +
    "currencies or scaling are guessed. Nothing is defined until you review and confirm below.";
  const suggestBtn = document.createElement("button");
  suggestBtn.textContent = "Suggest definitions";
  const list = document.createElement("div");
  const approveWrap = document.createElement("label");
  const approveBox = document.createElement("input");
  approveBox.type = "checkbox";
  approveWrap.append(approveBox, document.createTextNode(" I reviewed the table profiles and approve their latest versions for analysis"));
  approveWrap.hidden = true;
  const confirmWrap = document.createElement("label");
  const confirmBox = document.createElement("input");
  confirmBox.type = "checkbox";
  confirmWrap.append(confirmBox, document.createTextNode(" I reviewed the selected definitions and confirm them"));
  confirmWrap.hidden = true;
  const applyBtn = document.createElement("button");
  applyBtn.textContent = "Confirm selected definitions";
  applyBtn.disabled = true;
  applyBtn.hidden = true;
  const out = document.createElement("pre");
  out.setAttribute("aria-live", "polite");
  box.append(intro, suggestBtn, list, approveWrap, confirmWrap, applyBtn, out);
  const anchor = document.getElementById("analysisApprovals");
  (anchor || card.firstElementChild).after(box);

  let current = null;
  const project = () => (document.getElementById("analysisProjects") || {}).value;
  const actor = () => ((document.getElementById("actor") || {}).value || "").trim();
  const say = (t) => { out.textContent = t; };

  function render(plan) {
    current = plan;
    list.replaceChildren();
    const head = document.createElement("p");
    head.textContent = plan.suggestions.length + " suggestion(s). " + plan.note;
    list.append(head);
    plan.suggestions.forEach((item) => {
      const row = document.createElement("label");
      row.style.display = "block";
      row.style.margin = "8px 0";
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.value = item.id;
      cb.checked = item.default_selected;
      cb.disabled = item.already_defined;
      cb.onchange = sync;
      const strong = document.createElement("strong");
      strong.textContent = " " + item.title;
      const detail = document.createElement("div");
      detail.className = "subtle";
      detail.textContent =
        item.plain_language +
        " [" + item.confidence + " confidence]" +
        (item.already_defined ? " Already defined." : "") +
        (item.needs_decision ? " NEEDS YOUR DECISION: " + item.needs_decision : "");
      row.append(cb, strong, detail);
      list.append(row);
    });
    if (plan.skipped_columns.length) {
      const skipped = document.createElement("p");
      skipped.className = "subtle";
      skipped.textContent =
        "Not suggested: " + plan.skipped_columns.map((s) => s.table + "." + s.column + " (" + s.reason + ")").join("; ");
      list.append(skipped);
    }
    if (plan.starter_questions.length) {
      const q = document.createElement("p");
      q.textContent = "Starter questions to try once these are confirmed: " + plan.starter_questions.join(" · ");
      list.append(q);
    }
    approveWrap.hidden = !plan.approvals_needed.length;
    confirmWrap.hidden = false;
    applyBtn.hidden = false;
    sync();
  }

  function chosen() {
    return Array.from(list.querySelectorAll("input[type=checkbox]:checked")).map((c) => c.value);
  }
  function sync() { applyBtn.disabled = !confirmBox.checked || chosen().length === 0; }
  confirmBox.onchange = sync;

  async function load() {
    render(await api("/api/analysis/projects/" + encodeURIComponent(project()) + "/quick-start"));
  }
  suggestBtn.onclick = async () => {
    try {
      if (!project()) throw Error("Create or open a project first.");
      say("Reading the approved tables…");
      await load();
      say("");
    } catch (error) { say(error.message); }
  };
  applyBtn.onclick = async () => {
    try {
      if (!actor()) throw Error("Enter your reviewer name above.");
      if (current.approvals_needed.length && !approveBox.checked) {
        throw Error("Approve the latest table versions first (tick the approval box), or approve them in the section above.");
      }
      applyBtn.disabled = true;
      const result = await api("/api/analysis/projects/" + encodeURIComponent(project()) + "/quick-start/apply", {
        method: "POST",
        body: JSON.stringify({ actor: actor(), confirmed: true, item_ids: chosen(), approve_versions: approveBox.checked }),
      });
      const message = "Confirmed " + result.applied.length + " definition(s)." +
        (result.skipped.length ? " Skipped " + result.skipped.length + " already defined." : "") +
        (result.failed.length ? " Failed: " + result.failed.map((f) => f.id + " (" + f.error + ")").join("; ") : "");
      confirmBox.checked = false;
      approveBox.checked = false;
      await load();
      say(message);
    } catch (error) { say(error.message); sync(); }
  };
})();
