import unittest
from whse.macro import predict,evaluate_macro,evaluate_macro_suite
def row(period,value,published=None,quality="real_time",series="CPI"):
 published=published or f"{period}-15T12:00:00+00:00"
 return {"series_id":series,"period":period,"value":float(value),"published_at":published,"published_at_source":"official_bls_release_embargo_notice","source_id":"test","vintage_quality":quality,"unit":"index","availability_date":published[:10],"availability_evidence_realtime_start":published[:10],"availability_evidence_type":"direct_fred_series_observation_endpoint_probe","availability_evidence_series_id":series,"availability_evidence_period":period,"availability_evidence_value":str(float(value)),"availability_evidence_response_sha256":"a"*64,"availability_evidence_body_path":"data/raw/test/response.json","availability_evidence_verified":True,"actual_available_interval_upper_bound_inclusive":published}
class MacroTests(unittest.TestCase):
 def test_last_value(self):self.assertEqual(predict([row("2020-01",2),row("2020-02",3)],"last_value"),3)
 def test_recent_mean(self):self.assertEqual(predict([row("2020-01",1),row("2020-02",3),row("2020-03",5)],"recent_mean",2),4)
 def test_drift(self):self.assertEqual(predict([row("2020-01",2),row("2020-02",4),row("2020-03",6)],"drift"),8)
 def test_seasonal_naive(self):
  rows=[row(f"2020-{m:02d}",m) for m in range(1,13)]+[row("2021-01",99)];self.assertEqual(predict(rows,"seasonal_naive"),2)
 def test_seasonal_naive_uses_explicit_target_after_missing_month(self):
  history=[row("2024-11",111),row("2025-09",109)]
  self.assertEqual(predict(history,"seasonal_naive",target_period="2025-11"),111)
 def test_seasonal_naive_evaluation_respects_target_month_after_gap(self):
  rows=[row(f"2024-{m:02d}",100+m) for m in range(1,13)]
  rows += [row(f"2025-{m:02d}",200+m) for m in range(1,10)]
  rows += [row("2025-11",311)]
  result=evaluate_macro(rows,method="seasonal_naive",min_train=12,strict=False)
  forecast=next(f for f in result["series"][0]["forecasts"] if f["target_month"]=="2025-11")
  self.assertEqual(forecast["prediction"],111)
 def test_pseudo_realtime_nested_fixed_baselines_respect_target_month_after_gap(self):
  rows=[row(f"2024-{m:02d}",100+m) for m in range(1,13)]
  rows += [row(f"2025-{m:02d}",200+m) for m in range(1,10)]
  rows += [row("2025-11",311)]
  from whse.macro import evaluate_macro_nested
  result=evaluate_macro_nested(rows,min_train=12,min_selection=1,strict=False)
  forecast=next(f for f in result["series"][0]["forecasts"] if f["target_month"]=="2025-11")
  self.assertEqual(forecast["fixed_baseline_predictions"]["seasonal_naive"],111)
 def test_strict_evaluation_excludes_unarchived_rows(self):
  import tempfile
  rows=[row(f"2020-{m:02d}",m,quality="final_only") for m in range(1,13)]+[row("2021-01",13)]
  with tempfile.TemporaryDirectory() as root:
   result=evaluate_macro(rows,min_train=6,strict=True,evidence_root=root)
  self.assertEqual(result["metrics"]["n"],0)
 def test_pseudo_realtime_origin_excludes_future_publication(self):
  rows=[row(f"2020-{m:02d}",m) for m in range(1,13)];rows += [row("2020-12",1200,published="2021-01-20T12:00:00+00:00"),row("2021-01",13,published="2021-02-15T12:00:00+00:00",quality="final_only")]
  result=evaluate_macro(rows,min_train=12,window=12,strict=False);jan=next(f for f in result["series"][0]["forecasts"] if f["target_month"]=="2021-01")
  self.assertEqual(jan["prediction"],6.5);self.assertEqual(jan["training_n"],12)
 def test_evaluation_and_outcome_labels(self):
  rows=[row(f"2020-{m:02d}",m) for m in range(1,13)]+[row("2021-01",13,published="2021-02-15T12:00:00+00:00",quality="final_only")]
  result=evaluate_macro(rows,min_train=6,strict=False);last=result["series"][0]["forecasts"][-1]
  self.assertEqual(last["target_month"],"2021-01");self.assertEqual(last["outcome_vintage_quality"],"final_only")
  self.assertEqual(result["outcome_policy"],"latest_supplied_vintage; not a real-time outcome snapshot")
 def test_missing_months_not_filled(self):
  rows=[row(f"2020-{m:02d}",m) for m in [1,2,4,5,7,8]]+[row("2020-09",9)]
  self.assertEqual(evaluate_macro(rows,min_train=6,strict=False)["metrics"]["n"],1)
 def test_prequential_conformal_intervals_appear_after_calibration(self):
  rows=[row(f"{2020+(i-1)//12}-{(i-1)%12+1:02d}",100+i+(i%4)) for i in range(1,37)]
  result=evaluate_macro(rows,min_train=6,min_calibration=3,interval_levels=(.8,),strict=False);fs=result["series"][0]["forecasts"]
  self.assertIsNone(fs[0]["intervals"]["0.8"]);cal=[f for f in fs if f["intervals"]["0.8"] is not None]
  self.assertTrue(cal);self.assertGreaterEqual(cal[0]["calibration_n"],3)
  self.assertEqual(cal[0]["intervals"]["0.8"]["method"],"prequential_absolute_error_conformal")
  self.assertIn("0.8",result["interval_metrics"]);self.assertIsNotNone(result["interval_metrics"]["0.8"]["coverage"])
 def test_late_revision_is_not_used_for_interval_calibration(self):
  rows=[row(f"{2020+(i-1)//12}-{(i-1)%12+1:02d}",100+i) for i in range(1,25)]+[row("2021-06",9999,published="2021-08-20T00:00:00+00:00")]
  a=evaluate_macro(rows,min_train=6,min_calibration=1,interval_levels=(.8,),strict=False);b=evaluate_macro(rows[:-1],min_train=6,min_calibration=1,interval_levels=(.8,),strict=False)
  july=next(f for f in a["series"][0]["forecasts"] if f["target_month"]=="2021-07");clean=next(f for f in b["series"][0]["forecasts"] if f["target_month"]=="2021-07")
  self.assertEqual(july["calibration_n"],12);self.assertEqual(july["intervals"],clean["intervals"])
 def test_strict_macro_evaluation_requires_archived_evidence_root(self):
  rows=[row(f"{2020+(i-1)//12}-{(i-1)%12+1:02d}",100+i) for i in range(1,25)]
  with self.assertRaisesRegex(ValueError,"requires evidence_root"):
   evaluate_macro(rows,min_train=6,strict=True)

 def test_strict_macro_evaluation_excludes_legacy_rows_without_bundle_identity(self):
  import tempfile
  rows=[row(f"{2020+(i-1)//12}-{(i-1)%12+1:02d}",100+i) for i in range(1,25)]
  with tempfile.TemporaryDirectory() as root:
   result=evaluate_macro(rows,min_train=6,strict=True,evidence_root=root)
  self.assertEqual(result["metrics"]["n"],0)
  self.assertEqual(result["series"][0]["forecasts"],[])
 def test_pseudo_realtime_calibration_retains_publication_only_outcomes(self):
  rows=[row(f"{2020+(i-1)//12}-{(i-1)%12+1:02d}",100+i) for i in range(1,25)]
  rows[17].pop("availability_evidence_verified")
  result=evaluate_macro(rows,min_train=6,min_calibration=1,interval_levels=(.8,),strict=False)
  july=next(f for f in result["series"][0]["forecasts"] if f["target_month"]=="2021-07")
  self.assertEqual(july["calibration_n"],12)
 def test_strict_nested_evaluation_requires_archived_evidence_root(self):
  rows=[row(f"{2020+(i-1)//12}-{(i-1)%12+1:02d}",100+i) for i in range(1,25)]
  from whse.macro import evaluate_macro_nested
  with self.assertRaisesRegex(ValueError,"requires evidence_root"):
   evaluate_macro_nested(rows,min_train=6,min_selection=1,strict=True)

 def test_strict_nested_evaluation_excludes_legacy_rows_without_bundle_identity(self):
  import tempfile
  rows=[row(f"{2020+(i-1)//12}-{(i-1)%12+1:02d}",100+i) for i in range(1,25)]
  from whse.macro import evaluate_macro_nested
  with tempfile.TemporaryDirectory() as root:
   result=evaluate_macro_nested(rows,min_train=6,min_selection=1,strict=True,evidence_root=root)
  self.assertTrue(all(not series["forecasts"] for series in result["series"]))
 def test_single_method_evaluation_suppresses_cross_series_metrics(self):
  rows=[]
  for i in range(1,25):
   year=2020+(i-1)//12;month=(i-1)%12+1;period=f"{year}-{month:02d}"
   rows.append(row(period,100+i,series="CPI"))
   item=row(period,1000+10*i,series="PAYEMS");item["unit"]="thousands_of_persons";rows.append(item)
  result=evaluate_macro(rows,min_train=6,strict=False)
  self.assertIsNone(result["metrics"])
  self.assertIsNone(result["interval_metrics"])
  self.assertEqual(result["metrics_status"],"suppressed_multiple_series")
  self.assertEqual({s["series_id"]:s["metrics"]["n"] for s in result["series"]},{"CPI":18,"PAYEMS":18})
 def test_single_series_evaluation_suppresses_metrics_when_unit_labels_change(self):
  rows=[]
  for i in range(1,25):
   year=2020+(i-1)//12;month=(i-1)%12+1;period=f"{year}-{month:02d}"
   item=row(period,100+i,series="MIXED")
   if i>12:item["unit"]="thousands_of_persons"
   rows.append(item)
  result=evaluate_macro(rows,min_train=6,strict=False)
  self.assertIsNone(result["metrics"])
  self.assertEqual(result["metrics_status"],"suppressed_inconsistent_series_units")
  self.assertEqual(result["series"][0]["metrics"]["n"],18)
 def test_suite_does_not_rank_methods_by_pooled_mae_across_unlike_units(self):
  rows=[]
  for i in range(1,25):
   year=2020+(i-1)//12;month=(i-1)%12+1;period=f"{year}-{month:02d}"
   rows.append(row(period,100+i,series="CPI"))
   rows.append(row(period,1000+10*i,series="PAYEMS"))
  for item in rows:
   if item["series_id"]=="PAYEMS":item["unit"]="thousands_of_persons"
  result=evaluate_macro_suite(rows,min_train=6,strict=False)
  self.assertIsNone(result["aggregate_mae"])
  self.assertIsNone(result["descriptive_lowest_mae_method"])
  self.assertEqual(set(result["descriptive_lowest_mae_method_by_series"]),{"CPI","PAYEMS"})
  self.assertTrue(all(result["descriptive_lowest_mae_method_by_series"].values()))
  self.assertFalse(result["methods"]["last_value"]["cross_series_metrics_comparable"])
  self.assertIn("does not produce cross-series pooled metrics",result["methods"]["last_value"]["metrics_interpretation"])
  self.assertEqual(result["paired_series_comparisons"]["CPI"]["paired_n"],18)
 def test_suite_blocks_within_series_comparison_when_units_are_inconsistent(self):
  rows=[]
  for i in range(1,25):
   year=2020+(i-1)//12;month=(i-1)%12+1;period=f"{year}-{month:02d}"
   item=row(period,100+i,series="MIXED")
   if i>12:item["unit"]="thousands_of_persons"
   rows.append(item)
  result=evaluate_macro_suite(rows,min_train=6,strict=False)
  comparison=result["paired_series_comparisons"]["MIXED"]
  self.assertFalse(comparison["unit_consistent"])
  self.assertIsNone(comparison["unit"])
  self.assertTrue(all(value is None for value in comparison["mean_absolute_error_by_method"].values()))
  self.assertIsNone(result["descriptive_lowest_mae_method_by_series"]["MIXED"])
 def test_strict_macro_suite_requires_archived_evidence_root(self):
  rows=[row(f"{2020+(i-1)//12}-{(i-1)%12+1:02d}",100+i) for i in range(1,25)]
  with self.assertRaisesRegex(ValueError,"requires evidence_root"):
   evaluate_macro_suite(rows,min_train=6,strict=True)

 def test_invalid_interval_configuration(self):
  with self.assertRaises(ValueError):evaluate_macro([row("2020-01",1)],interval_levels=(1.0,),strict=False)
  with self.assertRaises(ValueError):evaluate_macro([row("2020-01",1)],min_calibration=0,strict=False)
 def test_invalid_method(self):
  with self.assertRaises(ValueError):predict([row("2020-01",1)],"magic")
if __name__=="__main__":unittest.main()
