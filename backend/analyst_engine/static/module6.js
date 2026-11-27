/* Module 6: reviewer-owned definitions, plan-first questions and executed result views. */
(() => {
 let current=null, schema={}, defs={}, proposed=null;
 const post=(url,body)=>api(url,{method:'POST',body:JSON.stringify(body)});
 const actor=()=>$('actor').value;
 const panel=el('details');panel.id='broaderSetup';panel.append(el('summary','Compare, rank or explore a measure'));
 panel.append(el('p','First confirm the measures above. Then tell us what this analysis means. Nothing runs when you preview a definition.'));
 const form=el('div');panel.append(form);$('analysisQuestion').parentElement.before(panel);
 function field(label,id,type='input',parent=form){const l=el('label',label),c=el(type);c.id=id;l.append(c);parent.append(l);return c}
 function options(c,items){c.replaceChildren(el('option','Choose…'));c.firstChild.value='';for(const [value,label] of items){const o=el('option',label);o.value=value;c.append(o)}}
 const name=field('Name this definition','broaderName');
 const operation=field('What do you want to see?','broaderOperation','select');
 options(operation,[['comparison','Compare two periods'],['ranking','Largest or smallest groups'],['derived','Ratio, difference or share'],['multiple','Several measures by group'],['distribution','Distribution of a numeric measure'],['series','A measure over time'],['relationship','Descriptive relationship between numeric columns']]);
 const measures=field('Confirmed measures (select in the desired order using the controls below)','broaderMetrics','div');
 const first=field('First measure / numerator','broaderMetricFirst','select',measures);
 const second=field('Second measure / denominator','broaderMetricSecond','select',measures);
 const extra=el('details');extra.append(el('summary','Additional measures and grouping'));form.append(extra);
 const third=field('Optional third measure','broaderMetricThird','select',extra),fourth=field('Optional fourth measure','broaderMetricFourth','select',extra);
 const group=field('First grouping','broaderGroup','select'),group2=field('Optional second grouping','broaderGroupSecond','select',extra);
 const units=field('Confirm the units/currencies and any approved conversion','broaderUnits','textarea');units.rows=2;units.placeholder='State the units used by each selected measure.';
 const unitColumn=field('Optional currency or unit column to check','broaderUnitColumn','select',extra);
 const time=el('div');form.append(time);
 const day=field('Which date defines the period?','broaderDate','select',time);
 const format=field('How are dates written?','broaderDateFormat','select',time);options(format,[['ISO','ISO dates/timestamps'],['DD/MM/YYYY','DD/MM/YYYY, with ISO rows allowed'],['MM/DD/YYYY','MM/DD/YYYY, with ISO rows allowed']]);
 const tz=field('Timezone','broaderTimezone','input',time);tz.placeholder='For example: Asia/Kolkata';
 const reference=field('Reference date for judging completeness','broaderReference','input',time);reference.type='date';
 const policy=field('Which period contains cancellations/refunds: original date or event date? State if not applicable.','broaderEventPolicy','textarea',time);policy.rows=2;
 const ranges=el('div');time.append(ranges);
 const astart=field('Period A begins (included)','broaderAStart','input',ranges),aend=field('Period A ends (excluded)','broaderAEnd','input',ranges),bstart=field('Period B begins (included)','broaderBStart','input',ranges),bend=field('Period B ends (excluded)','broaderBEnd','input',ranges);
 [astart,aend,bstart,bend].forEach(c=>c.type='date');
 const series=el('div');time.append(series);
 const bucket=field('Time bucket','broaderBucket','select',series);options(bucket,['day','week','month','quarter','year'].map(x=>[x,x]));
 const week=field('Week begins on','broaderWeek','select',series);options(week,['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'].map((x,i)=>[String(i),x]));
 const fiscal=field('Fiscal year begins in','broaderFiscal','select',series);options(fiscal,['January','February','March','April','May','June','July','August','September','October','November','December'].map((x,i)=>[String(i+1),x]));
 const pop=field('Show change from the previous observed bucket?','broaderPop','select',series);options(pop,[['no','No'],['yes','Yes, label gaps explicitly']]);
 const derivedBox=el('div');form.append(derivedBox);
 const derived=field('Derived measure','broaderDerived','select',derivedBox);options(derived,[['ratio','Ratio of sums'],['difference','Difference'],['share','Share of the denominator total']]);
 const ranking=el('div');form.append(ranking);
 const direction=field('Rank direction','broaderDirection','select',ranking);options(direction,[['top','Largest'],['bottom','Smallest']]);
 const n=field('Number of groups (proposed)','broaderN','input',ranking);n.type='number';n.min='1';n.value='5';
 const ties=field('When groups tie','broaderTies','select',ranking);options(ties,[['include','Include all tied groups at the cutoff'],['exact_lexical','Keep exactly the requested number; break ties by group label']]);
 ranking.append(el('p','An Other row is always included so the displayed groups reconcile to the total.'));
 const raw=el('details');raw.append(el('summary','Advanced: explicit definition JSON'));form.append(raw);
 const json=field('Optional replacement definition','broaderJSON','textarea',raw);json.rows=8;
 const preview=el('button','Preview this definition'),confirm=el('button','Confirm shown definition');preview.type=confirm.type='button';confirm.disabled=true;form.append(preview,confirm);
 const definitionPreview=el('pre');form.append(definitionPreview);
 function visibility(){const op=operation.value;time.hidden=!['comparison','series'].includes(op);ranges.hidden=op!=='comparison';series.hidden=op!=='series';derivedBox.hidden=op!=='derived';ranking.hidden=op!=='ranking';second.parentElement.hidden=!['derived','multiple','relationship'].includes(op);week.parentElement.hidden=bucket.value!=='week';fiscal.parentElement.hidden=!['quarter','year'].includes(bucket.value)}
 operation.onchange=bucket.onchange=visibility;visibility();
 const safe=fn=>async()=>{try{await fn()}catch(e){$('analysisStatus').textContent=e.message;$('analysisStatus').className='error'}};
 preview.onclick=safe(async()=>{
   if(!current)throw Error('Open an analysis project first.');
   const temporal=['comparison','series'].includes(operation.value);
   let spec={name:name.value,owner:actor(),operation:operation.value,metric_ids:[first.value,...(['derived','multiple','relationship'].includes(operation.value)?[second.value]:[]),...(operation.value==='multiple'?[third.value,fourth.value]:[])].filter(Boolean),group_by:[group.value,group2.value].filter(Boolean),units_statement:units.value,unit_columns:unitColumn.value?[unitColumn.value]:[]};
   if(temporal)Object.assign(spec,{date_column:day.value,date_format:format.value,timezone:tz.value,reference_date:reference.value,event_policy:policy.value});
   if(operation.value==='comparison')spec.periods=[{label:'A',start:astart.value,end:aend.value},{label:'B',start:bstart.value,end:bend.value}];
   if(operation.value==='series'){Object.assign(spec,{bucket:bucket.value,period_over_period:pop.value==='yes'});if(!pop.value)throw Error('Choose whether to show bucket changes.');if(bucket.value==='week')spec.week_start=week.value===''?null:Number(week.value);if(['quarter','year'].includes(bucket.value))spec.fiscal_year_start=fiscal.value===''?null:Number(fiscal.value)}
   if(operation.value==='ranking')Object.assign(spec,{direction:direction.value,n:Number(n.value),ties:ties.value,include_other:true});
   if(operation.value==='derived')Object.assign(spec,{derived:derived.value,ratio_method:'ratio_of_sums'});
   if(json.value.trim())spec=JSON.parse(json.value);
   proposed=await post(`/api/analysis/projects/${current.id}/broader-definitions`,{spec,actor:actor()});definitionPreview.textContent=JSON.stringify(proposed,null,2);confirm.disabled=false;
 });
 confirm.onclick=safe(async()=>{if(!proposed)return;await post(`/api/analysis/definitions/${proposed.id}/confirm`,{actor:actor(),confirmed:true});confirm.disabled=true;proposed=null;$('analysisSelect').click();$('analysisStatus').textContent='Definition confirmed. Type your question below to see its plan.'});
 document.addEventListener('analysis-project-opened',e=>{({project:current,schema,definitions:defs}=e.detail);const ms=(defs.metrics||[]).filter(m=>m.status==='confirmed').map(m=>[m.id,m.spec.name]);[first,second,third,fourth].forEach(c=>options(c,ms));const cols=Object.entries(schema).flatMap(([a,cs])=>cs.map(c=>[a+'.'+c.id,a+' · '+c.name]));[group,group2,unitColumn,day].forEach(c=>options(c,cols))});
 const context=el('section');context.id='broaderResultContext';$('analysisResults').before(context);
 function chart(q){
   const host=$('analysisChart');host.replaceChildren();if(!q.chart||!['verified','preliminary'].includes(q.status))return;
   const link=el('a','Chart from this verified computation · open query');link.href='/api/analysis/questions/'+q.id;host.append(link);
   const spec=q.plan.broad_spec;let points=[];
   if(spec.operation==='comparison'){const r=q.result[0];points=[{x:spec.periods[0].label,y:r.value_a},{x:spec.periods[1].label,y:r.value_b}]}
   else if(spec.operation==='series')points=q.result.map(r=>({x:r.bucket,y:r.value,key:spec.group_by.map((_,i)=>r['g'+i]??'(blank)').join(' / ')}));
   else points=q.result.map(r=>({x:r.is_other?'Other':r.g0??r.metric??'Result',y:r.value}));
   points=points.filter(p=>p.y!==null&&Number.isFinite(Number(p.y)));if(!points.length)return;
   if(spec.operation!=='series'){
     const max=Math.max(...points.map(p=>Math.abs(Number(p.y))),1);
     points.forEach(p=>{const row=el('p',String(p.x)+' · '+p.y+' '),bar=el('span');bar.style.cssText=`display:inline-block;background:#2563eb;height:12px;width:${Math.abs(Number(p.y))/max*60}%`;row.append(bar);host.append(row)});return;
   }
   const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 800 260');svg.setAttribute('role','img');svg.setAttribute('aria-label','Verified time series');svg.style.width='100%';
   const buckets=[...new Set(points.map(p=>p.x))].sort(),values=points.map(p=>Number(p.y)),lo=Math.min(...values),hi=Math.max(...values),span=hi-lo||1;
   const keys=[...new Set(points.map(p=>p.key))],colors=['#2563eb','#ea580c','#16a34a','#9333ea'];
   keys.forEach((key,i)=>{const pts=points.filter(p=>p.key===key).map(p=>[35+buckets.indexOf(p.x)/Math.max(buckets.length-1,1)*720,210-(Number(p.y)-lo)/span*170,p]);const line=document.createElementNS(ns,'polyline');line.setAttribute('points',pts.map(p=>p.slice(0,2).join(',')).join(' '));line.setAttribute('fill','none');line.setAttribute('stroke',colors[i%colors.length]);line.setAttribute('stroke-width','3');svg.append(line);pts.forEach(([x,y,p])=>{const dot=document.createElementNS(ns,'circle');dot.setAttribute('cx',x);dot.setAttribute('cy',y);dot.setAttribute('r','4');dot.setAttribute('fill',colors[i%colors.length]);const title=document.createElementNS(ns,'title');title.textContent=[p.key,p.x,p.y].join(' · ');dot.append(title);svg.append(dot)});if(key)host.append(el('p',key));});
   for(const [i,b] of buckets.entries()){const text=document.createElementNS(ns,'text');text.setAttribute('x',35+i/Math.max(buckets.length-1,1)*720);text.setAttribute('y','245');text.setAttribute('text-anchor','middle');text.setAttribute('fill','currentColor');text.setAttribute('font-size','12');text.textContent=b;svg.append(text)}
   host.append(svg,el('p','Observed buckets only. Missing buckets are not filled with zero. Hover a point or use the result table for its exact value.'));
 }
 document.addEventListener('analysis-result',e=>{const q=e.detail;queueMicrotask(()=>{
   context.replaceChildren();if(q.module!==6)return;
   const spec=q.plan?.broad_spec;if(!spec)return;
   context.append(el('h3',q.status==='blocked'?'Blocked computation — inspect failed checks':q.preliminary?'PRELIMINARY — review unanswered findings':'Broader verified analysis'));
   if(spec.timezone)context.append(el('p','Timezone: '+spec.timezone+' · Reference date: '+spec.reference_date+' · Date column: '+spec.date_column));
   (spec.periods||[]).forEach((p,i)=>{
     const used=q.interpretations?.periods?.[i]?.used_end;
     const line=el('p',p.label+': '+p.start+' included → '+p.end+' excluded · '+(q.plan.periods_complete[i]?'complete':'INCOMPLETE'));
     context.append(line);
     if(used&&used!==p.end)context.append(el('p',used<=p.start?'No days observed before the reference date.':'Computed through '+used+' (excluded).'));
   });
   if((q.result||[]).some(r=>r.small_base))context.append(el('p','Small base. Check the base value before interpreting the percentage change.'));
   if(q.confidence==='low-confidence')context.append(el('strong','LOW-CONFIDENCE · Some groups have small samples. Counts and the threshold are shown in the sample-size check.'));
   if(spec.operation==='derived')context.append(el('p','Calculation: '+(spec.derived==='ratio'?spec.ratio_method:spec.derived)));
   if(spec.operation==='distribution'&&(q.result||[]).some(r=>r.mean_median_diverge))context.append(el('p','The mean and median differ substantially. Review the distribution; the mean may not describe a typical row. This is descriptive, not evidence that any value is wrong.'));
   if(spec.operation==='ranking')context.append(el('p','Tie policy: '+spec.ties+' · Other includes all remaining groups.'));
   const alignment=(q.verification||[]).find(c=>c.check==='period_alignment');if(alignment?.evidence.equal_length===false)context.append(el('p','These periods have different lengths. Their totals have not been normalized.'));
   const simpson=(q.verification||[]).find(c=>c.check==='simpson_guard');if(simpson?.evidence.flagged)context.append(el('strong','Direction reversal: the overall change differs from most large groups. Review both in the checklist; this is not a causal explanation.'));
   if(q.undated&&Object.keys(q.undated).length){context.append(el('h4','Undated amount — retained separately'),el('pre',JSON.stringify(q.undated,null,2)))}
   if(q.result?.length){const keys=[...new Set(q.result.flatMap(r=>Object.keys(r)))];table($('analysisResults'),keys,q.result.map(r=>keys.map(k=>k==='g0'&&r.is_other?'Other':r[k]===null?'not defined':r[k]??'')))}
   $('analysisCode').textContent=JSON.stringify({queries:q.executed_queries||q.queries,parameters:q.parameters,versions:q.versions,provider:q.provider,model:q.model,cache_used:q.cache_used},null,2);
   chart(q);
 })});
 // Preserve natural text, including newlines; Ctrl/Cmd+Enter previews, never executes.
 $('analysisQuestion').addEventListener('keydown',e=>{if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)){e.preventDefault();$('analysisAsk').click()}});
})();
