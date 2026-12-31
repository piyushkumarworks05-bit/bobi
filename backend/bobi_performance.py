"""Hosted business review. All computations use the confirmed project version."""
import calendar
import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, localcontext
from fractions import Fraction
from statistics import mean

from analyst_engine.product.columns import Columns, as_date, as_number, words
from analyst_engine.product.service import ApiFailure
from analyst_engine.product import formatting as fmt


def key(name):
    return re.sub("[^a-z0-9]", "", name.lower())


def identity(name):
    return bool(re.fullmatch("(customer|client|user|buyer|member|subscriber)(id|identifier|number|key|code)", key(name)))


def configure_scope(project):
    for q in project["questions"]:
        if q["id"] == "q_status":
            option = next(o for o in q["options"] if o["id"] == "exclude")
            option["effect"] = ("Exclude these rows from the reviewed version used by Insights, SQL, "
                                "reports and advanced analysis. The original file remains available.")
            option["steps"] = [{"op":"drop_rows","args":{},"row_ids":q["row_ids"],
                                "reason":"Apply confirmed order exclusions across all analyses."}]
    project["uniform_scope"] = True


def checked_sum(values):
    total = sum(values, Decimal(0))
    if Fraction(total) != sum(map(Fraction, values), Fraction(0)):
        raise ApiFailure(422, "Could not reconcile a total. Review numeric precision.")
    return total


def display(value):
    return f"{value:,.2f}"


def month_end(d):
    return d.replace(day=calendar.monthrange(d.year,d.month)[1])


def intervals(d):
    monday = d - timedelta(days=d.weekday())
    q = (d.month-1)//3
    return {
        "Day":(d,d), "Week":(monday, monday+timedelta(days=6)),
        "Month":(d.replace(day=1),month_end(d)),
        "Quarter":(date(d.year,q*3+1,1),month_end(date(d.year,q*3+3,1))),
        "Year":(date(d.year,1,1),date(d.year,12,31))}


def review(table, project, today=None):
    with localcontext() as ctx:
        ctx.prec = 50
        return _review(table, project, today or date.today())


def _review(table, project, today):
    cols = Columns(table)
    rows = list(table.rows)
    answers = {q["id"]:(q.get("answer") or {}).get("option_id") for q in project["questions"]}
    warnings, findings, kpis, charts, evidence, actions, sections = [], [], [], [], {}, [], []
    if answers.get("q_status") == "exclude":
        if not project.get("uniform_scope"):
            omit = {rid for q in project["questions"] if q["id"]=="q_status" for rid in q["row_ids"]}
            rows = [r for r in rows if r["_row_id"] not in omit]
            warnings.append("Legacy project. SQL, workbook data and Studio can include excluded orders. Reimport to align all tools.")
        else:
            warnings.append("Confirmed status exclusions apply to the reviewed version across all tools.")
    if not rows:
        raise ApiFailure(422, "No counted rows remain. Review the exclusions.")
    def single(test):
        found = [c for c in cols.order if test(cols.name[c])]
        return found[0] if len(found)==1 else None
    def named(*names):
        return single(lambda n:key(n) in names)
    def amount(c):
        if not c:
            return None
        values = [as_number(r[c]) for r in rows]
        if any(v is None or not v.is_finite() or abs(v)>Decimal("1e20") for v in values):
            warnings.append(f"{cols.name[c]} has missing or invalid amounts. Totals withheld.")
            return None
        return values

    currency = answers.get("q_currency") or "NONE"
    rev = named("revenue","sales","salesamount","saleamount","netrevenue","netsales","grossrevenue",
                "totalrevenue","totalsales","orderamount","salesrevenue","transactionamount")
    if "business_revenue" in answers:
        rev=answers["business_revenue"] if answers["business_revenue"] in cols.order else None
    if not rev:
        warnings.append("Revenue withheld. Confirm an additive sales measure before reporting financial results.")
    money = amount(rev)
    currencies = named("currency","currencycode","isocurrency")
    mixed_units=False
    if currencies:
        units = {str(r[currencies] or "").upper().strip() for r in rows}
        if len(units)!=1 or "" in units or (currency!="NONE" and currency not in units):
            money = None
            mixed_units=True
            warnings.append("Currency is mixed, missing or inconsistent. Monetary comparisons withheld.")
        else:
            currency=next(iter(units))
    oid = cols.order_id
    cust = single(identity)
    if "business_customer" in answers:
        cust=answers["business_customer"] if answers["business_customer"] in cols.order else None
    if cust and any(not str(r[cust] or "").strip() for r in rows):
        cust = None
    if not cust and not named("periodstart","fiscalyearstart"):
        warnings.append("No single complete customer ID. Customer counts and repeat rates withheld.")
    if oid and any(not str(r[oid] or "").strip() for r in rows):
        oid = None
        warnings.append("Missing order identifiers. Only row counts are available.")
    repeated_orders = bool(oid and len({r[oid] for r in rows}) < len(rows))
    if repeated_orders:
        warnings.append("Repeated order IDs. Confirm line amounts versus repeated order totals before reporting revenue.")
        money = None
    date_col = single(lambda n: key(n) in ("date","saledate","salesdate","transactiondate","orderdate","invoicedate","bookingdate"))
    if not date_col:
        candidates = [c for c in cols.order if cols.kind[c]=="date"]
        date_col = candidates[0] if len(candidates)==1 else None
    if "business_date" in answers:
        date_col=answers["business_date"] if answers["business_date"] in cols.order else None
    # A financial statement covers an interval. Its closing date is not a sale.
    start_field=named("periodstart","fiscalyearstart")
    end_field=named("periodend","fiscalyearend")
    spans=[]
    period_data=bool(start_field and end_field)
    if start_field and end_field:
        pairs=[(as_date(r[start_field]),as_date(r[end_field]),i) for i,r in enumerate(rows)]
        if any(not a or not b or b>today or a>b for a,b,_ in pairs):
            raise ApiFailure(422,"Review missing, future or reversed reporting dates.")
        pairs.sort()
        if any(b>=a for (_,b,_),(a,_,_) in zip(pairs,pairs[1:])):
            raise ApiFailure(422,"Overlapping reporting periods. Remove duplicate totals or separate entities before aggregating.")
        if all(360<=(b-a).days+1<=372 for a,b,_ in pairs):
            spans=pairs
        else:
            warnings.append("Reporting periods are not uniformly annual. Calendar trends withheld.")
        date_col=end_field
        dates=[]
    else:
        dates = [as_date(r[date_col]) for r in rows] if date_col else []
        if not dates or any(not d or d>today or d.year<1900 for d in dates):
            dates=[]
            warnings.append("A unique, valid historical date is required for time comparisons.")
        if dates and len(dates)>=3:
            observed=sorted(set(dates))
            if len(observed)==len(dates) and all(360<=(b-a).days<=372 for a,b in zip(observed,observed[1:])):
                dates=[]
                period_data=True
                warnings.append("Annual spacing detected. Supply period_start and period_end to verify fiscal coverage.")
    all_ids = list(range(len(rows)))
    def distinct(c,ids):
        return len({rows[i][c] for i in ids})
    def kpi(label,value,note="",trend=None):
        kpis.append(dict(label=label,value=str(value),note=note,trend=trend or [],change=None))
    def fact(title,detail,ids,impact=None):
        fid = "business_"+str(len(findings)+1)
        findings.append(dict(id=fid,title=title,detail=detail,label="fact",impact=impact,
            evidence_url=f"/api/v1/projects/{project['project_id']}/evidence/{fid}"))
        evidence[fid]=dict(columns=list(cols.name.values()),rows=[
            [str(rows[i][c]) if rows[i][c] is not None else "" for c in cols.order] for i in ids[:50]],
            note=f"{title}. Showing {min(50,len(ids))} of {len(ids)} supporting rows.")
    def chart(label,pairs,kind="bar"):
        charts.append(dict(id=f"business_{len(charts)}",title=label,type=kind,
            x=[x for x,_ in pairs],series=[dict(name=label,values=[fmt.chart_number(v) for _,v in pairs],
                                               labels=[display(v) for _,v in pairs])]))
    metrics = {"Rows":lambda ids:Decimal(len(ids))}
    if oid:
        metrics["Orders"]=lambda ids:Decimal(distinct(oid,ids))
    if cust:
        metrics["Active customers"]=lambda ids:Decimal(distinct(cust,ids))
    if money is not None:
        metrics["Revenue"]=lambda ids:checked_sum([money[i] for i in ids])
    primary = "Revenue" if money is not None else "Orders" if oid and not repeated_orders else "Rows"
    measure = metrics[primary]
    total = measure(all_ids)
    summary = [f"{len(rows):,} reviewed rows. {primary}: {display(total)}" + (f" {currency}." if money is not None and currency!="NONE" else ".")]
    if money is not None:
        kpi("Total revenue",display(total),cols.name[rev])
    if oid:
        orders = distinct(oid,all_ids)
        kpi("Distinct orders",orders)
        if money is not None:
            kpi("Average order value",display(total/orders))
    if cust:
        customers = distinct(cust,all_ids)
        kpi("Active customers",customers,cols.name[cust])
        if oid:
            purchases=defaultdict(set)
            for r in rows:
                purchases[r[cust]].add(r[oid])
            repeat=sum(len(v)>1 for v in purchases.values())
            kpi("Repeat customers",f"{repeat/customers:.1%}",f"{repeat} with two or more distinct orders")
    if primary=="Rows":
        kpi("Reviewed rows",len(rows))
    sector=project.get("business_type","other")
    guidance={
        "saas":"Separate recurring charges, upgrades and cancellations. Compare retained revenue by subscription cohort before forecasting renewals.",
        "retail":"Reconcile units, discounts, stockouts and returns by store before changing promotion budgets.",
        "ecommerce":"Check returns and fulfilment costs by channel before scaling acquisition spend.",
        "services":"Compare billed hours, utilisation and delivery costs by client before revising rates."
    }
    sections.append(("Decision context",[project.get("goal") or "Review performance",
                      guidance.get(sector,"Confirm the operating model, reporting calendar and cost allocation with the business owner.")]))
    sections.append(("Scope", [f"Metric: {primary}. Source rows: {len(rows)}. Each total is for the entire reviewed extract unless a period is named.",
                               "A row is not necessarily an order. Active customers are distinct IDs observed in the extract."]))

    months = []
    health = []
    if dates:
        buckets = defaultdict(lambda:defaultdict(list))
        start,end = min(dates),max(dates)
        for i,d in enumerate(dates):
            for unit,span in intervals(d).items():
                buckets[unit][span].append(i)
        warnings.append(f"Observed dates {start} to {end}. Rankings use observed periods within these boundaries. Confirm source coverage and days without activity.")
        for unit,groups in buckets.items():
            calendar_spans=sorted(span for span in groups if start<=span[0] and span[1]<=end and span[1]<today)
            if unit=="Month":
                months=[(span,groups[span]) for span in calendar_spans]
                if len(calendar_spans)<len(groups):
                    warnings.append("Boundary or open months omitted from rankings and trends. Overall totals still include them.")
                if any(a[1]+timedelta(days=1)!=b[0] for a,b in zip(calendar_spans,calendar_spans[1:])):
                    warnings.append("Missing months detected. No change is calculated across a gap.")
            if len(calendar_spans)<2:
                continue
            ranking=[]
            for metric,fn in metrics.items():
                if metric=="Rows" and oid and not repeated_orders:
                    continue
                values=[fn(groups[span]) for span in calendar_spans]
                low,high=values.index(min(values)),values.index(max(values))
                def label(j):
                    a,b=calendar_spans[j]
                    return a.isoformat()[:7] if unit=="Month" else a.isoformat()
                line=(f"{metric}: low {display(values[low])} ({label(low)}), high {display(values[high])} ({label(high)}). "
                      f"{len(values)} periods, first tie shown.")
                changes=[(values[i]-values[i-1],i) for i in range(1,len(values))
                         if calendar_spans[i-1][1]+timedelta(days=1)==calendar_spans[i][0]]
                if changes and min(changes)[0]<0:
                    drop,j=min(changes)
                    line+=f" Largest fall {display(drop)} from {label(j-1)} to {label(j)}."
                ranking.append(line)
                if unit=="Month":
                    chart(metric+" by month",[(label(i),v) for i,v in enumerate(values)][-24:],"line")
                    fact(metric+" by month",line,groups[calendar_spans[low]]+groups[calendar_spans[high]] if low!=high else groups[calendar_spans[low]])
                    if metric==primary:
                        summary.append(line)
                        if money is not None or primary=="Orders":
                            kpis[0]["trend"]=[fmt.chart_number(x) for x in values[-12:]]
                        if changes and changes[-1][1]==len(values)-1:
                            change=changes[-1][0]
                            pct=f" ({change/abs(values[-2]):+.1%})" if values[-2] else ""
                            health.append(f"{primary} movement: {display(change)}{pct} from {label(-2)} to {label(-1)}.")
                        if len(values)>=3:
                            ranking.append(f"Mean monthly {primary.lower()} {display(mean(values))}. Range {display(max(values)-min(values))}.")
            sections.append((unit+" ranking by period start",ranking))
        rolling=[]
        for n in (7,30,90,365):
            through=min(end,today-timedelta(days=1))
            if (through-start).days+1<2*n:
                continue
            current=[i for i,d in enumerate(dates) if 0<=(through-d).days<n]
            previous=[i for i,d in enumerate(dates) if n<=(through-d).days<2*n]
            included={d.replace(day=1) for d in dates if 0<=(through-d).days<2*n}
            expected={(through-timedelta(days=i)).replace(day=1) for i in range(2*n)}
            if current and previous and included==expected:
                rolling.append(f"{n} days through {through}: {primary} {display(measure(current))} vs {display(measure(previous))} in prior {n} days.")
        if rolling:
            sections.append(("Rolling comparisons",rolling))
    if len(months)>=2:
        sections.append(("Momentum and recovery",progression(months,measure,primary,rows,cust)))
    if len(months)<2 and not period_data:
        warnings.append("Fewer than two comparable months. Monthly highs, lows and changes withheld.")

    def add_financials():
        cost=amount(named("cogs","costofgoodssold","linecogs"))
        if cost is None:
            unit=amount(named("unitcost"))
            qty=amount(named("quantitysold","quantity","unitssold"))
            if unit is not None and qty is not None:
                cost=[a*b for a,b in zip(unit,qty)]
                warnings.append("Cost of goods estimated as unit cost times quantity. Confirm returns, units and cost basis.")
        if cost is None:
            warnings.append("Gross profit requires cost of goods sold or unit costs with quantities.")
        else:
            expense=checked_sum(cost)
            gross=checked_sum([total,-expense])
            kpi("Cost of goods sold",display(expense))
            kpi("Gross profit",display(gross),"Before operating expenses and taxes")
            metrics["Gross profit"]=lambda ids:checked_sum([money[i]-cost[i] for i in ids])
            margin=f"{gross/total:.2%}" if total>0 else "undefined with nonpositive revenue"
            health.append(f"Gross margin {margin}. Cost of goods {display(expense)} against revenue {display(total)}.")
            if total>0:
                kpi("Gross margin",margin)
            losses=[i for i in all_ids if money[i]<cost[i] and money[i]>=0 and cost[i]>0]
            if losses:
                loss=checked_sum([cost[i]-money[i] for i in losses])
                fact("Sales below recorded cost",f"{len(losses)} rows show a combined shortfall of {display(loss)} before overhead. Check promotions and cost allocation.",losses)
                actions.append((loss,"Finance",f"Reconcile {len(losses)} below-cost sales with discounts and recorded cost. Review margin before changing prices.",losses))
            operating=amount(named("lineoperatingexpense","allocatedoperatingexpense"))
            if operating is not None:
                kpi("After allocated operating expenses",display(gross-checked_sum(operating)),"Before interest and taxes")
        target=amount(named("linerevenuetarget","rowsalestarget","rowrevenuetarget"))
        if target is not None:
            goal=checked_sum(target)
            gap=total-goal
            kpi("Revenue vs target",display(gap),f"Sum of row targets {display(goal)}")
            health.append(f"Revenue is {display(abs(gap))} {'below' if gap<0 else 'above or at'} the supplied row-level target.")
            if gap<0:
                actions.append((-gap,"Sales",f"Review the {display(-gap)} target shortfall by account. Confirm targets are additive and comparable.",all_ids))
        elif any("target" in words(n) for n in cols.name.values()):
            warnings.append("Target grain is unclear. Use row_revenue_target only for additive row-level targets.")
    dimensions=[c for c in cols.order if c not in (rev,oid,cust,date_col,cols.status)
                and words(cols.name[c]) & {"product","category","region","channel","department","branch","store","segment","rep","city","territory","supplier","team","country","type","division","location","salesperson"}
                and not words(cols.name[c]) & {"date","cost","price","amount","target","salesamount","email","revenue"}]
    def grouped(c,ids):
        groups=defaultdict(list)
        for i in ids:
            groups[rows[i][c] or "(missing)"].append(i)
        return groups
    actions=[]
    if spans and not mixed_units:
        labels=[str(b) for _,b,_ in spans]
        summary[0]=f"{len(spans)} fiscal years. Totals sum all supplied fiscal periods."
        warnings.append("Annual statements. Fiscal years may differ in length. Compare like-for-like operations before acting.")
        adjacent=len(spans)>1 and spans[-2][1]+timedelta(days=1)==spans[-1][0]
        if any(b+timedelta(days=1)!=a for (_,b,_),(a,_,_) in zip(spans,spans[1:])):
            warnings.append("Missing fiscal periods. No annual changes across gaps.")
        profit=amount(named("netprofit","linenetprofit","netincome"))
        for label,values in [("Revenue",money),("Net profit",profit)]:
            if values is None:
                continue
            annual=[values[i] for _,_,i in spans]
            latest=annual[-1]
            kpi("Latest fiscal "+label.lower(),display(latest),labels[-1],list(map(fmt.chart_number,annual)))
            chart(label+" by fiscal year end",list(zip(labels,annual)),"line")
            low,high=annual.index(min(annual)),annual.index(max(annual))
            text=(f"{label}: low {display(annual[low])} ({labels[low]}), "
                  f"high {display(annual[high])} ({labels[high]}). Latest {display(latest)} ({labels[-1]}).")
            if label=="Revenue":
                summary.append(text)
            if adjacent:
                delta=latest-annual[-2]
                rate=f" ({delta/annual[-2]:+.2%})" if annual[-2]>0 else ""
                kpi(label+" change vs prior fiscal year",display(delta),f"{labels[-2]} to {labels[-1]}")
                change=f"{label} changed by {display(delta)}{rate} vs fiscal year ended {labels[-2]}."
                text+=" "+change
                health.append(change)
                if delta<0:
                    actions.append((-delta,"Finance",f"Reconcile the {label.lower()} decline between {labels[-2]} and {labels[-1]} with comparable segment disclosures and changes in fiscal days.",[spans[-2][2],spans[-1][2]]))
            fact("Fiscal "+label.lower(),text,list(dict.fromkeys([spans[k][2] for k in (low,high,-1,-2 if adjacent else -1)])))
        if money is not None and profit is not None and money[spans[-1][2]]>0:
            last=spans[-1][2]
            kpi("Latest fiscal net margin",f"{profit[last]/money[last]:.2%}",labels[-1])
            if adjacent and money[spans[-2][2]]>0:
                prior=spans[-2][2]
                delta_pp=100*(profit[last]/money[last]-profit[prior]/money[prior])
                kpi("Net margin change",f"{delta_pp:+.2f} pp","Percentage points vs prior fiscal year")
                if delta_pp<0:
                    health.append(f"Net margin fell by {abs(delta_pp):.2f} percentage points. Compare cost, tax and nonrecurring items before attributing the change.")
        sections.append(("Fiscal coverage",[f"{a} to {b} ({(b-a).days+1} days)" for a,b,_ in spans]))
    if money is not None:
        add_financials()
        if cust and total>0 and min(money)>=0:
            balances=defaultdict(Decimal)
            for i,r in enumerate(rows):
                balances[r[cust]]+=money[i]
            largest=max(balances.values())
            kpi("Revenue per active customer",display(total/len(balances)))
            health.append(f"Largest customer share of revenue: {largest/total:.1%}. Review renewal exposure and contract terms.")
    if repeated_orders:
        warnings.append("Order IDs span multiple rows. Segment contributions use row counts to avoid double counting distinct orders.")
    if not mixed_units and not repeated_orders:
        financial_statement(rows,named,amount,money,kpi,sections,warnings)
    if len(dimensions)>12:
        warnings.append("First 12 business dimensions reviewed. Use SQL for remaining dimensions.")
    drivers=[]
    for c in dimensions[:12]:
        groups=grouped(c,all_ids)
        if not 2<=len(groups)<=250:
            warnings.append(f"{cols.name[c]} skipped. Requires 2 to 250 distinct groups.")
            continue
        name=cols.name[c]
        scores=sorted(((v,measure(ids)) for v,ids in groups.items()),key=lambda item:-item[1])
        top,high=scores[0]
        low,bottom=scores[-1]
        line=f"{primary}: highest {top} ({display(high)}), lowest {low} ({display(bottom)})."
        if total>0 and all(v>=0 for _,v in scores):
            line+=f" {top} accounts for {high/total:.1%}."
            if high/total>=Decimal(".50"):
                health.append(f"Concentration: {name} = {top} accounts for {high/total:.1%} of {primary.lower()}.")
        chart(primary+" by "+name,scores[:10])
        lines=[line]
        if "Gross profit" in metrics:
            profits=[(metrics["Gross profit"](ids),v) for v,ids in groups.items()]
            lines.append(f"Lowest gross profit: {min(profits)[1]} ({display(min(profits)[0])}).")
        if len(months)>=2 and months[-2][0][1]+timedelta(days=1)==months[-1][0][0]:
            before,after=months[-2][1],months[-1][1]
            left,right=grouped(c,before),grouped(c,after)
            changes=sorted((measure(right[v])-measure(left[v]),v) for v in groups if v in left or v in right)
            if checked_sum([d for d,_ in changes])!=measure(after)-measure(before):
                raise ApiFailure(422,"Segment totals disagree. Verify the transaction grain.")
            delta,segment=changes[0]
            span=f"{months[-2][0][0]:%Y-%m} to {months[-1][0][0]:%Y-%m}"
            lines.append(f"{span}: least change {segment} ({display(delta)}), greatest {changes[-1][1]} ({display(changes[-1][0])}).")
            if delta<0:
                drivers.append((-delta,name,str(segment),span,left[segment],right[segment]))
        sections.append((name,lines))
        if len(findings)<8:
            fact(primary+" by "+name,line,groups[top]+groups[low])

    if drivers:
        amount_down,name,segment,span,before,after=max(drivers)
        detail=f"{span}: {primary} fell by {display(amount_down)} for {segment} in {name}."
        if oid and money is not None and before and after:
            volume=(len(after)-len(before))*measure(before)/len(before)
            mix=-amount_down-volume
            detail+=f" Order count effect {display(volume)} at the earlier average. Average order value effect {display(mix)} at the later volume."
        detail+=" Contributions across dimensions overlap. This does not establish cause."
        fact("Largest segment decline in the latest comparison",detail,before+after,display(-amount_down))
        actions.append((amount_down,"Commercial",f"Investigate {name} = {segment} ({span}). Compare activity, pricing and availability with an unaffected group.",before+after))
    if health:
        sections.append(("Business health",health))
        summary.append(health[0])
    else:
        warnings.append("Insufficient evidence for a directional business assessment.")
    actions.sort(key=lambda item:-item[0])
    priorities=[]
    for size,owner,task,ids in actions:
        priorities.append(f"{owner} · {task} Observed exposure {display(size)} across {len(ids)} rows. This is not an expected gain.")
    if not priorities and spans:
        priorities.append(f"Finance · Confirm comparability for the fiscal year ended {spans[-1][1]}. Review segment disclosures before setting targets.")
    if not priorities:
        priorities.append(f"Operations · Confirm the {primary.lower()} baseline of {display(total)} against the source and supply a comparable target before recommending an intervention.")
    sections.append(("Priorities by observed exposure",priorities+["Overlapping exposures must not be added."]))
    if actions and money is not None and not spans:
        size=actions[0][0]
        sections.append(("Illustrative recovery scenario",[
            f"Recovering 10% of the largest observed gap ({display(size)}) would change the affected measure by {display(size/10)} before costs.",
            "This sensitivity uses an illustrative assumption. Confirm feasibility and implementation costs before acting."]))
    plan=[{"day":30,"text":priorities[0]},
          {"day":60,"text":f"Pilot one reversible change. Record the owner, costs, comparison group and a success threshold for {primary.lower()} before launch."},
          {"day":90,"text":f"Compare changes in {primary.lower()} with the control over equal periods. Check margin and seasonality, then expand only if benefits exceed cost."}]
    if not findings:
        fact("Reviewed scope",summary[0],all_ids)
    info=dict(mapping={"period_data":period_data,"customer":cust,"date":date_col,"revenue":rev if money is not None else None},summary=" ".join(summary),warnings=warnings,kpis=kpis,findings=findings,
              definitions={"currency":currency,"revenue_column":cols.name[rev] if money is not None else "",
                           "date_column":cols.name[date_col] if dates or spans else ""},
              audit=sections,priorities=priorities,strategy=plan)
    from bobi_advisor import review_business
    periods=[(a,b,[i]) for a,b,i in spans] or [(a,b,ids) for (a,b),ids in months]
    review_business(rows,cols,info,project,metrics,money,periods,actions,
                    not mixed_units and not repeated_orders,cust,oid)
    return info,{"charts":charts},evidence


def interview(table,project):
    """Use existing review cards to disambiguate business-specific definitions."""
    from analyst_engine.product.questions import _q, _option
    cols=Columns(table)
    def ask(qid,title,prompt,choices):
        options=[_option(c,cols.name[c],"Use this column in the business review.") for c in choices]
        options.append(_option("withhold","Do not calculate this metric","Leave unsupported figures out of the review."))
        project["questions"].append(_q(qid,qid,title,prompt,
            "The definition affects the business review. Confirm it against your source.", "high",options))
    customers=[c for c in cols.order if identity(cols.name[c]) or key(cols.name[c]) in
               ("user","customer","buyer","client","subscriber","member","email","customeremail")]
    if customers:
        ask("business_customer","Confirm the customer identifier",
            "Which field consistently identifies one customer across transactions? Do not select a category or shared name.",customers)
    candidates=[c for c in cols.order if cols.kind[c]=="numeric" and
                key(cols.name[c]) in ("amount","total","revenue","sales","salesamount","saleamount","netrevenue",
                    "netsales","grossrevenue","totalrevenue","totalsales","orderamount","salesrevenue",
                    "transactionamount","invoiceamount","fees","bookingvalue","grosssales","netamount")]
    if candidates:
        ask("business_revenue","Confirm the revenue definition",
            "Which amount can be summed once per reviewed row as revenue? Exclude cumulative balances and repeated invoice totals.",candidates)
    dates=[c for c in cols.order if cols.kind[c]=="date"]
    if len(dates)>1:
        ask("business_date","Confirm the reporting date","Which date determines the business reporting period?",dates)


def progression(months,measure,primary,rows,customer):
    """Use adjacent calendar periods and never infer acquisition from a first sighting."""
    totals={a:measure(ids) for (a,_),ids in months}
    last=months[-1][0][0]
    prior_year=last.replace(year=last.year-1)
    results=[]
    if prior_year in totals:
        results.append(f"{primary} vs {prior_year:%Y-%m}: {display(totals[last]-totals[prior_year])} in {last:%Y-%m}.")
    continuous=all(a[1]+timedelta(days=1)==b[0] for (a,_),(b,_) in zip(months,months[1:]))
    if not continuous:
        return results+["Skipped momentum and recovery because a month is missing."]
    values=list(totals.values())
    if len(values)>=3:
        changes=[b-a for a,b in zip(values,values[1:])]
        results.append(f"{sum(d>0 for d in changes)} increases and {sum(d<0 for d in changes)} declines across {len(changes)} monthly transitions.")
        if min(changes)<0:
            i=changes.index(min(changes))
            recovery=next((j for j in range(i+2,len(values)) if values[j]>=values[i]),None)
            results.append(f"After the largest drop in {months[i+1][0][0]:%Y-%m}, "+
                           (f"{primary} recovered to its previous level in {recovery-i-1} month(s)." if recovery is not None else
                            f"{primary} had not recovered to the previous level by {last:%Y-%m}."))
    if len(values)>=6:
        results.append(f"{primary}, last three months vs preceding three: {display(sum(values[-3:])-sum(values[-6:-3]))}.")
    if customer:
        def buyers(idx):
            return {rows[i][customer] for i in months[idx][1]}
        prior,now=buyers(-2),buyers(-1)
        seen={rows[i][customer] for _,ids in months[:-1] for i in ids}
        results.append(f"{last:%Y-%m}: {len(now-seen)} first seen in comparable months, {len(now & prior)} retained from the prior month, "
                       f"{len(prior-now)} absent since last month. Absence alone does not establish churn.")
    return results


def financial_statement(rows,named,amount,money,kpi,sections,warnings):
    """Only explicit additive statement columns. No inferred allocations."""
    notes=[]
    def total(*names):
        values=amount(named(*names))
        return checked_sum(values) if values is not None else None
    net=total("netprofit","linenetprofit","netincome")
    if net is not None:
        kpi("Reported net profit",display(net),"Sum of supplied amounts")
        if money is not None and checked_sum(money)>0:
            kpi("Reported net margin",f"{net/checked_sum(money):.2%}")
        notes.append("Net profit uses reported values. Verify that each row covers a distinct amount without duplicated period totals.")
    cash_in=total("cashinflow","cashreceived")
    cash_out=total("cashoutflow","cashpaid")
    if cash_in is not None and cash_out is not None:
        if all(as_number(r[named("cashoutflow","cashpaid")])>=0 for r in rows):
            kpi("Net cash movement",display(cash_in-cash_out),"Inflows less positive outflows")
            notes.append(f"Recorded inflows {display(cash_in)} and outflows {display(cash_out)}. Opening balances are excluded.")
        else:
            warnings.append("Cash movement withheld. Confirm the sign convention for outflows.")
    for names,label in [(("operatingexpense","opex"),"Operating expenses"),(("discountamount",),"Discounts"),
                        (("refundamount",),"Recorded refund amounts")]:
        value=total(*names)
        if value is not None:
            kpi(label,display(value),"Reported amounts")
            notes.append(f"{label} are shown separately to avoid subtracting them twice.")
    if notes:
        sections.append(("Financial statement checks",notes))


def business_question(message):
    """Disambiguate May as a month in explicit comparisons without treating modal verbs as dates."""
    return re.sub(r"(?i)\b(compare|comparing|contrast)\s+may\b(?=\s+(?:and|to|with|versus|vs\.?|against)\s+)",
                  r"\1 from May",message)
