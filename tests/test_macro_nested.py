import unittest
from whse.macro import evaluate_macro_nested
def panel(n=36):
 rows=[]
 for i in range(1,n+1):
  y=2020+(i-1)//12;m=(i-1)%12+1;period=f"{y}-{m:02d}";value=100.0+.8*i+(8.0 if m in (1,2,3) else -2.0)
  rows.append({"series_id":"X","period":period,"value":value,"published_at":f"{period}-15T12:00:00+00:00","published_at_source":"official_bls_release_embargo_notice","vintage_quality":"real_time","unit":"index","availability_date":f"{period}-15","availability_evidence_realtime_start":f"{period}-15","availability_evidence_type":"direct_fred_series_observation_endpoint_probe","availability_evidence_series_id":"X","availability_evidence_period":period,"availability_evidence_value":str(value),"availability_evidence_response_sha256":"a"*64,"availability_evidence_body_path":"data/raw/test/response.json","availability_evidence_verified":True,"actual_available_interval_upper_bound_inclusive":f"{period}-15T12:00:00+00:00"})
 return rows
class NestedMacroTests(unittest.TestCase):
 def test_uses_fallback_until_minimum_selection_history(self):
  out=evaluate_macro_nested(panel(),min_train=6,min_selection=4,strict=False);fs=out["series"][0]["forecasts"]
  self.assertEqual(fs[0]["selection_status"],"fallback_insufficient_validation_history");self.assertEqual(fs[0]["selected_method"],"recent_mean")
  selected=[f for f in fs if f["selection_status"]=="selected_from_prior_origins"];self.assertTrue(selected);self.assertGreaterEqual(selected[0]["selection_n"],4)
  self.assertEqual(out["metrics"]["n"],out["fixed_baseline_metrics"]["recent_mean"]["n"])
  self.assertEqual(set(out["fixed_baseline_metrics"]),{"last_value","recent_mean","seasonal_naive","drift"})
 def test_nested_evaluation_suppresses_cross_series_metrics(self):
  rows=panel()
  other=[dict(r,series_id="PAYEMS",unit="thousands_of_persons",availability_evidence_series_id="PAYEMS") for r in panel()]
  out=evaluate_macro_nested(rows+other,min_train=6,min_selection=3,strict=False)
  self.assertIsNone(out["metrics"])
  self.assertIsNone(out["fixed_baseline_metrics"])
  self.assertEqual(out["metrics_status"],"suppressed_multiple_series")
  self.assertEqual({s["series_id"]:s["metrics"]["n"] for s in out["series"]},{"PAYEMS":30,"X":30})
 def test_current_target_outcome_does_not_change_its_model_selection(self):
  rows=panel();base=evaluate_macro_nested(rows,min_train=6,min_selection=3,strict=False);changed=[dict(r) for r in rows]
  next(r for r in changed if r["period"]=="2021-01")["value"]=1_000_000.0
  altered=evaluate_macro_nested(changed,min_train=6,min_selection=3,strict=False)
  def jan(x):return next(f for f in x["series"][0]["forecasts"] if f["target_month"]=="2021-01")
  self.assertEqual(jan(base)["selected_method"],jan(altered)["selected_method"]);self.assertEqual(jan(base)["selection_mae_by_method"],jan(altered)["selection_mae_by_method"])
 def test_late_revision_after_outer_origin_does_not_change_selection(self):
  rows=panel();base=evaluate_macro_nested(rows,min_train=6,min_selection=3,strict=False)
  revised=rows+[{"series_id":"X","period":"2020-12","value":999999.0,"published_at":"2021-01-20T12:00:00+00:00","vintage_quality":"final_only","unit":"index"}]
  altered=evaluate_macro_nested(revised,min_train=6,min_selection=3,strict=False)
  def jan(x):return next(f for f in x["series"][0]["forecasts"] if f["target_month"]=="2021-01")
  self.assertEqual(jan(base)["selection_mae_by_method"],jan(altered)["selection_mae_by_method"])
 def test_selection_uses_final_only_outcome_once_it_is_visible_but_not_as_training(self):
  rows=panel();rows.append({"series_id":"X","period":"2020-12","value":777.0,"published_at":"2021-01-01T00:00:00+00:00","vintage_quality":"final_only","unit":"index"})
  out=evaluate_macro_nested(rows,min_train=6,min_selection=3,strict=False);jan=next(f for f in out["series"][0]["forecasts"] if f["target_month"]=="2021-01")
  self.assertEqual(jan["selection_n"],6);self.assertEqual(jan["training_n"],12)
 def test_rejects_invalid_selection_configuration(self):
  with self.assertRaises(ValueError):evaluate_macro_nested(panel(),min_selection=0,strict=False)
  with self.assertRaises(ValueError):evaluate_macro_nested(panel(),default_method="not-a-method",strict=False)
if __name__=="__main__":unittest.main()
