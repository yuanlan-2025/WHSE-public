"""WHSE benchmark interchange and paired model evaluation.

This is a WHSE-owned interchange schema inspired by public forecasting
benchmarks. It is NOT a claim of native ForecastBench file/API compatibility.
"""
from __future__ import annotations
import json, math, random
from pathlib import Path
from typing import Iterable

REQUIRED={"question_id","model_id","probability","outcome"}
def validate_rows(rows:Iterable[dict])->list[dict]:
    out=[];seen=set()
    for i,raw in enumerate(rows,1):
        row=dict(raw);missing=REQUIRED-set(row)
        if missing:raise ValueError(f"row {i}: missing {sorted(missing)}")
        q=str(row["question_id"]).strip();m=str(row["model_id"]).strip();p=float(row["probability"]);y=int(row["outcome"])
        if not q or not m:raise ValueError(f"row {i}: question_id/model_id must be non-empty")
        if not math.isfinite(p) or not 0<p<1:raise ValueError(f"row {i}: probability must be finite and strictly between 0 and 1")
        if y not in (0,1):raise ValueError(f"row {i}: outcome must be 0 or 1")
        key=(q,m)
        if key in seen:raise ValueError(f"duplicate question/model pair: {key}")
        seen.add(key);row.update(question_id=q,model_id=m,probability=p,outcome=y);out.append(row)
    return out
def load_jsonl(path:str|Path)->list[dict]:
    rows=[]
    with open(path,encoding="utf-8") as f:
        for n,line in enumerate(f,1):
            if line.strip():
                try:rows.append(json.loads(line))
                except json.JSONDecodeError as e:raise ValueError(f"invalid JSON at line {n}: {e}") from e
    return validate_rows(rows)
def write_jsonl(rows:Iterable[dict],path:str|Path)->None:
    clean=validate_rows(rows);p=Path(path);p.parent.mkdir(parents=True,exist_ok=True)
    with p.open("x",encoding="utf-8") as f:
        for row in clean:f.write(json.dumps(row,sort_keys=True,ensure_ascii=False)+"\n")
def model_report(rows:Iterable[dict])->dict:
    clean=validate_rows(rows);models={}
    for model in sorted({r["model_id"] for r in clean}):
        rs=[r for r in clean if r["model_id"]==model];outcomes=[r["outcome"] for r in rs];ps=[r["probability"] for r in rs]
        brier=sum((p-y)**2 for p,y in zip(ps,outcomes))/len(rs);ll=sum(-math.log(p if y else 1-p) for p,y in zip(ps,outcomes))/len(rs);bins=[]
        for lo in [i/10 for i in range(10)]:
            bucket=[r for r in rs if lo<=r["probability"]<lo+.1]
            if bucket:bins.append({"bin":f"{lo:.1f}-{lo+.1:.1f}","n":len(bucket),"mean_probability":sum(x["probability"] for x in bucket)/len(bucket),"observed_rate":sum(x["outcome"] for x in bucket)/len(bucket)})
        models[model]={"n":len(rs),"brier":brier,"log_loss":ll,"outcome_rate":sum(outcomes)/len(outcomes),"calibration_bins":bins}
    return {"n_rows":len(clean),"n_questions":len({r["question_id"] for r in clean}),"models":models}
def paired_brier_comparison(rows:Iterable[dict],model_a:str,model_b:str,bootstrap_samples:int=2000,seed:int=7)->dict:
    clean=validate_rows(rows)
    if bootstrap_samples<100:raise ValueError("bootstrap_samples must be >= 100")
    a={r["question_id"]:r for r in clean if r["model_id"]==model_a};b={r["question_id"]:r for r in clean if r["model_id"]==model_b};common=sorted(set(a)&set(b))
    if len(common)<2:raise ValueError("at least two shared questions are required")
    diffs=[]
    for q in common:
        if a[q]["outcome"]!=b[q]["outcome"]:raise ValueError(f"outcome mismatch for question {q}")
        y=a[q]["outcome"];diffs.append((a[q]["probability"]-y)**2-(b[q]["probability"]-y)**2)
    mean=sum(diffs)/len(diffs);rng=random.Random(seed);boots=[];n=len(diffs)
    for _ in range(bootstrap_samples):boots.append(sum(diffs[rng.randrange(n)] for _ in range(n))/n)
    boots.sort();lo=boots[int(.025*(bootstrap_samples-1))];hi=boots[int(.975*(bootstrap_samples-1))]
    return {"model_a":model_a,"model_b":model_b,"n_shared_questions":n,"mean_brier_difference_a_minus_b":mean,"bootstrap_95ci":[lo,hi],
      "interpretation":"model_a better" if hi<0 else "model_b better" if lo>0 else "inconclusive"}
