"""Optional analyses for reviewed tables. Never mutate the source dataset."""
import csv
import io
import math
from collections import defaultdict
from statistics import mean
from analyst_engine.product.columns import as_date, as_number
from analyst_engine.product.service import ApiFailure


def check(ok, message):
    if not ok:
        raise ApiFailure(422, message)


def numeric(value):
    n = as_number(str(value))
    check(n is not None and abs(float(n)) <= 1e15, "Expected finite numeric values up to 10^15.")
    return float(n)


def relationships(path):
    from openpyxl import load_workbook
    from zipfile import ZipFile
    with ZipFile(path) as archive:
        check(sum(f.file_size for f in archive.infolist()) <= 12000000, "Workbook exceeds the expanded size limit.")
    candidates = defaultdict(list)
    budget = 100000
    with path.open("rb") as stream:
        book = load_workbook(stream, read_only=True, data_only=True, keep_links=False)
        try:
            check(len(book.worksheets) <= 32, "Use up to 32 sheets.")
            for sheet in book.worksheets:
                if sheet.sheet_state != "visible":
                    continue
                check((sheet.max_column or 0)<=150, "Use up to 150 columns.")
                rows = sheet.iter_rows(values_only=True)
                header = next(rows, ())
                cols = [[] for _ in header]
                for row in rows:
                    budget -= max(1,len(row))
                    check(budget>=0, "Use up to 100,000 cells.")
                    for col, value in zip(cols,row):
                        if value is not None:
                            col.append(str(value).strip())
                for key, values in zip(header,cols):
                    if key and len(set(values))>=2:
                        candidates[str(key).strip().casefold()].append((sheet.title,set(values),len(values)))
        finally:
            book.close()
    out=[]
    for key, group in candidates.items():
        if len(group)>32:
            continue
        for a, left, count in group:
            for b, right, size in group:
                if a==b or size!=len(right) or (count==len(left) and left==right and a>b):
                    continue
                overlap=len(left & right)/len(left)
                if overlap>=.8:
                    out.append(f"{a} → {b} on {key}: {overlap:.1%} of distinct nonblank values match a unique key.")
    return {"lines":out[:50] or ["No matching first-row headers with ≥80% key coverage."]}


def external(cfg):
    import re
    import httpx
    country=str(cfg.get("country","")).strip().upper()
    year=str(cfg.get("year",""))
    code=cfg.get("sector")
    check(re.fullmatch("[A-Z]{3}",country) and re.fullmatch("[12][0-9]{3}",year)
          and code in ("NV.IND.MANF.KD.ZG","NV.IND.TOTL.KD.ZG","NV.SRV.TOTL.KD.ZG","NV.AGR.TOTL.KD.ZG"),
          "Choose an ISO country code, sector and year.")
    url=f"https://api.worldbank.org/v2/country/{country}/indicator/{code}?format=json&date={year}"
    try:
        response=httpx.get(url,timeout=8).raise_for_status()
        item=response.json()[1][0]
        check(item["date"]==year and item["countryiso3code"]==country and item["indicator"]["id"]==code
              and item["value"] is not None,"No matching observation. Try another year.")
        return numeric(item["value"]), f'World Bank · {item["indicator"]["value"]} · {item["country"]["value"]} · {year} · {url}'
    except (httpx.HTTPError,IndexError,KeyError,ValueError,TypeError) as exc:
        raise ApiFailure(422,"No published observation available. Check country and year or try later.") from exc


def analyze(table, cfg):
    mode=cfg.get("model")
    fields={c["id"] for c in table.columns}
    def column(key):
        v=cfg.get(key)
        check(isinstance(v,str) and v in fields, "Select the required columns.")
        return v
    target=column("target")
    if mode=="worldbank":
        ref,source=external(cfg)
        values=[numeric(r[target]) for r in table.rows if r.get(target) not in (None,"")]
        check(values,"Choose a column with annual percentage growth rates.")
        actual=mean(values)
        return {"lines":[source,f"Sector growth {ref:.2f}%. Selected column mean {actual:.2f}% across {len(values)} values. Gap {actual-ref:+.2f} percentage points.",
                         "Sector value added is economic context. This is not a peer-company ranking. All nonblank rows are included."]}
    if mode=="benchmark":
        ref=numeric(cfg.get("reference"))
        source=str(cfg.get("source","")).strip()
        check(0<len(source)<=240,"Enter the benchmark publication, sector and period.")
        values=[numeric(r[target]) for r in table.rows if r.get(target) not in (None,"")]
        check(values,"No values to compare.")
        actual=mean(values)
        return {"lines":[f"User-supplied reference · {source}",f"Mean of {len(values)} observations: {actual:,.4f}. Reference: {ref:,.4f}. Difference: {actual-ref:+,.4f}.",
                         "Compare matching units, populations and time periods. Source has not been independently verified."]}
    date=column("date")
    customer=column("customer") if mode=="retention" else None
    if customer:
        from analyst_engine.product.columns import words
        label=next(c["name"] for c in table.columns if c["id"]==customer)
        check(not words(label) & {"type","segment","category","group","age","gender","region"},"Select individual customer identifiers, not a classification.")
    drivers=cfg.get("drivers",[]) if not customer else []
    check(isinstance(drivers,list) and all(isinstance(x,str) and x in fields for x in drivers),"Invalid predictors.")
    if not customer:
        check(mode=="forecast" and 1<=len(drivers)<=5 and len(set([target,date,*drivers]))==len(drivers)+2,"Choose one to five distinct drivers.")
    months=defaultdict(lambda:[0.]*(1+len(drivers)))
    accounts=defaultdict(lambda:defaultdict(float))
    for row in table.rows:
        d=as_date(row.get(date))
        check(d,"Use unambiguous dates without gaps or missing values.")
        m=d.year*12+d.month
        if customer:
            key=str(row.get(customer) or "").strip()
            check(key,"Customer IDs must be present.")
            accounts[key][m]+=numeric(row.get(target))
        for i,k in enumerate([target,*drivers]):
            months[m][i]+=numeric(row.get(k))
    times=sorted(months)
    check(times and times[-1]-times[0]+1==len(times),"Supply consecutive months.")
    if customer:
        check(len(times)>=4,"Supply at least four months of purchases.")
        end=times[-1]
        active=sum(max(a)>end-3 for a in accounts.values())
        exposure=sum(end-min(a) for a in accounts.values())
        lost=sum(max(a)<=end-3 for a in accounts.values())
        spend=sum(sum(a.values()) for a in accounts.values())/(exposure+len(accounts))
        lines=[f"{active} active customers · {lost} inactive ({lost/len(accounts):.1%}). Inactive means no purchase in the final three months.",
               f"Observed revenue per customer: {sum(sum(a.values()) for a in accounts.values())/len(accounts):,.2f}."]
        # Person-months at risk until first three-month lapse or censoring.
        risk=events=0
        for a in accounts.values():
            last=min(a)
            for t in range(last+1,end+1):
                risk+=1
                if t in a:
                    last=t
                elif t-last>=3:
                    events+=1
                    break
        if risk and events:
            lines.append(f"First-lapse rate: {events/risk:.2%} per month. Estimated revenue lifetime value: {spend*risk/events:,.2f} assuming constant lapse risk and average monthly spend. Excludes margins and discounting.")
        else:
            lines.append("No observed first lapse. Lifetime value cannot be estimated.")
        return {"lines":lines}
    import numpy as np
    check(len(times)>=12,"Supply at least 12 consecutive months.")
    matrix=np.array([months[t] for t in times])
    def predict(history, future):
        x=history[:,1:]
        scale=x.std(axis=0)
        check(np.all(scale>0),"Each driver needs historical variation.")
        z=(x-x.mean(axis=0))/scale
        beta=np.linalg.solve(z.T@z+np.eye(len(drivers)),z.T@(history[:,0]-history[:,0].mean()))
        return history[:,0].mean()+((future-x.mean(axis=0))/scale)@beta
    errors=[abs(predict(matrix[:i],matrix[i-1,1:])-matrix[i,0]) for i in range(len(times)-3,len(times))]
    base=mean(abs(matrix[i-1,0]-matrix[i,0]) for i in range(len(times)-3,len(times)))
    growth=numeric(cfg.get("growth",0))
    check(-100<=growth<=100,"Use a monthly driver change between -100 and 100 percent.")
    lines=[f"Monthly totals · ridge regression · last three one-month forecasts with unchanged drivers: MAE {mean(errors):,.2f} vs naïve {base:,.2f}.",
           f"All driver totals change by {growth:g}% monthly. Assumes complete months. Scenario only."]
    if base<=mean(errors):
        lines.append(f"Prefer the simpler last-value baseline ({matrix[-1,0]:,.2f} per month) on this three-period test. Driver scenarios below are exploratory.")
    else:
        lines.append("The driver model had lower error on this short test. Validate before relying on it.")
    for h in range(1,13):
        estimate=predict(matrix,matrix[-1,1:]*(1+growth/100)**h)
        check(math.isfinite(estimate),"Unstable forecast.")
        lines.append(f"Month +{h}: {estimate:,.2f}")
    return {"lines":lines}


def run(ws,p,owner,cfg):
    dataset=p["dataset_id"]
    mode=cfg.get("model")
    if mode=="relationships":
        path,name=ws.engine.original(dataset)
        check(name.lower().endswith(".xlsx"),"Upload an XLSX workbook to discover relationships.")
        return relationships(path)
    if mode=="versions":
        return {"lines":list(dict.fromkeys(e["version_id"] for e in ws.engine.history(dataset) if e["version_id"]))}
    if mode=="restore":
        version=cfg.get("snapshot")
        check(version and version in run(ws,p,owner,{"model":"versions"})["lines"],"Choose an available version.")
        table=ws.engine.read_table(dataset,version)
        stream=io.StringIO(newline="")
        writer=csv.writer(stream)
        writer.writerow([c["name"] for c in table.columns])
        writer.writerows([r.get(c["id"]) for c in table.columns] for r in table.rows)
        data=stream.getvalue().encode()
        check(len(data)<=2000000,"Snapshot exceeds the hosted import limit.")
        pid=ws.create(owner,p["name"][:140]+" (restored)",p.get("business_type","other"),p.get("goal") or "Review snapshot")["project_id"]
        ws.header=True
        check(ws.upload(pid,owner,data,"snapshot.csv")["status"]!="failed","Snapshot could not be imported.")
        return {"lines":["Data copied into a separate project. Open Home to review the restored table."]}
    return analyze(ws.engine.read_table(dataset,p["verified_version"]),cfg)
