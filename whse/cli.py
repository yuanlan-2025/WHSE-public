import argparse,json
from .engine import load_csv,validate,run_backtest,write_report,fingerprint
from .benchmark import load_jsonl as load_benchmark_jsonl,model_report as benchmark_model_report,paired_brier_comparison
from .conflict import load_conflict_csv,build_forecast,evaluate_rolling_origin
from .ucdp_api import fetch_snapshot,write_snapshot,monthly_counts,write_monthly_csv
from .ucdp_csv import fetch_public_csv,write_public_snapshot
from .monthly import issue_event_forecast,score_event_forecast,issue_value_forecast,score_value_forecast,load_monthly_csv,visible_monthly,load_ledger,event_metrics,value_metrics
from .macro import evaluate_macro,evaluate_macro_suite,evaluate_macro_nested
from .provenance import build_manifest,write_manifest,verify_manifest
from .pit import visible_calendar_events

def main():
 p=argparse.ArgumentParser(prog="whse");sub=p.add_subparsers(dest="cmd",required=True)
 v=sub.add_parser("validate");v.add_argument("csv")
 b=sub.add_parser("backtest");b.add_argument("csv");b.add_argument("--start-year",type=int,required=True);b.add_argument("--end-year",type=int,required=True);b.add_argument("--out",default="runs/latest");b.add_argument("--data-mode",choices=["strict_realtime","final_data_pseudo"],default="strict_realtime")
 m=sub.add_parser("validate-monthly");m.add_argument("csv");m.add_argument("--cutoff",required=True);m.add_argument("--allow-final",action="store_true");m.add_argument("--evidence-root",default=".")
 cp=sub.add_parser("calendar-pit-audit",help="Audit which archived release-calendar events were knowable at a historical cutoff");cp.add_argument("jsonl",help="Archived scheduled_release_events JSONL");cp.add_argument("--cutoff",required=True);cp.add_argument("--out",default="")
 mm=sub.add_parser("evaluate-macro");mm.add_argument("csv");mm.add_argument("--method",choices=["last_value","recent_mean","seasonal_naive","drift"],default="recent_mean");mm.add_argument("--min-train",type=int,default=12);mm.add_argument("--window",type=int,default=6);mm.add_argument("--allow-final",action="store_true");mm.add_argument("--evidence-root",default=".",help="root directory for re-hashing strict PIT endpoint evidence");mm.add_argument("--interval-levels",default="0.8,0.95");mm.add_argument("--min-calibration",type=int,default=8);mm.add_argument("--out",default="")
 ms=sub.add_parser("compare-macro");ms.add_argument("csv");ms.add_argument("--min-train",type=int,default=12);ms.add_argument("--window",type=int,default=6);ms.add_argument("--allow-final",action="store_true");ms.add_argument("--evidence-root",default=".",help="root directory for re-hashing strict PIT endpoint evidence");ms.add_argument("--interval-levels",default="0.8,0.95");ms.add_argument("--min-calibration",type=int,default=8);ms.add_argument("--out",default="")
 mn=sub.add_parser("evaluate-macro-nested");mn.add_argument("csv");mn.add_argument("--min-train",type=int,default=12);mn.add_argument("--window",type=int,default=6);mn.add_argument("--min-selection",type=int,default=6);mn.add_argument("--selection-window",type=int,default=24);mn.add_argument("--default-method",choices=["last_value","recent_mean","seasonal_naive","drift"],default="recent_mean");mn.add_argument("--allow-final",action="store_true");mn.add_argument("--evidence-root",default=".",help="root directory for re-hashing strict PIT endpoint evidence");mn.add_argument("--out",default="")
 e=sub.add_parser("issue-event");e.add_argument("--ledger",required=True);e.add_argument("--forecast-id",required=True);e.add_argument("--geography",required=True);e.add_argument("--definition",required=True);e.add_argument("--resolution-source",required=True);e.add_argument("--cutoff",required=True);e.add_argument("--target-month",required=True);e.add_argument("--probability",type=float,required=True);e.add_argument("--model-id",required=True);e.add_argument("--model-version",required=True);e.add_argument("--manifest",default="");e.add_argument("--notes",default="")
 s=sub.add_parser("score-event");s.add_argument("--ledger",required=True);s.add_argument("--forecast-id",required=True);s.add_argument("--outcome",type=int,choices=[0,1],required=True);s.add_argument("--scored-at",required=True)
 ve=sub.add_parser("issue-value");ve.add_argument("--ledger",required=True);ve.add_argument("--forecast-id",required=True);ve.add_argument("--geography",required=True);ve.add_argument("--series-id",required=True);ve.add_argument("--unit",required=True);ve.add_argument("--cutoff",required=True);ve.add_argument("--target-month",required=True);ve.add_argument("--prediction",type=float,required=True);ve.add_argument("--lower",type=float,required=True);ve.add_argument("--upper",type=float,required=True);ve.add_argument("--interval-level",type=float,default=.8);ve.add_argument("--model-id",required=True);ve.add_argument("--model-version",required=True);ve.add_argument("--manifest",default="");ve.add_argument("--notes",default="")
 vs=sub.add_parser("score-value");vs.add_argument("--ledger",required=True);vs.add_argument("--forecast-id",required=True);vs.add_argument("--actual",type=float,required=True);vs.add_argument("--scored-at",required=True)
 r=sub.add_parser("score-report");r.add_argument("--ledger",required=True)
 br=sub.add_parser("benchmark-report");br.add_argument("jsonl");br.add_argument("--compare",nargs=2,metavar=("MODEL_A","MODEL_B"));br.add_argument("--bootstrap-samples",type=int,default=2000)
 cf=sub.add_parser("forecast-conflict");cf.add_argument("csv");cf.add_argument("--cutoff",required=True);cf.add_argument("--target-month",required=True);cf.add_argument("--method",choices=["recent_mean","last_value","seasonal_naive","pooled_trend"],default="recent_mean");cf.add_argument("--window",type=int,default=6);cf.add_argument("--min-history",type=int,default=6);cf.add_argument("--out",default="")
 ce=sub.add_parser("evaluate-conflict");ce.add_argument("csv");ce.add_argument("--method",choices=["recent_mean","last_value","seasonal_naive","pooled_trend"],default="recent_mean");ce.add_argument("--window",type=int,default=6);ce.add_argument("--min-train",type=int,default=12);ce.add_argument("--distribution",choices=["poisson","negative_binomial"],default="negative_binomial");ce.add_argument("--out",default="")
 uc=sub.add_parser("fetch-ucdp-csv");uc.add_argument("--url",required=True);uc.add_argument("--version",required=True);uc.add_argument("--raw-out",required=True);uc.add_argument("--manifest-out",required=True);uc.add_argument("--monthly-csv",default="");uc.add_argument("--published-at",default="")
 ua=sub.add_parser("fetch-ucdp");ua.add_argument("--resource",default="gedevents");ua.add_argument("--version",required=True);ua.add_argument("--page-size",type=int,default=1000);ua.add_argument("--max-pages",type=int,default=10000);ua.add_argument("--snapshot-out",required=True);ua.add_argument("--monthly-csv",default="");ua.add_argument("--published-at",default="")
 em=sub.add_parser("create-evidence-manifest");em.add_argument("--root",required=True);em.add_argument("--files",nargs="+",required=True);em.add_argument("--cutoff",required=True);em.add_argument("--sources-json",default="[]");em.add_argument("--description",default="");em.add_argument("--out",required=True)
 vm=sub.add_parser("verify-evidence-manifest");vm.add_argument("--root",required=True);vm.add_argument("--manifest",required=True)
 vl=sub.add_parser("verify-ledger");vl.add_argument("--ledger",required=True)
 a=p.parse_args()
 if a.cmd=="create-evidence-manifest":
  manifest=build_manifest(root=a.root,files=a.files,cutoff_at=a.cutoff,sources=json.loads(a.sources_json),description=a.description)
  print(json.dumps({**write_manifest(manifest,a.out),"files":len(manifest["files"]),"sources":len(manifest["sources"])},indent=2));return
 if a.cmd=="verify-evidence-manifest":print(json.dumps(verify_manifest(root=a.root,manifest_path=a.manifest),indent=2));return
 if a.cmd=="verify-ledger":
  rows=load_ledger(a.ledger);print(json.dumps({"valid":True,"records":len(rows),"last_record_hash":rows[-1]["record_hash"] if rows else None},indent=2));return
 if a.cmd=="fetch-ucdp-csv":
  snap=fetch_public_csv(a.url,a.version);write_public_snapshot(snap,a.raw_out,a.manifest_out)
  result={"raw_csv":a.raw_out,"manifest":a.manifest_out,"records":snap["record_count"],"raw_sha256":snap["raw_sha256"],"version":a.version}
  if a.monthly_csv:
   if not a.published_at:raise ValueError("--published-at is required; do not substitute retrieval time")
   panel=monthly_counts(snap,published_at=a.published_at);write_monthly_csv(panel,a.monthly_csv);result.update(monthly_csv=a.monthly_csv,monthly_rows=len(panel))
  print(json.dumps(result,indent=2));return
 if a.cmd=="fetch-ucdp":
  snap=fetch_snapshot(a.resource,a.version,page_size=a.page_size,max_pages=a.max_pages);digest=write_snapshot(snap,a.snapshot_out)
  result={"snapshot":a.snapshot_out,"records":len(snap["records"]),"records_sha256":snap["records_sha256"],"file_sha256":digest,"resource":a.resource,"version":a.version}
  if a.monthly_csv:
   if not a.published_at:raise ValueError("--published-at is required to build monthly panel; use the official release timestamp, not retrieval time")
   panel=monthly_counts(snap,published_at=a.published_at);write_monthly_csv(panel,a.monthly_csv);result.update(monthly_csv=a.monthly_csv,monthly_rows=len(panel))
  print(json.dumps(result,indent=2));return
 if a.cmd=="evaluate-conflict":
  rows=load_conflict_csv(a.csv);grouped={}
  for row in rows:grouped.setdefault(row["geography_id"],[]).append(row)
  reports=[]
  for geo,series in sorted(grouped.items()):
   try:reports.append({"geography_id":geo,**evaluate_rolling_origin(series,a.method,a.min_train,a.window,a.distribution)})
   except ValueError as exc:reports.append({"geography_id":geo,"skipped_reason":str(exc)})
  payload=json.dumps({"engine_version":"1.3.0","data_file_sha256":fingerprint(a.csv),"geographies":reports},indent=2,ensure_ascii=False)
  if a.out:
   from pathlib import Path
   q=Path(a.out);q.parent.mkdir(parents=True,exist_ok=True)
   with q.open("x",encoding="utf-8") as f:f.write(payload+"\n")
  print(payload);return
 if a.cmd=="forecast-conflict":
  rows=load_conflict_csv(a.csv);forecasts=build_forecast(rows,a.cutoff,a.target_month,a.method,a.window,a.min_history)
  payload=json.dumps({"engine_version":"1.3.0","forecast_type":"event_count","n_geographies":len(forecasts),"data_file_sha256":fingerprint(a.csv),"forecasts":forecasts},indent=2,ensure_ascii=False)
  if a.out:
   from pathlib import Path
   q=Path(a.out);q.parent.mkdir(parents=True,exist_ok=True)
   with q.open("x",encoding="utf-8") as f:f.write(payload+"\n")
  print(payload);return
 if a.cmd=="benchmark-report":
  rows=load_benchmark_jsonl(a.jsonl);out={"report":benchmark_model_report(rows)}
  if a.compare:out["paired_comparison"]=paired_brier_comparison(rows,a.compare[0],a.compare[1],a.bootstrap_samples)
  print(json.dumps(out,indent=2));return
 if a.cmd=="validate-monthly":
  rows=load_monthly_csv(a.csv);visible=visible_monthly(rows,a.cutoff,not a.allow_final,evidence_root=a.evidence_root if not a.allow_final else None)
  print(json.dumps({"valid":True,"rows":len(rows),"visible_rows":len(visible),"mode":"final_data_pseudo" if a.allow_final else "strict_realtime"},indent=2));return
 if a.cmd=="calendar-pit-audit":
  events=[]
  with open(a.jsonl,encoding="utf-8") as f:
   for line_no,line in enumerate(f,1):
    if line.strip():
     try: events.append(json.loads(line))
     except json.JSONDecodeError as exc: raise ValueError(f"invalid calendar JSONL at line {line_no}: {exc}") from exc
  visible,report=visible_calendar_events(events,a.cutoff)
  payload={"report_version":"1.0","input_file":a.jsonl,"input_sha256":fingerprint(a.jsonl),"visible_events":visible,"audit":report,"warning":"This command audits historical calendar knowledge only. It does not imply that calendar events are currently consumed as predictive model features."}
  rendered=json.dumps(payload,indent=2,ensure_ascii=False)
  if a.out:
   from pathlib import Path
   q=Path(a.out);q.parent.mkdir(parents=True,exist_ok=True)
   with q.open("x",encoding="utf-8") as f:f.write(rendered+"\n")
  print(rendered);return
 if a.cmd=="evaluate-macro-nested":
  rows=load_monthly_csv(a.csv);out=evaluate_macro_nested(rows,min_train=a.min_train,window=a.window,min_selection=a.min_selection,selection_window=a.selection_window,default_method=a.default_method,strict=not a.allow_final,evidence_root=a.evidence_root if not a.allow_final else None)
  out.update(engine_version="1.3.0",input_rows=len(rows));payload=json.dumps(out,indent=2,ensure_ascii=False)
  if a.out:
   from pathlib import Path
   q=Path(a.out);q.parent.mkdir(parents=True,exist_ok=True)
   with q.open("x",encoding="utf-8") as f:f.write(payload+"\n")
  print(payload);return
 if a.cmd=="compare-macro":
  rows=load_monthly_csv(a.csv);levels=tuple(float(x) for x in a.interval_levels.split(","))
  out=evaluate_macro_suite(rows,min_train=a.min_train,window=a.window,strict=not a.allow_final,interval_levels=levels,min_calibration=a.min_calibration,evidence_root=a.evidence_root if not a.allow_final else None)
  out.update(engine_version="1.3.0",input_rows=len(rows));payload=json.dumps(out,indent=2,ensure_ascii=False)
  if a.out:
   from pathlib import Path
   q=Path(a.out);q.parent.mkdir(parents=True,exist_ok=True)
   with q.open("x",encoding="utf-8") as f:f.write(payload+"\n")
  print(payload);return
 if a.cmd=="evaluate-macro":
  rows=load_monthly_csv(a.csv);levels=tuple(float(x) for x in a.interval_levels.split(","))
  out=evaluate_macro(rows,method=a.method,min_train=a.min_train,window=a.window,strict=not a.allow_final,interval_levels=levels,min_calibration=a.min_calibration,evidence_root=a.evidence_root if not a.allow_final else None)
  out.update(engine_version="1.3.0",input_rows=len(rows));payload=json.dumps(out,indent=2,ensure_ascii=False)
  if a.out:
   from pathlib import Path
   q=Path(a.out);q.parent.mkdir(parents=True,exist_ok=True)
   with q.open("x",encoding="utf-8") as f:f.write(payload+"\n")
  print(payload);return
 if a.cmd=="issue-event":
  print(json.dumps(issue_event_forecast(ledger=a.ledger,forecast_id=a.forecast_id,geography=a.geography,event_definition=a.definition,resolution_source=a.resolution_source,cutoff=a.cutoff,target_month=a.target_month,probability=a.probability,model_id=a.model_id,model_version=a.model_version,evidence_manifest=a.manifest,notes=a.notes),indent=2));return
 if a.cmd=="score-event":
  print(json.dumps(score_event_forecast(ledger=a.ledger,forecast_id=a.forecast_id,outcome=a.outcome,scored_at=a.scored_at),indent=2));return
 if a.cmd=="issue-value":
  print(json.dumps(issue_value_forecast(ledger=a.ledger,forecast_id=a.forecast_id,geography=a.geography,series_id=a.series_id,unit=a.unit,cutoff=a.cutoff,target_month=a.target_month,prediction=a.prediction,lower=a.lower,upper=a.upper,interval_level=a.interval_level,model_id=a.model_id,model_version=a.model_version,evidence_manifest=a.manifest,notes=a.notes),indent=2));return
 if a.cmd=="score-value":
  print(json.dumps(score_value_forecast(ledger=a.ledger,forecast_id=a.forecast_id,actual=a.actual,scored_at=a.scored_at),indent=2));return
 if a.cmd=="score-report":
  scores=load_ledger(a.ledger+".scores.jsonl")
  print(json.dumps({"event":event_metrics([x for x in scores if x.get("record_type")=="event_score"]),"value":value_metrics([x for x in scores if x.get("record_type")=="value_score"])},indent=2));return
 rows=load_csv(a.csv);errs=validate(rows)
 if errs:print(json.dumps({"valid":False,"errors":errs},indent=2));raise SystemExit(2)
 if a.cmd=="validate":print(json.dumps({"valid":True,"rows":len(rows)},indent=2));return
 forecasts,report=run_backtest(rows,a.start_year,a.end_year,a.data_mode)
 print(json.dumps(write_report(forecasts,report,a.out,fingerprint(a.csv),a.data_mode),indent=2))
if __name__=="__main__":main()
