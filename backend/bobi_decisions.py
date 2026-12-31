"""Owner-scoped decision register accessed through Ask. No LLM or external actions."""
from datetime import date
from decimal import Decimal as D, InvalidOperation
from analyst_engine.product.service import ApiFailure

HELP = """Use | between fields. Enter dates as YYYY-MM-DD.
/review or /plans
/remember private note or /memory
/edit note ID | new text or /forget note ID
/scenario sales | variable cost | fixed cost | volume change % | price change %
/plan priority number | revenue, gross_profit, net_profit, customers, orders or rows | target | owner | deadline
/start plan ID | implementation date
/evaluate plan ID | reviewed project name | total cost | contribution %
/close plan ID or /remove plan ID or /clear-scenario
Plan details and scenarios appear in reports. Private notes stay separate."""
TITLE="Decisions and measured outcomes"


def number(text):
    x=D(text)
    if not x.is_finite() or x<0 or x>D("1e15") or x.as_tuple().exponent < -6:
        raise ValueError
    return x


def describe(p):
    lines=[]
    for key,item in p.get("plans",{}).items():
        stale=item["version"]!=p["verified_version"] or item["scope"]!=p["insights"]["scope"]
        status="Historical baseline" if stale else item["state"]
        if not stale and status!="Closed" and item["due"]<str(date.today()):
            status+=" (deadline passed)"
        lines.append(f'#{key} {status}. {item["owner"]} · {item["task"]} '
                     f'{item["metric"]} from {item["base"]} through {item["end"]} to {item["target"]} by {item["due"]}. '
                     f'Implementation {item.get("start","pending")}.')
        lines.extend(item["results"])
    return lines


def refresh(p):
    audit=p["insights"]["audit"]
    audit[:]=[s for s in audit if s[0]!=TITLE]
    lines=describe(p)
    if p.get("scenario") and p["scenario"]["version"]==p["verified_version"]:
        lines.append(p["scenario"]["result"])
    if lines:
        audit.append((TITLE,lines))


def scenario(args):
    sales,variable,fixed=map(number,args[:3])
    def percent(s):
        x=number(s.removeprefix("-"))
        if x>100:
            raise ValueError
        return (-x if s.startswith("-") else x)/100
    volume,price=map(percent,args[3:])
    if len(args)!=5 or not sales:
        raise ValueError
    contribution=sales*(1+price)-variable
    base=sales-variable-fixed
    result=contribution*(1+volume)-fixed
    threshold=f"{fixed/contribution:.2%} of initial volume" if contribution>0 else "unavailable with nonpositive contribution"
    return (f"Illustrative scenario. Sales {sales}, variable cost {variable}, fixed cost {fixed}. "
            f"Volume {volume:+.2%}, price {price:+.2%}, constant unit cost and mix. "
            f"Operating result {base:,.2f} to {result:,.2f}, change {result-base:+,.2f}. "
            f"Break-even {threshold}.")


def evaluate(ws,owner,item,args):
    _,name,cost,margin=args
    cost,margin=number(cost),number(margin)
    if margin>100 or not item.get("start") or item["state"]=="Closed":
        raise ValueError
    matches=[x for x in ws.store.list(owner) if x["name"]==name]
    if len(matches)!=1:
        return "Use a unique, reviewed project name in your account."
    other=ws._ready(matches[0]["project_id"],owner)
    info=other["insights"]
    metric=item["metric"]
    if item["scope"]!=info["scope"] or not info["history"] or (metric in ("revenue","gross_profit","net_profit") and info["scope"]["currency"] in ("NONE","","Unknown",None)):
        return "Scope mismatch or no complete comparison period. Check fields, currency and exclusions."
    base,target=D(item["base"]),D(item["target"])
    if metric not in info["history"][-1]:
        return "Comparison measure unavailable."
    if any(x["end"]==item["end"] and (x["start"]!=item["from"] or D(x[metric])!=base)
           for x in info["history"]):
        return "Baseline changed in the new data. Review revisions first."
    row=info["history"][-1]
    if row["start"]<item["start"] or metric not in row:
        return "Supply a complete period starting on or after implementation."
    actual=D(row[metric])
    delta=actual-base
    progress=delta/(target-base)
    timing="by deadline" if row["end"]<=item["due"] else "after deadline"
    result=(f'{name} version {other["verified_version"]}, {row["start"]} to {row["end"]} '
            f'({timing}). Actual {actual}, change {delta:+,.2f}, progress {progress:.1%}. '
            f'Cost {cost}. ')
    if metric=="gross_profit":
        result+=f"Gross profit change less cost {delta-cost:,.2f}. "
    if metric=="revenue":
        result+=f"At {margin}% contribution, change less cost {delta*margin/100-cost:,.2f}. "
    result+="Observed comparison only. Check seasonality, coverage and control groups before attributing impact."
    if result in item["results"]:
        return "Already recorded."
    if len(item["results"])>=12:
        return "This decision already has twelve observations."
    item["results"].append(result)
    item["state"]="Measured"
    return result


def command(ws,p,owner,message):
    if p.get("owner",owner)!=owner:
        raise ApiFailure(404,"Project not found.")
    parts=message.strip().split(maxsplit=1)
    op=parts[0].lower()
    content=parts[1] if len(parts)>1 else ""
    args=[v.strip() for v in content.split("|")]
    key=args[0]
    notes=p.setdefault("decision_notes",{})
    plans=p.setdefault("plans",{})
    info=p["insights"]
    version=p["verified_version"]
    result="Saved."
    def insert(group,value):
        if len(group)>=30:
            raise ValueError
        p["decision_seq"]=p.get("decision_seq",0)+1
        index=str(p["decision_seq"])
        group[index]=value
        return "Saved #"+index
    try:
        if op=="/review":
            return "\n".join([info["summary"],*[f"{n}. {x}" for n,x in enumerate(info["priorities"],1)],*info["warnings"]])
        if op=="/plans":
            return "\n".join(describe(p)) or "No plans yet. Use /help."
        if op=="/memory":
            return "\n".join(f'#{k} (version {v["version"]}) {v["text"]}' for k,v in notes.items()) or "No saved notes."
        if op=="/remember" and content:
            result=insert(notes,dict(text=content,version=version))
        elif op=="/edit" and key in notes and len(args)==2 and args[1]:
            notes[key]=dict(text=args[1],version=version)
        elif op=="/forget" and key in notes:
            del notes[key]
        elif op=="/scenario":
            result=scenario(args)
            p["scenario"]=dict(version=version,result=result)
        elif op=="/clear-scenario":
            p.pop("scenario",None)
        elif op=="/plan":
            priority,metric,target,lead,due=args
            if not info["history"]:
                return "A complete reporting period is required."
            row=info["history"][-1]
            if (metric not in ("customers","revenue","gross_profit","net_profit","orders","rows") or metric not in row
                    or not 1<=int(priority)<=len(info["priorities"]) or not 0<len(lead)<=80
                    or date.fromisoformat(due)<=date.fromisoformat(row["end"])
                    or number(target)==D(row[metric]) or (metric in ("customers","orders","rows") and number(target)%1)):
                raise ValueError
            result=insert(plans,{"task":info["priorities"][int(priority)-1],"metric":metric,
                "base":str(row[metric]),"end":row["end"],"from":row["start"],"version":version,
                "scope":info["scope"],"state":"Planned","target":target,"owner":lead,
                "due":str(date.fromisoformat(due)),"results":[]})
        elif op=="/remove" and key in plans:
            del plans[key]
        elif op in ("/start","/evaluate","/close") and key in plans:
            item=plans[key]
            if item["version"]!=version or item["scope"]!=info["scope"]:
                return "Historical baseline. Create a new plan for this version."
            if op=="/start":
                _,start=args
                start=date.fromisoformat(start)
                if item["state"]!="Planned" or not item["end"]<str(start)<=item["due"] or start>date.today():
                    raise ValueError
                item.update(start=str(start),state="Started")
            elif op=="/evaluate":
                result=evaluate(ws,owner,item,args)
            else:
                item["state"]="Closed"
        else:
            return HELP
    except (ValueError,InvalidOperation,KeyError,ApiFailure):
        return "Check the ID, fields, dates and assumptions.\n"+HELP
    refresh(p)
    ws.store.save(p)
    return result
