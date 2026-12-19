import sys,unittest,tempfile,csv,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from whse.engine import *
class EngineV02Tests(unittest.TestCase):
 def setUp(self):
  self.rows=[]
  for ent,m in [('AAA',1),('BBB',2),('CCC',3),('DDD',4)]:
   for y in range(2000,2015):self.rows.append(Row(ent,'GDP',y,m*(2+y-2000),f'{y+1}-06-01','test','real_time'))
 def test_strict_publication_cutoff(self):
  r=Row('A','X',2004,3,'2006-01-01','s','real_time');self.assertEqual(resolve_rows([r],2005,'strict_realtime'),[])
 def test_final_only_excluded_from_strict_and_included_in_pseudo(self):
  r=Row('A','X',2004,3,None,'s','final_only');self.assertEqual(resolve_rows([r],2005,'strict_realtime'),[]);self.assertEqual(resolve_rows([r],2005,'final_data_pseudo'),[r])
 def test_vintage_resolution_latest_publication_not_file_order(self):
  a=Row('A','X',2004,1,'2005-01-01','s','real_time');b=Row('A','X',2004,2,'2005-06-01','s','real_time');self.assertEqual(resolve_rows([b,a],2005)[0].value,2)
 def test_vintage_point_in_time_chooses_known_revision(self):
  a=Row('A','X',2004,1,'2005-01-01','s','real_time');b=Row('A','X',2004,2,'2006-06-01','s','real_time');self.assertEqual(resolve_rows([b,a],2005)[0].value,1)
 def test_conflicting_undated_actuals_are_rejected(self):
  rows=[Row('A','X',2005,2,None,'s1','final_only'),Row('A','X',2005,3,None,'s2','final_only')]
  with self.assertRaises(ValueError):resolve_rows(rows,None,'latest_actual')
 def test_actuals_latest_revision_deterministic(self):
  p=Forecast(2004,2005,'A','X','persistence',0,0,2004,0);rows=[Row('A','X',2005,2,'2006-01-01','s','final_only'),Row('A','X',2005,3,'2007-01-01','s','final_only')]
  attach_actuals([p],rows,2005);self.assertEqual(p.actual,3)
 def test_gap_not_treated_as_adjacent_lag(self):
  s={('A','X'):{2000:1.,2001:2.,2003:100.,2004:101.,2005:102.}}
  self.assertIsNone(pooled_ridge_predict(s,('A','X'),lags=2));self.assertIsNone(consecutive_tail({2000:1.,2002:2.,2003:3.},3))
 def test_forecast_carries_observation_lag(self):
  rows=[Row('A','X',y,float(y),f'{y+1}-01-01','s','real_time') for y in range(2000,2006)];ps=make_predictions(rows,2006)
  self.assertTrue(all(p.latest_observation_year==2005 and p.observation_lag==1 for p in ps))
 def test_multi_year_horizon_contract_is_one_step_only(self):
  rows=[Row('A','X',y,float(y),f'{y+1}-01-01','s','real_time') for y in range(2000,2006)];ps=make_predictions(rows,2005)
  self.assertTrue(all(x.target_year==x.cutoff_year+1 for x in ps))
 def test_validation(self):self.assertEqual(validate(self.rows),[])
 def test_cli_report_marks_pseudo_backtest(self):
  with tempfile.TemporaryDirectory() as d:
   payload=write_report([],{},d,'abc','final_data_pseudo');self.assertIn('NOT_REALTIME',payload['interpretation'])
 def test_wdi_adapter_marks_current_values_final_only(self):
  from unittest.mock import patch
  from whse import wdi
  sample=[{'country':{'id':'USA','region':{'value':'North America'}},'date':'2020','value':2.5},{'country':{'id':'WLD','region':{'value':'Aggregates'}},'date':'2020','value':3.0}]
  with tempfile.TemporaryDirectory() as d:
   with patch.object(wdi,'fetch_indicator',return_value=(sample,{'pages':1})):m=wdi.download_wdi(d+'/wdi.csv',2020,2020,{'GDP_GROWTH':'NY.GDP.MKTP.KD.ZG'})
   got=load_csv(d+'/wdi.csv');self.assertEqual(len(got),1);self.assertEqual(got[0].vintage_quality,'final_only')
   self.assertIsNone(got[0].published_at);self.assertEqual(m['rows_written'],1)
 def test_trend_does_not_compress_year_gaps(self):
  rows=[Row('A','X',2000,1,'2001-01-01','s','real_time'),Row('A','X',2001,2,'2002-01-01','s','real_time'),Row('A','X',2004,100,'2005-01-01','s','real_time')]
  ps=make_predictions(rows,2005);self.assertTrue(all(x.prediction==100 for x in ps))
if __name__=='__main__':unittest.main()
