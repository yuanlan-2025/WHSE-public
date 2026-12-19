import unittest
from whse.macro import evaluate_macro_suite
class MacroSuiteTests(unittest.TestCase):
 def rows(self):
  rows=[]
  for i in range(1,25):
   y=2020+(i-1)//12;m=(i-1)%12+1;period=f"{y}-{m:02d}"
   rows.append({"series_id":"X","period":period,"value":100+i,"published_at":f"{y}-{m:02d}-15T12:00:00+00:00","published_at_source":"official_bls_release_embargo_notice","vintage_quality":"real_time","unit":"index","availability_date":f"{y}-{m:02d}-15","availability_evidence_realtime_start":f"{y}-{m:02d}-15","availability_evidence_type":"direct_fred_series_observation_endpoint_probe","availability_evidence_series_id":"X","availability_evidence_period":period,"availability_evidence_value":str(100+i),"availability_evidence_response_sha256":"a"*64,"availability_evidence_body_path":"data/raw/test/response.json","availability_evidence_verified":True,"actual_available_interval_upper_bound_inclusive":f"{y}-{m:02d}-15T12:00:00+00:00"})
  return rows
 def test_all_methods_share_paired_targets(self):
  out=evaluate_macro_suite(self.rows(),min_train=6,strict=False)
  self.assertEqual(set(out["methods"]),{"last_value","recent_mean","seasonal_naive","drift"});self.assertIn("0.8",out["methods"]["recent_mean"]["interval_metrics"])
  self.assertGreater(out["paired_series_comparisons"]["X"]["paired_n"],0)
  self.assertEqual(len(set(out["paired_series_comparisons"]["X"]["paired_months"])),out["paired_series_comparisons"]["X"]["paired_n"])
 def test_selection_bias_warning_present(self):self.assertIn("not an unbiased estimate",evaluate_macro_suite(self.rows(),min_train=6,strict=False)["selection_warning"])
 def test_empty_series_does_not_invent_winner(self):self.assertIsNone(evaluate_macro_suite([],min_train=6,strict=False)["descriptive_lowest_mae_method"])
if __name__=="__main__":unittest.main()
