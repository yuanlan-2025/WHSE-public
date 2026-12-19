"""Transparent conflict event-count forecasting primitives (stdlib only)."""
from __future__ import annotations
from datetime import date, datetime
from pathlib import Path
import csv, math

REQUIRED={"geography_id","parent_id","geography_level","period","event_count","published_at","source_id"}
def _month(value:str)->date:
    try:return date.fromisoformat(value+"-01")
    except ValueError as exc:raise ValueError(f"period must use YYYY-MM: {value}") from exc
def _aware(value:str)->datetime:
    dt=datetime.fromisoformat(value.replace("Z","+00:00"))
    if dt.tzinfo is None:raise ValueError("published_at/cutoff must include timezone")
    return dt
def load_conflict_csv(path:str|Path)->list[dict]:
    with open(path,newline="",encoding="utf-8-sig") as f:
        reader=csv.DictReader(f);missing=REQUIRED-set(reader.fieldnames or [])
        if missing:raise ValueError(f"missing conflict columns: {sorted(missing)}")
        out=[]
        for n,r in enumerate(reader,2):
            count=float(r["event_count"])
            if not math.isfinite(count) or count<0 or not count.is_integer():raise ValueError(f"event_count must be a finite nonnegative integer at line {n}")
            if not all(r[k].strip() for k in ("geography_id","geography_level","source_id")):raise ValueError(f"empty required geography/source field at line {n}")
            out.append({**r,"period_date":_month(r["period"]),"event_count":int(count),"published_dt":_aware(r["published_at"])})
    return out
def asof_panel(rows:list[dict],cutoff:str)->list[dict]:
    cut=_aware(cutoff);chosen={}
    for r in rows:
        if r["published_dt"]<=cut:
            key=(r["geography_id"],r["period"])
            if key not in chosen or r["published_dt"]>chosen[key]["published_dt"]:chosen[key]=r
    return sorted(chosen.values(),key=lambda r:(r["geography_id"],r["period_date"]))
def _contiguous(rows:list[dict])->bool:
    return all((b["period_date"].year*12+b["period_date"].month)-(a["period_date"].year*12+a["period_date"].month)==1 for a,b in zip(rows,rows[1:]))
def forecast_count(history:list[dict],method:str="recent_mean",window:int=6)->float:
    if not history:raise ValueError("at least one historical observation is required")
    if window<1:raise ValueError("window must be >= 1")
    if not _contiguous(history):raise ValueError("history must be contiguous monthly observations; do not silently fill gaps")
    ys=[int(r["event_count"]) for r in history]
    if method=="recent_mean":xs=ys[-window:];return sum(xs)/len(xs)
    if method=="last_value":return float(ys[-1])
    if method=="seasonal_naive":
        if len(ys)<12:raise ValueError("seasonal_naive requires at least 12 months")
        return float(ys[-12])
    if method=="pooled_trend":
        xs=ys[-window:];n=len(xs);xb=(n-1)/2;yb=sum(xs)/n;den=sum((i-xb)**2 for i in range(n))
        slope=sum((i-xb)*(y-yb) for i,y in enumerate(xs))/den if den else 0.0
        return max(0.0,yb+slope)
    raise ValueError(f"unknown count method: {method}")
def empirical_interval(point:float,absolute_residuals:list[float],level:float=.8)->tuple[float,float]:
    if not math.isfinite(point) or point<0:raise ValueError("point forecast must be finite and nonnegative")
    if not 0<level<1:raise ValueError("level must be between 0 and 1")
    if not absolute_residuals:raise ValueError("out-of-sample residuals are required")
    if any(not math.isfinite(x) or x<0 for x in absolute_residuals):raise ValueError("residuals must be finite and nonnegative")
    xs=sorted(absolute_residuals);rank=min(len(xs)-1,max(0,math.ceil((len(xs)+1)*level)-1));radius=xs[rank]
    return max(0.0,point-radius),point+radius
def rolling_origin_residuals(rows:list[dict],method:str="recent_mean",min_train:int=6,window:int=6)->list[dict]:
    ordered=sorted(rows,key=lambda r:r["period_date"]);out=[]
    for i in range(min_train,len(ordered)):
        hist=ordered[:i]
        if not _contiguous(ordered[:i+1]):continue
        try:pred=forecast_count(hist,method,window)
        except ValueError:continue
        actual=int(ordered[i]["event_count"])
        out.append({"target_period":ordered[i]["period"],"prediction":pred,"actual":actual,"absolute_error":abs(actual-pred),"signed_error":actual-pred,"method":method})
    return out
def bottom_up_reconcile(forecasts:dict[str,float],parent_of:dict[str,str|None])->dict[str,float]:
    if set(forecasts)-set(parent_of):raise ValueError("parent_of must define every forecast geography")
    if any(not math.isfinite(v) or v<0 for v in forecasts.values()):raise ValueError("forecasts must be finite and nonnegative")
    children={}
    for node,parent in parent_of.items():
        if parent is not None:children.setdefault(parent,[]).append(node)
    result=dict(forecasts);visiting=set();done=set()
    def total(node):
        if node in visiting:raise ValueError("geography hierarchy contains a cycle")
        if node in done:return result.get(node,0.0)
        visiting.add(node);kids=children.get(node,[])
        if kids:result[node]=sum(total(k) for k in kids)
        visiting.remove(node);done.add(node);return result.get(node,0.0)
    for node,parent in parent_of.items():
        if parent is None:total(node)
    for node in parent_of:
        if node not in done:total(node)
    return result
def build_forecast(rows:list[dict],cutoff:str,target_month:str,method:str="recent_mean",window:int=6,min_history:int=6)->list[dict]:
    cut=_aware(cutoff);target=_month(target_month);nextm=date(cut.year+(cut.month==12),1 if cut.month==12 else cut.month+1,1)
    if target!=nextm:raise ValueError("target_month must be the calendar month after cutoff month")
    visible=asof_panel(rows,cutoff);grouped={}
    for r in visible:
        if r["period_date"]<target:grouped.setdefault(r["geography_id"],[]).append(r)
    out=[]
    for geo,hist in sorted(grouped.items()):
        hist=sorted(hist,key=lambda r:r["period_date"])
        if len(hist)<min_history or not _contiguous(hist):continue
        last=hist[-1];point=forecast_count(hist,method,window)
        out.append({"geography_id":geo,"parent_id":last.get("parent_id") or None,"geography_level":last["geography_level"],"target_month":target_month,"prediction_count":point,"method":method,"history_n":len(hist),"history_start":hist[0]["period"],"history_end":hist[-1]["period"],"cutoff_at":cut.isoformat(),"latest_visible_publication":max(x["published_dt"] for x in hist).isoformat(),"source_ids":sorted({x["source_id"] for x in hist}),"data_vintage_warning":"strict real-time validity requires historical source vintages; final/revised data is not a live backtest"})
    return out
def count_to_occurrence_probability(history:list[dict],expected_count:float,distribution:str="negative_binomial")->float:
    if not history:raise ValueError("history is required to estimate count dispersion")
    if not math.isfinite(expected_count) or expected_count<0:raise ValueError("expected_count must be finite and nonnegative")
    ys=[float(r["event_count"]) for r in history];mu=expected_count
    if mu==0:return 0.0
    if distribution=="poisson":return min(1.0,max(0.0,1.0-math.exp(-mu)))
    if distribution!="negative_binomial":raise ValueError("distribution must be poisson or negative_binomial")
    if len(ys)<2:raise ValueError("negative-binomial dispersion requires at least two observations")
    mean=sum(ys)/len(ys);variance=sum((x-mean)**2 for x in ys)/(len(ys)-1)
    if variance<=mean+1e-12:return min(1.0,max(0.0,1.0-math.exp(-mu)))
    shape=max(1e-9,mean*mean/(variance-mean));p_zero=(shape/(shape+mu))**shape
    return min(1.0,max(0.0,1.0-p_zero))
def evaluate_rolling_origin(rows:list[dict],method:str="recent_mean",min_train:int=12,window:int=6,distribution:str="negative_binomial")->dict:
    ordered=sorted(rows,key=lambda r:r["period_date"]);records=[]
    for i in range(min_train,len(ordered)):
        hist=ordered[:i]
        if not _contiguous(ordered[:i+1]):continue
        pred=forecast_count(hist,method,window);actual=int(ordered[i]["event_count"]);prob=count_to_occurrence_probability(hist,pred,distribution)
        records.append({"period":ordered[i]["period"],"prediction":pred,"actual":actual,"absolute_error":abs(actual-pred),"squared_error":(actual-pred)**2,"occurrence_probability":prob,"occurrence":int(actual>0)})
    if not records:raise ValueError("no evaluable origins; need contiguous history beyond min_train")
    n=len(records);mae=sum(x["absolute_error"] for x in records)/n;rmse=math.sqrt(sum(x["squared_error"] for x in records)/n)
    dev=[];brier=[];logloss=[]
    for x in records:
        y=x["actual"];mu=max(x["prediction"],1e-12);dev.append(2*(mu-y+(y*math.log(y/mu) if y>0 else 0.0)))
        p=min(1-1e-12,max(1e-12,x["occurrence_probability"]));o=x["occurrence"];brier.append((p-o)**2);logloss.append(-(o*math.log(p)+(1-o)*math.log(1-p)))
    return {"method":method,"distribution":distribution,"n_origins":n,"count":{"mae":mae,"rmse":rmse,"mean_poisson_deviance":sum(dev)/n},
      "occurrence":{"brier":sum(brier)/n,"log_loss":sum(logloss)/n,"base_rate":sum(x["occurrence"] for x in records)/n},
      "records":records,"interpretation":"Occurrence probabilities are derived from the count distribution; they are not an independently fitted escalation model."}
