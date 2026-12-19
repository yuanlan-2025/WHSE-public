"""Monthly macroeconomic baselines, rolling-origin evaluation and nested selection."""
from __future__ import annotations
from collections import defaultdict
from datetime import date,datetime,timezone
import math
from .pit import visible_rows as pit_visible_rows, latest_outcome
METHODS={"last_value","recent_mean","seasonal_naive","drift"}
def _month(v): return date.fromisoformat(v+"-01")
def _add_month(d,n=1):
 k=d.year*12+d.month-1+n;return date(k//12,k%12+1,1)
def _cutoff_for_target(target):
 return datetime.combine(target,datetime.min.time(),tzinfo=timezone.utc).isoformat()
def _select_visible(rows,cutoff,strict=True,evidence_root=None):
 return pit_visible_rows(rows,cutoff,strict=strict,final_data_pseudo=False,evidence_root=evidence_root)

def predict(history,method="recent_mean",window=6,target_period=None):
 if method not in METHODS:raise ValueError(f"unknown method: {method}")
 if window<1 or not history:raise ValueError("window must be positive and history must not be empty")
 vals=[float(x["value"]) for x in history]
 if method=="last_value":return vals[-1]
 if method=="recent_mean":return sum(vals[-window:])/len(vals[-window:])
 if method=="seasonal_naive":
  target=_month(target_period) if target_period is not None else _add_month(_month(history[-1]["period"]))
  wanted=_add_month(target,-12).strftime("%Y-%m")
  match=next((x for x in history if x["period"]==wanted),None)
  return float(match["value"]) if match else vals[-1]
 return vals[-1]+(vals[-1]-vals[0])/max(1,len(vals)-1)
def _metrics(errors):
 if not errors:return {"n":0,"mae":None,"rmse":None,"mean_error":None}
 return {"n":len(errors),"mae":sum(abs(x) for x in errors)/len(errors),"rmse":math.sqrt(sum(x*x for x in errors)/len(errors)),"mean_error":sum(errors)/len(errors)}
def _metric_reporting_status(series_reports):
 active=[s for s in series_reports if s.get("forecasts")]
 if len(active)>1:
  return False,"suppressed_multiple_series","Cross-series pooled metrics are not computed; use the per-series results."
 for series in active:
  units={f.get("unit") for f in series["forecasts"]}
  if len(units)>1:
   return False,"suppressed_inconsistent_series_units","Metrics are suppressed because unit labels vary within the evaluated series."
 return True,"single_series_or_empty","Metrics describe the sole evaluated series or an empty evaluation."
def _conformal_radius(abs_errors,level):
 if not abs_errors:return None
 ordered=sorted(abs_errors);rank=min(len(ordered),math.ceil((len(ordered)+1)*level));return ordered[max(0,rank-1)]
def _interval_metrics(records,level):
 usable=[r for r in records if r.get("interval") is not None]
 if not usable:return {"n":0,"coverage":None,"mean_width":None,"mean_interval_score":None}
 alpha=1-level;covered=[];widths=[];scores=[]
 for row in usable:
  lo,hi,actual=row["interval"]["lower"],row["interval"]["upper"],row["actual"]
  covered.append(float(lo<=actual<=hi));widths.append(hi-lo)
  scores.append((hi-lo)+(2/alpha)*max(lo-actual,0)+(2/alpha)*max(actual-hi,0))
 return {"n":len(usable),"coverage":sum(covered)/len(usable),"mean_width":sum(widths)/len(widths),"mean_interval_score":sum(scores)/len(scores)}
def evaluate_macro(rows,method="recent_mean",min_train=12,window=6,strict=True,interval_levels=(.8,.95),min_calibration=8,evidence_root=None):
 if strict and evidence_root is None:raise ValueError("strict macro evaluation requires evidence_root for archived PIT evidence verification")
 if min_train<2:raise ValueError("min_train must be at least 2")
 if min_calibration<1:raise ValueError("min_calibration must be at least 1")
 if not interval_levels or any(not 0<x<1 for x in interval_levels):raise ValueError("interval_levels must contain values strictly between 0 and 1")
 if len(set(interval_levels))!=len(interval_levels):raise ValueError("interval_levels must be unique")
 grouped=defaultdict(list)
 for r in rows:grouped[r["series_id"]].append(r)
 all_errors=[];reports=[];overall={l:[] for l in interval_levels}
 for sid,series in sorted(grouped.items()):
  by_period=defaultdict(list)
  for r in series:by_period[r["period"]].append(r)
  point=[]
  for target_period in sorted(by_period):
   target=_month(target_period);cutoff=_cutoff_for_target(target)
   history=[r for r in _select_visible(series,cutoff,strict,evidence_root) if r["period"]<target_period]
   if len(history)<min_train:continue
   actual=latest_outcome(by_period[target_period])
   point.append({"series_id":sid,"target_month":target_period,"cutoff_at":cutoff,"prediction":predict(history,method,window,target_period=target_period),
    "actual":float(actual["value"]),"unit":actual.get("unit",""),"outcome_vintage_quality":actual["vintage_quality"],"training_n":len(history),"method":method})
  forecasts=[]
  for row in point:
   visible={x["period"]:x for x in _select_visible(series,row["cutoff_at"],strict=strict,evidence_root=evidence_root)};errors=[]
   for prior in point:
    if prior["target_month"]>=row["target_month"]:break
    actual=visible.get(prior["target_month"])
    if actual is not None:errors.append(abs(prior["prediction"]-float(actual["value"])))
   row["calibration_n"]=len(errors);row["intervals"]={}
   for level in interval_levels:
    radius=_conformal_radius(errors,level) if len(errors)>=min_calibration else None
    interval=None if radius is None else {"level":level,"lower":row["prediction"]-radius,"upper":row["prediction"]+radius,"calibration_n":len(errors),"method":"prequential_absolute_error_conformal"}
    row["intervals"][str(level)]=interval
    if interval is not None:overall[level].append({"interval":interval,"actual":row["actual"]})
   row["error"]=row["prediction"]-row["actual"];row["interval"]=row["intervals"].get(str(interval_levels[0]))
   forecasts.append(row);all_errors.append(row["error"])
  reports.append({"series_id":sid,"metrics":_metrics([x["error"] for x in forecasts]),
   "interval_metrics":{str(l):_interval_metrics([{"interval":f["intervals"].get(str(l)),"actual":f["actual"]} for f in forecasts],l) for l in interval_levels},
   "forecasts":forecasts})
 metrics_allowed,metrics_status,metrics_interpretation=_metric_reporting_status(reports)
 return {"evaluation":"rolling_origin_one_step","training_vintage_policy":"strict_pit_verified_publication_and_endpoint_observation" if strict else "publication_time_only_pseudo_realtime_no_endpoint_verification",
  "outcome_policy":"latest_supplied_vintage; not a real-time outcome snapshot",
  "interval_calibration_policy":"prequential_prior_forecast_errors; prior outcomes restricted to vintages visible at current origin",
  "interval_levels":list(interval_levels),"min_calibration":min_calibration,"method":method,"min_train":min_train,"window":window,
  "metrics":_metrics(all_errors) if metrics_allowed else None,
  "interval_metrics":{str(l):_interval_metrics(overall[l],l) for l in interval_levels} if metrics_allowed else None,
  "metrics_status":metrics_status,"metrics_interpretation":metrics_interpretation,
  "series":reports}
def evaluate_macro_nested(rows,min_train=12,window=6,strict=True,min_selection=6,selection_window=24,default_method="recent_mean",evidence_root=None):
 if strict and evidence_root is None:raise ValueError("strict macro evaluation requires evidence_root for archived PIT evidence verification")
 if min_train<2:raise ValueError("min_train must be at least 2")
 if min_selection<1 or selection_window<1:raise ValueError("min_selection and selection_window must be positive")
 if default_method not in METHODS:raise ValueError(f"unknown default_method: {default_method}")
 grouped=defaultdict(list)
 for row in rows:grouped[row["series_id"]].append(row)
 series_reports=[];all_errors=[];baseline_errors={m:[] for m in sorted(METHODS)}
 for sid,series in sorted(grouped.items()):
  by_period=defaultdict(list)
  for row in series:by_period[row["period"]].append(row)
  periods=sorted(by_period);forecasts=[];series_baseline={m:[] for m in sorted(METHODS)}
  for target_period in periods:
   target=_month(target_period);cutoff=_cutoff_for_target(target)
   visible=_select_visible(series,cutoff,strict,evidence_root);history=[r for r in visible if r["period"]<target_period]
   if len(history)<min_train:continue
   visible_outcomes={r["period"]:r for r in _select_visible(series,cutoff,strict=strict,evidence_root=evidence_root)};validation=[]
   for prior_period in periods:
    if prior_period>=target_period:break
    outcome=visible_outcomes.get(prior_period)
    if outcome is None:continue
    prior_cutoff=_cutoff_for_target(_month(prior_period))
    prior_visible=_select_visible(series,prior_cutoff,strict,evidence_root)
    prior_history=[r for r in prior_visible if r["period"]<prior_period]
    if len(prior_history)<min_train:continue
    predictions={m:predict(prior_history,m,window,target_period=prior_period) for m in sorted(METHODS)}
    validation.append({"target_month":prior_period,"actual_as_of_outer_origin":float(outcome["value"]),"predictions":predictions})
   validation=validation[-selection_window:];n=len(validation)
   if n>=min_selection:
    scores={m:sum(abs(v["predictions"][m]-v["actual_as_of_outer_origin"]) for v in validation)/n for m in sorted(METHODS)}
    selected=min(scores,key=lambda m:(scores[m],m));status="selected_from_prior_origins"
   else:scores={m:None for m in sorted(METHODS)};selected=default_method;status="fallback_insufficient_validation_history"
   baselines={m:predict(history,m,window,target_period=target_period) for m in sorted(METHODS)};prediction=baselines[selected]
   actual_row=latest_outcome(by_period[target_period]);actual=float(actual_row["value"]);error=prediction-actual
   for m,bp in baselines.items():
    e=bp-actual;series_baseline[m].append(e);baseline_errors[m].append(e)
   forecasts.append({"series_id":sid,"target_month":target_period,"cutoff_at":cutoff,"prediction":prediction,"actual":actual,"error":error,
    "selected_method":selected,"selection_status":status,"selection_n":n,"selection_window":selection_window,"selection_mae_by_method":scores,
    "fixed_baseline_predictions":baselines,"training_n":len(history),"unit":actual_row.get("unit",""),"outcome_vintage_quality":actual_row["vintage_quality"]})
   all_errors.append(error)
  series_reports.append({"series_id":sid,"metrics":_metrics([f["error"] for f in forecasts]),
   "fixed_baseline_metrics":{m:_metrics(e) for m,e in series_baseline.items()},"forecasts":forecasts})
 metrics_allowed,metrics_status,metrics_interpretation=_metric_reporting_status(series_reports)
 return {"evaluation":"nested_prequential_rolling_origin_one_step","selection_policy":"at_each_outer_origin_select_minimum_MAE_on_prior_forecasts_only",
  "selection_outcome_policy":"latest_vintage_visible_at_current_outer_origin","outer_scoring_outcome_policy":"latest_supplied_vintage; not a real-time outcome snapshot",
  "training_vintage_policy":"strict_realtime_estimated" if strict else "all_vintages_pseudo_realtime","methods_considered":sorted(METHODS),
  "default_method":default_method,"min_train":min_train,"window":window,"min_selection":min_selection,"selection_window":selection_window,
  "metrics":_metrics(all_errors) if metrics_allowed else None,
  "fixed_baseline_metrics":{m:_metrics(e) for m,e in baseline_errors.items()} if metrics_allowed else None,
  "metrics_status":metrics_status,"metrics_interpretation":metrics_interpretation,
  "aggregation_warning":"Cross-series pooled metrics are suppressed; use the per-series metrics and fixed-baseline metrics.",
  "series":series_reports,"limitations":["This is prequential nested selection, not a permanently untouched final holdout.",
  "Results remain conditional on supplied publication timestamps and vintage quality labels.","Outer scoring uses latest supplied target vintages, not historical as-of outcome snapshots."]}
def evaluate_macro_suite(rows,min_train=12,window=6,strict=True,interval_levels=(.8,.95),min_calibration=8,evidence_root=None):
 if strict and evidence_root is None:raise ValueError("strict macro evaluation requires evidence_root for archived PIT evidence verification")
 reports={m:evaluate_macro(rows,method=m,min_train=min_train,window=window,strict=strict,interval_levels=interval_levels,min_calibration=min_calibration,evidence_root=evidence_root) for m in sorted(METHODS)}
 comparisons={};series_ids=sorted({r["series_id"] for r in rows})
 for sid in series_ids:
  by_method={}
  for method,report in reports.items():
   fs=next((s["forecasts"] for s in report["series"] if s["series_id"]==sid),[])
   by_method[method]={f["target_month"]:abs(f["error"]) for f in fs}
  common=sorted(set.intersection(*(set(v) for v in by_method.values()))) if by_method else []
  series_forecasts=next((s["forecasts"] for s in reports["last_value"]["series"] if s["series_id"]==sid),[])
  units={f.get("unit") for f in series_forecasts}
  unit_consistent=len(units)==1 and bool(next(iter(units)))
  scores={m:(sum(by_method[m][x] for x in common)/len(common) if common and unit_consistent else None) for m in sorted(METHODS)}
  comparisons[sid]={"paired_n":len(common),"unit":next(iter(units)) if unit_consistent else None,
   "unit_consistent":unit_consistent,"comparison_status":"comparable_within_series" if unit_consistent else "blocked_missing_or_inconsistent_unit",
   "mean_absolute_error_by_method":scores,"paired_months":common}
 per_series_winners={}
 for sid,comparison in comparisons.items():
  valid=[(score,method) for method,score in comparison["mean_absolute_error_by_method"].items() if score is not None]
  per_series_winners[sid]=min(valid)[1] if valid else None
 for report in reports.values():
  report["cross_series_metrics_comparable"]=False
  report["metrics_interpretation"]="Per-series metrics are authoritative; this suite does not produce cross-series pooled metrics or rankings. A single-series convenience metric describes only that series."
 return {"evaluation":"same_sample_baseline_tournament","training_vintage_policy":"strict_realtime_estimated" if strict else "all_vintages_pseudo_realtime",
  "outcome_policy":"latest_supplied_vintage; not a real-time outcome snapshot","methods":reports,
  "aggregate_mae":None,"descriptive_lowest_mae_method":None,
  "aggregate_mae_status":"disabled_cross_series_aggregation_per_protocol",
  "descriptive_lowest_mae_method_by_series":per_series_winners,
  "selection_warning":"The same-sample tournament is descriptive, not an unbiased estimate of future skill. Cross-series MAE aggregation is disabled because native units may differ. Use per-series paired comparisons; use an untouched holdout or nested rolling selection for future-skill assessment.",
  "paired_series_comparisons":comparisons}
