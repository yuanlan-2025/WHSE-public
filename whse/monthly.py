"""Monthly forecast ledger and scoring primitives for WHSE.

Forecast records are append-only JSONL objects. The CLI refuses to overwrite an
existing ledger or to score an outcome before the target month has closed.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
from datetime import datetime, date
from pathlib import Path
from typing import Iterable
import csv, hashlib, json, math, os
from .pit import visible_rows as pit_visible_rows

ENGINE_VERSION = "1.3.0"

def parse_dt(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None: raise ValueError("timestamp must include timezone")
    return dt

def next_month(d: date) -> date:
    return date(d.year + (d.month == 12), 1 if d.month == 12 else d.month + 1, 1)

def sha256_file(path: str | Path) -> str:
    h=hashlib.sha256()
    with open(path,"rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""): h.update(block)
    return h.hexdigest()

def _record_digest(record: dict) -> str:
    payload={k:v for k,v in record.items() if k!="record_hash"}
    raw=json.dumps(payload,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()

def _append_immutable(path: str | Path, record: dict) -> None:
    p=Path(path);p.parent.mkdir(parents=True,exist_ok=True)
    prior=load_ledger(p) if p.exists() else []
    record["previous_record_hash"]=prior[-1].get("record_hash") if prior else None
    record["record_hash"]=_record_digest(record)
    fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_APPEND,0o644)
    with os.fdopen(fd,"a",encoding="utf-8") as f:
        f.write(json.dumps(record,ensure_ascii=False,sort_keys=True)+"\n");f.flush();os.fsync(f.fileno())

def load_ledger(path: str | Path) -> list[dict]:
    p=Path(path)
    if not p.exists(): return []
    rows=[]
    with p.open(encoding="utf-8") as f:
        for line_no,line in enumerate(f,1):
            if not line.strip(): continue
            try: rows.append(json.loads(line))
            except json.JSONDecodeError as e: raise ValueError(f"invalid ledger JSON at line {line_no}: {e}") from e
    previous=None
    for line_no,rec in enumerate(rows,1):
        if "record_hash" not in rec: raise ValueError(f"ledger integrity field missing at line {line_no}")
        if rec.get("previous_record_hash")!=previous: raise ValueError(f"ledger hash-chain break at line {line_no}")
        if _record_digest(rec)!=rec["record_hash"]: raise ValueError(f"ledger record hash mismatch at line {line_no}")
        previous=rec["record_hash"]
    return rows

def issue_event_forecast(*,ledger:str,forecast_id:str,geography:str,event_definition:str,resolution_source:str,cutoff:str,target_month:str,probability:float,model_id:str,model_version:str,evidence_manifest:str,notes:str="")->dict:
    cut=parse_dt(cutoff)
    if not forecast_id.strip() or not geography.strip() or not event_definition.strip() or not resolution_source.strip():
        raise ValueError("forecast_id, geography, operational event_definition, and resolution_source are required")
    if not (0.0<probability<1.0): raise ValueError("probability must be strictly between 0 and 1")
    try: target=date.fromisoformat(target_month+"-01")
    except ValueError as e: raise ValueError("target_month must use YYYY-MM") from e
    if target!=next_month(cut.date()): raise ValueError("target_month must be exactly the calendar month after the cutoff month")
    if not model_id.strip() or not model_version.strip(): raise ValueError("model_id and model_version are required")
    if evidence_manifest and not Path(evidence_manifest).is_file(): raise ValueError(f"evidence manifest does not exist: {evidence_manifest}")
    manifest_hash=sha256_file(evidence_manifest) if evidence_manifest else None
    record={"record_type":"event_forecast","engine_version":ENGINE_VERSION,"forecast_id":forecast_id,"geography":geography,
      "event_definition":event_definition,"resolution_source":resolution_source,"cutoff_at":cut.isoformat(),"target_month":target_month,
      "target_start":target.isoformat(),"target_end_exclusive":next_month(target).isoformat(),"probability":float(probability),
      "model_id":model_id,"model_version":model_version,"evidence_manifest":evidence_manifest or None,
      "evidence_manifest_sha256":manifest_hash,"notes":notes,"status":"OPEN","outcome":None,"scored_at":None}
    if any(x.get("forecast_id")==forecast_id for x in load_ledger(ledger)): raise ValueError(f"forecast_id already exists: {forecast_id}")
    _append_immutable(ledger,record);return record

def score_event_forecast(*,ledger:str,forecast_id:str,outcome:int,scored_at:str)->dict:
    if outcome not in (0,1): raise ValueError("binary outcome must be 0 or 1")
    now=parse_dt(scored_at);rows=load_ledger(ledger);matches=[x for x in rows if x.get("forecast_id")==forecast_id]
    if len(matches)!=1: raise ValueError("forecast_id must match exactly one ledger record")
    rec=matches[0]
    if rec.get("record_type")!="event_forecast": raise ValueError("record is not an event forecast")
    if rec.get("status")!="OPEN": raise ValueError("forecast is already scored; original records are immutable")
    if now.date()<date.fromisoformat(rec["target_end_exclusive"]): raise ValueError("cannot score before the target month has fully closed")
    p=rec["probability"]
    result={"forecast_id":forecast_id,"record_type":"event_score","target_month":rec["target_month"],"model_id":rec["model_id"],
      "geography":rec["geography"],"probability":p,"outcome":outcome,"brier_score":(p-outcome)**2,
      "log_loss":-math.log(max(1e-15,p if outcome else 1-p)),"scored_at":now.isoformat()}
    sidecar=str(ledger)+".scores.jsonl";prior=load_ledger(sidecar)
    if any(x.get("forecast_id")==forecast_id for x in prior): raise ValueError("forecast already has a score sidecar")
    _append_immutable(sidecar,result);return result

def issue_value_forecast(*,ledger:str,forecast_id:str,geography:str,series_id:str,unit:str,cutoff:str,target_month:str,prediction:float,lower:float,upper:float,interval_level:float,model_id:str,model_version:str,evidence_manifest:str="",notes:str="")->dict:
    cut=parse_dt(cutoff);target=date.fromisoformat(target_month+"-01")
    if target!=next_month(cut.date()): raise ValueError("target_month must be exactly the calendar month after the cutoff month")
    if not forecast_id.strip() or not geography.strip() or not series_id.strip() or not unit.strip(): raise ValueError("forecast_id, geography, series_id, and unit are required")
    if not all(math.isfinite(x) for x in (prediction,lower,upper,interval_level)): raise ValueError("prediction and interval values must be finite")
    if lower>prediction or prediction>upper: raise ValueError("require lower <= prediction <= upper")
    if not (0.0<interval_level<1.0): raise ValueError("interval_level must be between 0 and 1")
    if not model_id.strip() or not model_version.strip(): raise ValueError("model_id and model_version are required")
    if evidence_manifest and not Path(evidence_manifest).is_file(): raise ValueError(f"evidence manifest does not exist: {evidence_manifest}")
    manifest_hash=sha256_file(evidence_manifest) if evidence_manifest else None
    record={"record_type":"value_forecast","engine_version":ENGINE_VERSION,"forecast_id":forecast_id,"geography":geography,"series_id":series_id,"unit":unit,
      "cutoff_at":cut.isoformat(),"target_month":target_month,"target_start":target.isoformat(),"target_end_exclusive":next_month(target).isoformat(),
      "prediction":float(prediction),"lower":float(lower),"upper":float(upper),"interval_level":float(interval_level),"model_id":model_id,
      "model_version":model_version,"evidence_manifest":evidence_manifest or None,"evidence_manifest_sha256":manifest_hash,"notes":notes,"status":"OPEN"}
    if any(x.get("forecast_id")==forecast_id for x in load_ledger(ledger)): raise ValueError(f"forecast_id already exists: {forecast_id}")
    _append_immutable(ledger,record);return record

def score_value_forecast(*,ledger:str,forecast_id:str,actual:float,scored_at:str)->dict:
    now=parse_dt(scored_at)
    if not math.isfinite(actual): raise ValueError("actual must be finite")
    rows=load_ledger(ledger);matches=[x for x in rows if x.get("forecast_id")==forecast_id]
    if len(matches)!=1: raise ValueError("forecast_id must match exactly one ledger record")
    rec=matches[0]
    if rec.get("record_type")!="value_forecast": raise ValueError("record is not a numeric forecast")
    if now.date()<date.fromisoformat(rec["target_end_exclusive"]): raise ValueError("cannot score before the target month has fully closed")
    sidecar=str(ledger)+".scores.jsonl";prior=load_ledger(sidecar)
    if any(x.get("forecast_id")==forecast_id for x in prior): raise ValueError("forecast already has a score sidecar")
    result={"record_type":"value_score","forecast_id":forecast_id,"target_month":rec["target_month"],"model_id":rec["model_id"],
      "geography":rec["geography"],"series_id":rec["series_id"],"unit":rec["unit"],"prediction":rec["prediction"],"actual":float(actual),
      "absolute_error":abs(rec["prediction"]-actual),"squared_error":(rec["prediction"]-actual)**2,"interval_level":rec["interval_level"],
      "lower":rec["lower"],"upper":rec["upper"],"interval_hit":rec["lower"]<=actual<=rec["upper"],
      "interval_width":rec["upper"]-rec["lower"],"scored_at":now.isoformat()}
    _append_immutable(sidecar,result);return result

def value_metrics(scored:Iterable[dict])->dict:
    rows=list(scored)
    if not rows:return {"n":0,"mae":None,"rmse":None,"interval_coverage":None,"mean_interval_width":None}
    return {"n":len(rows),"mae":sum(x["absolute_error"] for x in rows)/len(rows),
      "rmse":math.sqrt(sum(x["squared_error"] for x in rows)/len(rows)),
      "interval_coverage":sum(bool(x["interval_hit"]) for x in rows)/len(rows),
      "mean_interval_width":sum(x["interval_width"] for x in rows)/len(rows)}

def event_metrics(scored:Iterable[dict])->dict:
    rows=list(scored)
    if not rows:return {"n":0,"brier":None,"log_loss":None,"base_rate":None}
    outcomes=[int(x["outcome"]) for x in rows];ps=[float(x["probability"]) for x in rows]
    brier=sum((p-y)**2 for p,y in zip(ps,outcomes))/len(rows)
    ll=sum(-math.log(max(1e-15,p if y else 1-p)) for p,y in zip(ps,outcomes))/len(rows)
    bins=[]
    for lo in (0.0,0.1,0.2,0.3,0.4,0.5,0.6,0.7,0.8,0.9):
        ix=[i for i,p in enumerate(ps) if lo<=p<lo+0.1 or (lo==0.9 and p==1.0)]
        if ix: bins.append({"range":f"{lo:.1f}-{lo+0.1:.1f}","n":len(ix),"mean_probability":sum(ps[i] for i in ix)/len(ix),"observed_frequency":sum(outcomes[i] for i in ix)/len(ix)})
    return {"n":len(rows),"brier":brier,"log_loss":ll,"base_rate":sum(outcomes)/len(rows),"calibration_bins":bins}

def beta_binomial_probability(monthly_outcomes:list[int],window:int=36,alpha:float=1.0,beta:float=1.0)->float:
    if any(x not in (0,1) for x in monthly_outcomes): raise ValueError("monthly outcomes must be binary")
    if window<1 or alpha<=0 or beta<=0: raise ValueError("window and beta prior parameters must be positive")
    xs=monthly_outcomes[-window:];return (alpha+sum(xs))/(alpha+beta+len(xs))

def load_monthly_csv(path:str)->list[dict]:
    required={"series_id","period","value","published_at","source_id","vintage_quality"}
    with open(path,newline="",encoding="utf-8-sig") as f:
        reader=csv.DictReader(f);missing=required-set(reader.fieldnames or [])
        if missing: raise ValueError(f"missing monthly columns: {sorted(missing)}")
        out=[]
        for n,row in enumerate(reader,2):
            period=date.fromisoformat(row["period"]+"-01");value=float(row["value"])
            if not math.isfinite(value): raise ValueError(f"non-finite value at line {n}")
            published_raw=(row.get("published_at") or "").strip()
            published=parse_dt(published_raw).isoformat() if published_raw else None
            if row["vintage_quality"] not in {"real_time","estimated","final_only","unknown","availability_date_only"}:
                raise ValueError(f"invalid vintage_quality at line {n}")
            availability_date=(row.get("availability_date") or "").strip()
            if availability_date: date.fromisoformat(availability_date)
            out.append({**row,"period":period.strftime("%Y-%m"),"value":value,
                "published_at":published,"availability_date":availability_date or None})
    return out

def visible_monthly(rows:list[dict],cutoff:str,strict:bool=True,*,evidence_root:str|Path|None=None)->list[dict]:
    return pit_visible_rows(rows,cutoff,strict=strict,final_data_pseudo=not strict,evidence_root=evidence_root)
