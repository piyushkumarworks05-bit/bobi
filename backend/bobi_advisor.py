"""Decision support over the confirmed extract. No provider computes a metric."""
from collections import defaultdict
from decimal import Decimal as D, ROUND_CEILING
from datetime import timedelta
import json
from analyst_engine.product.columns import as_number

from analyst_engine.errors import EngineError

# Input amounts are additive flows, not snapshots. Never average precomputed rates.
RATIOS = (
    ("Subscription", "Renewal rate","renewedaccounts","accountsduerenewal","Review non-renewals by tenure before changing terms."),
    ("Subscription", "Recurring revenue retention","retainedmrr","openingmrr","Separate contraction, cancellations and expansion by cohort."),
    ("Commerce","Return rate","unitsreturned","unitssold","Audit returns by SKU, delivery time and stated reason."),
    ("Commerce","Order cancellation rate","cancelledorders","ordersplaced","Check fulfilment delays separately from buyer cancellations."),
    ("Services","Billable utilisation","billablehours","availablehours","Separate unallocated time from training and non-billable work."),
    ("Manufacturing","Defect rate","defectiveunits","unitsproduced","Compare lots, shifts and supplier inputs before approving rework."),
    ("Transport","On-time delivery","ontimedeliveries","deliveries","Compare route mix, delivery windows and failed attempts."),
    ("Hospitality","Room occupancy","occupiedroomnights","availableroomnights","Check available inventory and rate changes by day of week."),
    ("Healthcare","Appointment no-show rate","noshowappointments","scheduledappointments","Review scheduling lead time and reminder coverage."),
    ("Education","Course completion","completions","enrolments","Compare cohorts with equal time to complete."),
    ("Restaurants","Food cost share","foodcost","foodsales","Separate purchase price, waste and menu mix."),
    ("Energy","Generation capacity utilisation","generatedmwh","availablemwh","Separate planned downtime and curtailment."),
    ("Sales","Win rate","wonopportunities","closedopportunities","Compare pipeline mix and sales cycle length."),
    ("Media","Paid circulation share","paidcopies","distributedcopies","Check promotions and distribution channel mix."),
    ("Payments","Payment success","successfulpayments","attemptedpayments","Separate retries, issuer declines and outages."),
)


def money(x):
    return f"{x:,.2f}"


def review_business(rows,cols,info,project,metrics,values,periods,actions,financial,customer,orders):
    from bobi_performance import key,checked_sum
    groups=defaultdict(list)
    for c,n in cols.name.items():
        groups[key(n)].append(c)
    audit=info["audit"]
    warnings=info["warnings"]
    checks=[]
    def numbers(name):
        if len(groups.get(name,[]))!=1:
            return None
        result=[as_number(r[groups[name][0]]) for r in rows]
        if any(x is None or not x.is_finite() or abs(x)>D("1e20") for x in result):
            return None
        return result

    def metric(label,value,note):
        info["kpis"].append(dict(label=label,value=value,note=note,change=None,trend=[]))

    for sector,label,num,den,advice in RATIOS:
        if not (groups.get(num) or groups.get(den)):
            continue
        if label in ("Food cost share","Recurring revenue retention") and not financial:
            continue
        n,d=numbers(num),numbers(den)
        if n is None or d is None:
            checks.append(f"{label} unavailable. Supply matching additive {num} and {den} columns.")
            continue
        bounded=label not in ("Food cost share","Recurring revenue retention")
        if any(a<0 or b<0 or (b==0 and a!=0) or (bounded and a>b) for a,b in zip(n,d)) or sum(d)==0:
            warnings.append(f"{label} withheld. Check the numerator, denominator and cohort definition.")
            continue
        a,b=checked_sum(n),checked_sum(d)
        reason=f"{cols.name[groups[num][0]]} / {cols.name[groups[den][0]]}"
        metric(label,f"{a/b:.2%}",reason)
        detail=f"{sector} · {label} {a/b:.2%} from {money(a)} / {money(b)}. {advice}"
        if len(periods)>1 and periods[-2][1]+timedelta(days=1)==periods[-1][0]:
            rates=[]
            for _,_,ids in periods[-2:]:
                divisor=sum(d[i] for i in ids)
                if divisor>0:
                    rates.append(sum(n[i] for i in ids)/divisor)
            if len(rates)==2:
                detail+=f" Change over the latest two periods: {(rates[1]-rates[0])*100:+.2f} percentage points."
        checks.append(detail)
    if checks:
        audit.append(("Industry measures",checks))
    financial_lines=[]
    def supplied(name):
        x=numbers(name)
        if x is not None and any(v<0 for v in x) and name!="grossprofit":
            warnings.append(f"Check negative {name} inputs before modelling.")
            return None
        return checked_sum(x) if x is not None else None
    if financial:
        variable,fixed=supplied("variablecost"),supplied("allocatedfixedcost")
        if values is not None and variable is not None and fixed is not None:
            sales=checked_sum(values)
            contribution=sales-variable
            if sales>0 and variable>=0 and fixed>=0:
                metric("Contribution margin",f"{contribution/sales:.2%}","Sales less variable costs, divided by sales")
                metric("Modelled operating result",money(contribution-fixed),"Assumes all variable and fixed costs are included")
                if contribution>0:
                    breakeven=fixed*sales/contribution
                    metric("Break-even revenue",money(breakeven),"Current contribution rate and allocated fixed cost")
                    financial_lines.append(f"Sales headroom above break-even {money(sales-breakeven)}. Fixed costs must be allocated once.")
                else:
                    financial_lines.append("Nonpositive contribution. Additional volume alone cannot cover positive fixed costs.")
                units=supplied("unitssold")
                if units and units>0:
                    metric("Contribution per unit",money(contribution/units),"Blended across products")
                    if contribution>0:
                        metric("Break-even units",str((fixed*units/contribution).to_integral_value(rounding=ROUND_CEILING)),"Constant sales mix")
        spend,acquired=supplied("acquisitionspend"),supplied("newcustomers")
        if spend is not None and acquired and spend>=0 and acquired>0:
            metric("Acquisition cost per customer",money(spend/acquired),"Aligned acquisition spend and new customers required")
        cash=[numbers(x) for x in ("openingcash","cashinflow","cashoutflow","closingcash")]
        if all(x is not None for x in cash):
            bad=[i for i,(o,a,b,c) in enumerate(zip(*cash)) if o+a-b!=c]
            financial_lines.append(f"Cash bridge: {len(rows)-len(bad)} of {len(rows)} rows reconcile opening cash plus inflows less outflows to closing cash.")
            if bad:
                warnings.append("Cash balances do not reconcile. Verify transfers and omitted flows before relying on cash movements.")
        gross=supplied("grossprofit")
        costs=supplied("cogs")
        if gross is not None and costs is not None and values is not None:
            gap=checked_sum(values)-costs-gross
            financial_lines.append(f"Calculated less reported gross profit: {money(gap)}.")
            if gap:
                warnings.append("Reported gross profit differs from revenue less cost of goods. Verify cost allocation.")
    if financial_lines:
        audit.append(("Financial checks and unit economics",financial_lines))

    net_fields=[x for x in ("netprofit","linenetprofit","netincome") if groups.get(x)]
    net=numbers(net_fields[0]) if financial and len(net_fields)==1 else None
    history=[]
    for a,b,ids in periods:
        point={"start":str(a),"end":str(b),"rows":len(ids)}
        if values is not None:
            point["revenue"]=str(checked_sum([values[i] for i in ids]))
        for c,name in ((customer,"customers"),(orders,"orders")):
            if c:
                point[name]=len({rows[i][c] for i in ids})
        if net is not None:
            point["net_profit"]=str(checked_sum([net[i] for i in ids]))
        if financial and "Gross profit" in metrics:
            point["gross_profit"]=str(metrics["Gross profit"](ids))
        history.append(point)
    info["history"]=history[-36:]
    info["scope"]={name:cols.name.get(c,"") for name,c in info["mapping"].items() if name!="period_data"}
    info["scope"]["profit_inputs"]=sorted(cols.name[c] for k in
        ("netprofit","linenetprofit","netincome","cogs","costofgoodssold","linecogs","unitcost","quantitysold","quantity","unitssold")
        for c in groups.get(k,[]))
    info["scope"]["business_type"]=project.get("business_type")
    info["scope"]["currency"]=info["definitions"]["currency"]
    info["scope"]["order"]=cols.name.get(orders,"")
    info["scope"]["status"]=next(((q.get("answer") or {}).get("option_id") for q in project["questions"] if q["id"]=="q_status"),"all")
    info["scope"]["frequency"]="fiscal" if info["mapping"]["period_data"] else "month"
    diagnostic=[]
    if len(history)>1 and values is not None:
        prev,last=history[-2:]
        if periods[-2][1]+timedelta(days=1)==periods[-1][0]:
            before,after=D(prev["revenue"]),D(last["revenue"])
            change=after-before
            for category in ("customers","orders"):
                if not prev.get(category) or not last.get(category):
                    continue
                count_effect=before*(D(last[category])-prev[category])/prev[category]
                mix=change-count_effect
                diagnostic.append(f"{category.capitalize()} {prev[category]} to {last[category]}. Count effect {money(count_effect)} at prior revenue per unit. Remaining yield and mix effect {money(mix)}. Together {money(change)}.")
            if diagnostic:
                diagnostic.insert(0,f"Revenue bridge from {prev['end']} to {last['end']}. These are alternative explanations of the same arithmetic difference. Do not add across bridges.")
            if change<0 and not info["mapping"]["period_data"]:
                actions.append((-change,"Management",f"Reconcile the {money(-change)} revenue decline through {last['end']} against price, demand and missing records.",periods[-2][2]+periods[-1][2]))
    if diagnostic:
        audit.append(("Performance investigation",diagnostic))
    if actions:
        # Amounts identify investigation priority, never an assumed return.
        objective=str(project.get("goal","")).lower()
        def rank(item):
            size,owner,task,_=item
            match=any(x in objective and x in task.lower() for x in ("margin","profit","cost","target","revenue","region"))
            return (match,size)
        ordered=sorted(actions,key=rank,reverse=True)
        info["priorities"]=[]
        for size,owner,task,ids in ordered[:6]:
            if owner=="Finance":
                alternative="Check reporting scope and exceptional costs against ledger entries."
                guard="Reconcile the margin to the ledger and check whether sales volume deteriorates."
            elif owner=="Sales":
                alternative="Check whether targets assumed a different launch date or territory."
                guard="Measure target attainment and contribution after sales incentives."
            else:
                alternative="Check stock availability, channel mix and reporting coverage before inferring demand loss."
                guard="Compare revenue and gross margin against an unaffected group over equal periods."
            info["priorities"].append(f"{owner} · {task} Exposure {money(size)} in {len(ids)} source rows. {alternative} {guard}")
        audit[:]=[(title,lines) for title,lines in audit if title!="Priorities by observed exposure"]
        audit.append(("Investigation priorities",info["priorities"]+["Ordered by alignment with the stated objective, then exposure. Amounts can overlap. No gains are assumed."]))
        info["strategy"][0]["text"]=info["priorities"][0]
    audit.append(("Decision standard",["Use the confirmed extract as a baseline. Set a target and record costs before changing operations. Compare equal periods and check alternatives before attributing an effect.",
                                        "Ask BOBI for /help to record goals, decisions and outcomes."]))


class GroundedSummary:
    """The model may prioritise evidence. Only the verified source wording is published."""
    def __init__(self,provider):
        self.provider=provider

    def __getattr__(self,key):
        return getattr(self.provider,key)

    def complete(self,messages,schema):
        from analyst_engine.consult.narrative import Narrative
        facts=json.loads(messages[-1]["content"])["DATA"]["findings"]
        lookup={f["id"]:f["text"] for f in facts}
        raw=self.provider.complete(messages,schema)
        try:
            parsed=Narrative.model_validate_json(raw)
        except ValueError as exc:
            raise EngineError("Summary did not identify valid findings.") from exc
        selected={}
        for para in parsed.paragraphs:
            if all(c in lookup for c in para.cites):
                for c in para.cites:
                    selected[c]={"text":lookup[c],"cites":[c]}
        if not selected:
            raise EngineError("Summary contains no supported findings.")
        return json.dumps({"paragraphs":list(selected.values())[:4]})
