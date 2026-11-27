/* Read-only checks and explicit answers. The existing approval buttons commit changes. */
let findingReview=null;
function findingStatus(text,error=false){$("findingStatus").textContent=text;$("findingStatus").className=error?"error":"subtle"}
function presentFindingProposal(value){
  proposal=value;$("previewCard").classList.remove("hidden");
  metricComparison(value.before,value.after,$("previewMetrics"));
  $("previewChanges").textContent=JSON.stringify(value.steps.map(s=>({rows_affected:s.rows_affected,columns_changed:s.columns_changed,changes:s.changes})),null,2);
  $("previewJson").textContent=JSON.stringify(value,null,2);
  $("confirmation").checked=false;$("confirmation").disabled=false;$("apply").disabled=true;
  $("senior").disabled=false;$("reject").disabled=false;$("proposalState").textContent="AWAITING YOUR DECISION";
  $("previewCard").scrollIntoView({behavior:"smooth",block:"start"});
}
function renderFinding(f){
  const card=el("article",undefined,"flag"),heading=el("div",undefined,"row between");
  heading.append(el("strong",`${f.check.replaceAll("_"," ")} · ${f.severity}`),el("span",f.state.replaceAll("_"," "),"badge"));
  card.append(heading,el("p",f.question),el("p",`${f.row_ids.length} affected rows · ${f.affected_columns.map(c=>report.columns.find(x=>x.id===c)?.name??c).join(", ")}`,"subtle"));
  if(f.reused_answer)card.append(el("p",`${f.reused_answer.notice} Previous reviewer: ${f.reused_answer.actor}; answer: ${f.reused_answer.option_id}.`,"success"));
  const evidence=el("details");evidence.append(el("summary","Evidence and exact row IDs"),el("pre",JSON.stringify({row_ids:f.row_ids,...f.evidence},null,2)));card.append(evidence);
  const effects=el("details"),effectTable=el("div",undefined,"tablescroll");effects.append(el("summary","Estimated effect under each answer"),effectTable);
  table(effectTable,["Answer","Row change","Numeric total changes"],f.answer_options.map(o=>[o.label,o.effect.row_count_delta??"needs source values",JSON.stringify(o.effect.column_total_deltas)]));card.append(effects);
  const rows=el("button","Show affected rows","secondary topgap");rows.type="button";rows.onclick=()=>showRows(f.row_ids.slice(0,100)).catch(detailsError);card.append(rows);
  if(f.state==="answered"){card.append(el("p",`Answered by ${f.answer.actor} at ${f.answer.recorded_at}: ${f.answer.option_id}`,"success"));return card}
  const label=el("label","Your answer · no option is selected automatically","topgap"),choice=el("select");
  choice.append(el("option","Choose an answer…"));choice.firstChild.value="";
  f.answer_options.forEach(o=>{const option=el("option",o.label);option.value=o.id;choice.append(option)});label.append(choice);card.append(label);
  const noteLabel=el("label","Source note / explanation","topgap"),note=el("textarea");note.placeholder="What did the source owner confirm?";noteLabel.append(note);card.append(noteLabel);
  const paramsLabel=el("label","Source-confirmed parameters (JSON)","hidden topgap"),params=el("textarea");params.value="{}";paramsLabel.append(params);card.append(paramsLabel);
  choice.onchange=()=>{const o=f.answer_options.find(o=>o.id===choice.value);paramsLabel.classList.toggle("hidden",!o?.requires.length);params.value=o?.requires.includes("candidate_index")?'{"candidate_index": 0}':o?.requires.includes("steps")?JSON.stringify({steps:[{op:"set_value",column:f.affected_columns[0],row_ids:f.row_ids,args:{value:"REPLACE_WITH_CONFIRMED_VALUE"}}]},null,2):"{}"};
  const save=el("button","Record answer / prepare preview", "topgap");save.type="button";
  save.onclick=async()=>{save.disabled=true;try{
    if(!choice.value)throw new Error("Select an answer explicitly.");const reviewer=$("findingsReviewer").value.trim()||$("actor").value.trim();if(!reviewer)throw new Error("Enter the reviewer name above the questions.");$("actor").value=reviewer;
    if(params.value.includes("REPLACE_WITH_CONFIRMED_VALUE"))throw new Error("Replace the example placeholder with a source-confirmed value first.");const response=await api(`/api/datasets/${selected}/findings/${f.id}/answers`,{method:"POST",body:JSON.stringify({run_id:findingReview.run_id,option_id:choice.value,actor:reviewer,parameters:JSON.parse(params.value),note:note.value})});
    findingStatus(response.proposal?"Answer recorded. Review the generated cleaning preview; nothing has been applied.":response.status==="pending_senior"?"Ask my senior recorded. Dependent results remain pending; no message was sent.":"Answer recorded. No data changed.");
    await loadFindings(findingReview.run_id);await history();if(response.proposal)presentFindingProposal(response.proposal);
  }catch(error){findingStatus(error.message,true)}finally{save.disabled=false}};
  card.append(save,el("p","Suggested default: ask my senior and leave the data unchanged. A saved interpretation may be suggested for a later matching schema.","subtle topgap"));return card;
}
async function loadFindings(runId=null){
  if(!selected||!report)return;
  const expectedDataset=selected,expectedVersion=report.version_id;
  try{
    findingStatus("Running deterministic checks; the data will not be changed…");
    const config=JSON.parse($("checkConfig").value||"{}");config.reference_date=$("referenceDate").value;config.question_cap=Number($("questionCap").value);
    if($("knownFigure").value.trim()){
      const interpretation=$("figureInterpretation").value.trim();if(!interpretation)throw new Error("State the known figure's definition and scope.");
      const figure={column:$("figureColumn").value,expected:$("knownFigure").value.trim(),interpretation};
      if($("figureRows").value.trim())figure.row_ids=$("figureRows").value.split(",").map(x=>x.trim());
      config.known_figures=[figure];
    }
    const result=runId?await api(`/api/finding-runs/${runId}`):await api(`/api/datasets/${selected}/checks`,{method:"POST",body:JSON.stringify({config,version:report.version_id})});
    if(expectedDataset!==selected||expectedVersion!==report.version_id||result.version_id!==report.version_id)return;findingReview=result;$("findingsList").replaceChildren(...result.findings.map(renderFinding));
    $("answeredFindings").replaceChildren(...result.answered_findings.map(renderFinding));
    $("checkDiagnostics").textContent=JSON.stringify(result.check_runs,null,2);
    $("findingStage").textContent=result.pending?"PRELIMINARY · PENDING":"PRELIMINARY · ANSWERS RECORDED";
    findingStatus(`${result.open_findings} open findings · ${result.findings.length} shown · ${result.held_back_count} lower-ranked questions held back · ${result.answered_findings.length} answered · 0 data changes. All nine checks are accounted for below.`);
  }catch(error){findingStatus(error.message,true)}
}
const today=new Date();$("referenceDate").value=`${today.getFullYear()}-${String(today.getMonth()+1).padStart(2,"0")}-${String(today.getDate()).padStart(2,"0")}`;
$("runChecks").onclick=()=>loadFindings();
function setFindingDataset(){
  $("figureColumn").replaceChildren(...report.columns.map(c=>{const o=el("option",`${c.name??c.id} · ${c.id}`);o.value=c.id;return o}));
  $("knownFigure").value="";$("figureInterpretation").value="";$("figureRows").value="";$("checkConfig").value="{}";
  findingReview=null;$("findingsList").replaceChildren();$("answeredFindings").replaceChildren();loadFindings();
}
document.addEventListener("dataset-opened",setFindingDataset);
if(report)setFindingDataset();
