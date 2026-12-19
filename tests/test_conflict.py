import os,tempfile,unittest,math
from datetime import datetime,timezone
from whse.conflict import asof_panel,forecast_count,empirical_interval,rolling_origin_residuals,bottom_up_reconcile,build_forecast,load_conflict_csv,count_to_occurrence_probability,evaluate_rolling_origin
def rows(n=15):
 out=[]
 for i in range(n):
  y=2024+i//12;m=i%12+1;period=f"{y:04d}-{m:02d}"
  out.append({"geography_id":"A","parent_id":"P","geography_level":"admin1","period":period,"period_date":datetime(y,m,1).date(),"event_count":i%4,"published_at":"2025-04-01T00:00:00+00:00","published_dt":datetime(2025,4,1,tzinfo=timezone.utc),"source_id":"synthetic-test"})
 return out
class ConflictTests(unittest.TestCase):
 def test_asof_excludes_late_and_uses_latest_revision(self):
  rs=rows(2);rs.append(dict(rs[0],event_count=99,published_at="2027-01-01T00:00:00+00:00",published_dt=datetime(2027,1,1,tzinfo=timezone.utc)))
  visible=asof_panel(rs,"2026-06-01T00:00:00+00:00");self.assertEqual(len(visible),2);self.assertEqual(visible[0]["event_count"],0)
 def test_methods(self):
  rs=rows(15);self.assertEqual(forecast_count(rs,"last_value"),2.0);self.assertEqual(forecast_count(rs,"seasonal_naive"),3.0);self.assertGreaterEqual(forecast_count(rs,"recent_mean"),0)
 def test_gap_rejected(self):
  rs=rows(3);rs.pop(1)
  with self.assertRaises(ValueError):forecast_count(rs)
 def test_interval_requires_oos_errors(self):
  self.assertEqual(empirical_interval(5,[1,2,3],.8),(2,8))
  with self.assertRaises(ValueError):empirical_interval(5,[])
 def test_rolling_residuals(self):self.assertTrue(rolling_origin_residuals(rows(15),min_train=6))
 def test_bottom_up(self):self.assertEqual(bottom_up_reconcile({"a":2,"b":3,"country":9},{"a":"country","b":"country","country":None})["country"],5)
 def test_cycle_rejected(self):
  with self.assertRaises(ValueError):bottom_up_reconcile({"a":1,"b":1},{"a":"b","b":"a"})
 def test_build_next_month(self):self.assertEqual(build_forecast(rows(15),"2025-04-30T23:59:00+00:00","2025-05")[0]["target_month"],"2025-05")
 def test_wrong_target_rejected(self):
  with self.assertRaises(ValueError):build_forecast(rows(15),"2025-04-30T23:59:00+00:00","2025-06")
 def test_occurrence_probability_bounds_and_poisson(self):
  hist=rows(15);p=count_to_occurrence_probability(hist,2.0,"negative_binomial")
  self.assertGreaterEqual(p,0);self.assertLessEqual(p,1);self.assertAlmostEqual(count_to_occurrence_probability(hist,2.0,"poisson"),1-math.exp(-2))
 def test_occurrence_rejects_unknown_distribution(self):
  with self.assertRaises(ValueError):count_to_occurrence_probability(rows(3),1.0,"magic")
 def test_walk_forward_metrics(self):
  result=evaluate_rolling_origin(rows(30),min_train=12);self.assertEqual(result["n_origins"],18);self.assertIn("brier",result["occurrence"]);self.assertIn("mae",result["count"])
 def test_walk_forward_requires_enough_history(self):
  with self.assertRaises(ValueError):evaluate_rolling_origin(rows(10),min_train=12)
 def test_csv_contract(self):
  with tempfile.TemporaryDirectory() as d:
   path=os.path.join(d,"conflict.csv")
   with open(path,"w",encoding="utf-8",newline="") as f:
    f.write("geography_id,parent_id,geography_level,period,event_count,published_at,source_id\nA,P,admin1,2025-01,3,2025-02-01T00:00:00+00:00,src\n")
    f.flush()
   self.assertEqual(load_conflict_csv(path)[0]["event_count"],3)
if __name__=="__main__":unittest.main()
