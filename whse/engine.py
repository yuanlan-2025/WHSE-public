from __future__ import annotations
from dataclasses import dataclass, asdict
from datetime import date
from collections import defaultdict
from typing import Iterable
import csv, json, math, hashlib, os

@dataclass(frozen=True)
class Row:
    entity_id: str
    indicator_id: str
    year: int
    value: float | None
    published_at: str | None
    source_id: str
    vintage_quality: str

@dataclass
class Forecast:
    cutoff_year: int
    target_year: int
    entity_id: str
    indicator_id: str
    model: str
    prediction: float
    last_value: float
    latest_observation_year: int
    observation_lag: int
    actual: float | None = None
    error: float | None = None

def load_csv(path: str) -> list[Row]:
    out=[]
    with open(path, newline='', encoding='utf-8-sig') as f:
        for x in csv.DictReader(f):
            val=(x.get('value') or '').strip()
            out.append(Row(x['entity_id'],x['indicator_id'],int(x['year']),None if val=='' else float(val),
                x.get('published_at') or None,x['source_id'],x.get('vintage_quality','unknown')))
    return out

def validate(rows: Iterable[Row]) -> list[str]:
    errors=[]; seen=set()
    for r in rows:
        k=(r.entity_id,r.indicator_id,r.year,r.published_at,r.source_id)
        if k in seen: errors.append(f'duplicate observation: {k}')
        seen.add(k)
        if not r.entity_id or not r.indicator_id: errors.append('empty entity_id or indicator_id')
        if r.year < 1800 or r.year > 2200: errors.append(f'invalid year: {r.year}')
        if r.value is not None and not math.isfinite(r.value): errors.append(f'non-finite value: {k}')
        if r.published_at:
            try: date.fromisoformat(r.published_at)
            except ValueError: errors.append(f'invalid published_at: {r.published_at}')
        if r.vintage_quality not in {'real_time','estimated','final_only','unknown'}:
            errors.append(f'invalid vintage_quality: {r.vintage_quality}')
    return errors

def resolve_rows(rows: Iterable[Row], cutoff_year: int | None=None, mode='strict_realtime') -> list[Row]:
    """Resolve revisions deterministically. strict_realtime uses only vintages published by cutoff.
    final_data_pseudo is an explicitly hindsight-prone diagnostic, never strict forecast evidence.
    latest_actual selects the latest available revision for scoring only.
    """
    eligible=[]
    cutoff=f'{cutoff_year}-12-31' if cutoff_year is not None else '9999-12-31'
    for r in rows:
        if r.value is None: continue
        if mode == 'strict_realtime':
            if cutoff_year is None or r.year>cutoff_year or not r.published_at or r.published_at>cutoff: continue
            if r.vintage_quality not in {'real_time','estimated'}: continue
        elif mode == 'final_data_pseudo':
            if cutoff_year is None or r.year>cutoff_year: continue
            if r.vintage_quality not in {'real_time','estimated','final_only'}: continue
            if r.published_at and r.published_at>cutoff and r.vintage_quality!='final_only': continue
        elif mode == 'latest_actual':
            pass
        else: raise ValueError(f'unknown data mode: {mode}')
        eligible.append(r)
    by_key=defaultdict(list)
    for r in eligible: by_key[(r.entity_id,r.indicator_id,r.year)].append(r)
    resolved=[]
    for key, versions in by_key.items():
        latest_date=max((x.published_at or '') for x in versions)
        latest=[x for x in versions if (x.published_at or '')==latest_date]
        values={x.value for x in latest}
        if len(values)>1:
            raise ValueError(f'ambiguous latest vintage for {key} at {latest_date or "unknown date"}; source must provide a release date or explicit priority')
        resolved.append(sorted(latest,key=lambda x:x.source_id)[-1])
    return sorted(resolved,key=lambda x:(x.entity_id,x.indicator_id,x.year))

def visible_rows(rows: Iterable[Row], cutoff_year: int, strict: bool=True) -> list[Row]:
    return resolve_rows(rows,cutoff_year,'strict_realtime' if strict else 'final_data_pseudo')

def series_map(rows: Iterable[Row]):
    d=defaultdict(dict)
    for r in rows: d[(r.entity_id,r.indicator_id)][r.year]=r.value
    return d

def consecutive_tail(hist: dict[int,float], n: int):
    if not hist: return None
    end=max(hist); years=list(range(end-n+1,end+1))
    if any(y not in hist for y in years): return None
    return [hist[y] for y in years]

def persistence(history: list[float]) -> float: return history[-1]

def trend(history: list[float], damp: float=0.65, lookback: int=5) -> float:
    h=history[-(lookback+1):]
    if len(h)<2:return h[-1]
    changes=[b-a for a,b in zip(h[:-1],h[1:])]
    changes.sort(); m=len(changes)//2
    med=changes[m] if len(changes)%2 else (changes[m-1]+changes[m])/2
    return h[-1]+damp*med

def ridge_solve(X,y,alpha=2.0):
    if not X:return []
    p=len(X[0]); A=[[0.0]*p for _ in range(p)]; b=[0.0]*p
    for row,target in zip(X,y):
        for i in range(p):
            b[i]+=row[i]*target
            for j in range(p):A[i][j]+=row[i]*row[j]
    for i in range(p):A[i][i]+=0 if i==0 else alpha
    for i in range(p):
        pivot=max(range(i,p),key=lambda k:abs(A[k][i]))
        if abs(A[pivot][i])<1e-12:continue
        A[i],A[pivot]=A[pivot],A[i];b[i],b[pivot]=b[pivot],b[i]
        z=A[i][i]
        for j in range(i,p):A[i][j]/=z
        b[i]/=z
        for k in range(p):
            if k==i:continue
            z=A[k][i]
            for j in range(i,p):A[k][j]-=z*A[i][j]
            b[k]-=z*b[i]
    return b

def pooled_ridge_predict(series: dict, target_key, lags=3, alpha=5.0):
    X=[];y=[]
    for hist in series.values():
        if not hist:continue
        for target_year in sorted(hist):
            ys=list(range(target_year-lags,target_year+1))
            if any(z not in hist for z in ys):continue
            vals=[hist[z] for z in ys];base=max(abs(vals[-2]),1.0)
            X.append([1.0]+[vals[-1-j]/base for j in range(1,lags+1)])
            y.append((vals[-1]-vals[-2])/base)
    if len(X)<max(12,lags*3):return None
    h=series[target_key]
    vals=consecutive_tail(h,lags+1)
    if vals is None:return None
    coef=ridge_solve(X,y,alpha);base=max(abs(vals[-1]),1.0)
    feats=[1.0]+[vals[-1-j]/base for j in range(1,lags+1)]
    delta=sum(a*b for a,b in zip(coef,feats))*base
    changes=[abs(h[z]-h[z-1]) for z in range(min(h)+1,max(h)+1) if z in h and z-1 in h]
    span=max(changes or [0.0]);delta=max(-3*span,min(3*span,delta))
    return vals[-1]+delta

def make_predictions(rows,cutoff_year,mode='strict_realtime'):
    visible=resolve_rows(rows,cutoff_year,mode);sm=series_map(visible);out=[]
    for key,h in sm.items():
        if len(h)<3:continue
        latest=max(h);lag=cutoff_year-latest
        if lag<0 or lag>2:continue
        vals=[h[y] for y in sorted(h)]
        tail=[]
        for yy in range(latest,-1,-1):
            if yy not in h: break
            tail.append(h[yy])
        tail.reverse()
        preds={'persistence':persistence(vals),'trend':trend(tail) if len(tail)>=2 else persistence(vals)}
        peers={k:v for k,v in sm.items() if k[1]==key[1]}
        pr=pooled_ridge_predict(peers,key)
        if pr is not None:preds['pooled_ridge']=pr
        for name,p in preds.items():
            out.append(Forecast(cutoff_year,cutoff_year+1,key[0],key[1],name,float(p),float(vals[-1]),latest,lag))
    return out

def attach_actuals(preds,rows,target_year,eval_vintage='latest'):
    if eval_vintage!='latest':raise ValueError('v0.2 supports latest actuals only; preserve original vintages for later audit')
    actual_rows=resolve_rows([r for r in rows if r.year==target_year],None,'latest_actual')
    actual={(r.entity_id,r.indicator_id):r.value for r in actual_rows}
    for p in preds:
        a=actual.get((p.entity_id,p.indicator_id));p.actual=a
        if a is not None:p.error=p.prediction-a
    return preds

def metrics(preds):
    groups=defaultdict(list)
    for p in preds:
        if p.actual is not None:groups[(p.model,p.indicator_id)].append(p)
    report={}
    for (model,ind),xs in sorted(groups.items()):
        es=[p.prediction-p.actual for p in xs]
        mae=sum(abs(e) for e in es)/len(es);rmse=math.sqrt(sum(e*e for e in es)/len(es))
        smape=sum(0 if abs(p.prediction)+abs(p.actual)==0 else 2*abs(p.prediction-p.actual)/(abs(p.prediction)+abs(p.actual)) for p in xs)/len(xs)
        dirs=[(p.prediction-p.last_value)*(p.actual-p.last_value)>=0 for p in xs]
        report.setdefault(model,{})[ind]={'n':len(xs),'mae':mae,'rmse':rmse,'smape':smape,'directional_accuracy':sum(dirs)/len(dirs) if dirs else None,
            'mean_observation_lag':sum(p.observation_lag for p in xs)/len(xs)}
    for model,inds in report.items():
        for ind,m in inds.items():
            base=report.get('persistence',{}).get(ind)
            m['skill_vs_persistence']=(1-m['mae']/base['mae']) if base and base['mae']>0 else None
    return report

def run_backtest(rows,start_year,end_year,mode='strict_realtime'):
    forecasts=[]
    for target in range(start_year,end_year+1):
        preds=make_predictions(rows,target-1,mode)
        attach_actuals(preds,rows,target)
        forecasts.extend(preds)
    return forecasts,metrics(forecasts)

def fingerprint(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()

def write_report(forecasts,report,out_dir,source_hash=None,data_mode='strict_realtime'):
    os.makedirs(out_dir,exist_ok=True)
    fields=list(asdict(forecasts[0]).keys()) if forecasts else list(Forecast.__dataclass_fields__)
    with open(os.path.join(out_dir,'forecasts.csv'),'w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();[w.writerow(asdict(p)) for p in forecasts]
    payload={'engine_version':'0.4.1','source_sha256':source_hash,'data_mode':data_mode,
        'interpretation':'STRICT_POINT_IN_TIME' if data_mode=='strict_realtime' else 'FINAL_DATA_PSEUDO_BACKTEST_NOT_REALTIME_EVIDENCE',
        'forecast_count':len(forecasts),'metrics':report}
    with open(os.path.join(out_dir,'metrics.json'),'w',encoding='utf-8') as f:json.dump(payload,f,indent=2)
    return payload
