import tempfile,unittest
from pathlib import Path
from whse.monthly import (issue_event_forecast,score_event_forecast,load_ledger,event_metrics,beta_binomial_probability,load_monthly_csv,visible_monthly,issue_value_forecast,score_value_forecast,value_metrics)
class MonthlyTests(unittest.TestCase):
 def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.d=Path(self.tmp.name)
 def tearDown(self):self.tmp.cleanup()
 def issue(self,**kw):
  args=dict(ledger=str(self.d/'forecasts.jsonl'),forecast_id='f1',geography='Global',event_definition='At least one qualifying event X occurs in geography Y during target month',resolution_source='Pre-registered official event database',cutoff='2026-12-31T23:59:00+00:00',target_month='2027-01',probability=.25,model_id='baseline',model_version='1.0',evidence_manifest='')
  args.update(kw);return issue_event_forecast(**args)
 def test_issue_and_append_multiple(self):self.issue();self.issue(forecast_id='f2');self.assertEqual(len(load_ledger(self.d/'forecasts.jsonl')),2)
 def test_ledger_hash_chain_detects_tampering(self):
  p=self.d/'tamper.jsonl';self.issue(ledger=str(p));p.write_text(p.read_text().replace('"probability": 0.25','"probability": 0.75'))
  with self.assertRaises(ValueError):load_ledger(p)
 def test_missing_manifest_rejected(self):
  with self.assertRaises(ValueError):self.issue(evidence_manifest=str(self.d/'missing.json'))
 def test_reject_bad_probability(self):
  with self.assertRaises(ValueError):self.issue(probability=1.0)
 def test_reject_non_next_month(self):
  with self.assertRaises(ValueError):self.issue(target_month='2027-02')
 def test_timezone_required(self):
  with self.assertRaises(ValueError):self.issue(cutoff='2026-12-31T23:59:00')
 def test_duplicate_id_rejected(self):
  self.issue()
  with self.assertRaises(ValueError):self.issue()
 def test_cannot_score_before_close(self):
  self.issue()
  with self.assertRaises(ValueError):score_event_forecast(ledger=str(self.d/'forecasts.jsonl'),forecast_id='f1',outcome=0,scored_at='2027-01-31T23:59:00+00:00')
 def test_score_creates_sidecar_not_rewrite(self):
  self.issue();before=(self.d/'forecasts.jsonl').read_bytes();r=score_event_forecast(ledger=str(self.d/'forecasts.jsonl'),forecast_id='f1',outcome=1,scored_at='2027-02-01T00:00:00+00:00')
  self.assertAlmostEqual(r['brier_score'],.5625);self.assertEqual(before,(self.d/'forecasts.jsonl').read_bytes())
 def test_double_score_rejected(self):
  self.issue();args=dict(ledger=str(self.d/'forecasts.jsonl'),forecast_id='f1',outcome=0,scored_at='2027-02-01T00:00:00+00:00');score_event_forecast(**args)
  with self.assertRaises(ValueError):score_event_forecast(**args)
 def test_issue_value_and_score_interval(self):
  ledger=str(self.d/'values.jsonl');issue_value_forecast(ledger=ledger,forecast_id='v1',geography='US',series_id='CPI',unit='index',cutoff='2026-12-31T23:59:00+00:00',target_month='2027-01',prediction=3.0,lower=2.0,upper=4.0,interval_level=.8,model_id='baseline',model_version='1')
  r=score_value_forecast(ledger=ledger,forecast_id='v1',actual=4.5,scored_at='2027-02-01T00:00:00+00:00');self.assertFalse(r['interval_hit']);self.assertEqual(r['absolute_error'],1.5);self.assertEqual(value_metrics([r])['interval_coverage'],0.0)
 def test_value_requires_ordered_interval(self):
  with self.assertRaises(ValueError):issue_value_forecast(ledger=str(self.d/'v.jsonl'),forecast_id='v',geography='US',series_id='CPI',unit='index',cutoff='2026-12-31T23:59:00+00:00',target_month='2027-01',prediction=3,lower=4,upper=2,interval_level=.8,model_id='m',model_version='1')
 def test_value_cannot_score_early(self):
  ledger=str(self.d/'v.jsonl');issue_value_forecast(ledger=ledger,forecast_id='v',geography='US',series_id='CPI',unit='index',cutoff='2026-12-31T23:59:00+00:00',target_month='2027-01',prediction=3,lower=2,upper=4,interval_level=.8,model_id='m',model_version='1')
  with self.assertRaises(ValueError):score_value_forecast(ledger=ledger,forecast_id='v',actual=3,scored_at='2027-01-20T00:00:00+00:00')
 def test_beta_binomial_prior(self):self.assertAlmostEqual(beta_binomial_probability([0,0,1]),2/5)
 def test_event_metrics(self):
  m=event_metrics([{'probability':.8,'outcome':1},{'probability':.2,'outcome':0}]);self.assertAlmostEqual(m['brier'],.04);self.assertEqual(m['n'],2)
 def test_monthly_final_data_pseudo_uses_final_vintage(self):
  f=self.d/'m.csv'
  header=['series_id','period','value','published_at','source_id','vintage_quality','published_at_source','availability_date','availability_evidence_realtime_start','availability_evidence_type','availability_evidence_series_id','availability_evidence_period','availability_evidence_value','availability_evidence_response_sha256','availability_evidence_verified','availability_evidence_body_path','actual_available_interval_upper_bound_inclusive']
  rows=[
   ['X','2026-10','10','2026-11-01T00:00:00+00:00','s','real_time','official_bls_release_embargo_notice','2026-11-01','2026-11-01','direct_fred_series_observation_endpoint_probe','X','2026-10','10','a'*64,'true','data/raw/test/response.json','2026-11-01T00:00:00+00:00'],
   ['X','2026-10','12','2027-01-02T00:00:00+00:00','s','real_time','','','','','','','',''],
   ['X','2026-10','99','2026-11-02T00:00:00+00:00','s','final_only','','','','','','','','']
  ]
  f.write_text(','.join(header)+'\n'+'\n'.join(','.join(r) for r in rows)+'\n')
  vis=visible_monthly(load_monthly_csv(str(f)),'2026-12-01T00:00:00+00:00',strict=False)
  self.assertEqual(len(vis),1);self.assertEqual(vis[0]['value'],99)

 def test_date_only_alfred_rows_load_but_never_pass_strict_pit_without_endpoint_probe(self):
  f=self.d/'date_only.csv'
  f.write_text('series_id,period,value,published_at,source_id,vintage_quality\nCPIAUCSL,2026-11,326.1,,FRED_ALFRED:CPIAUCSL,availability_date_only\n')
  rows=load_monthly_csv(str(f));self.assertIsNone(rows[0]['published_at'])
  self.assertEqual(visible_monthly(rows,'2026-12-15T00:00:00+00:00',strict=True),[])
  self.assertEqual(visible_monthly(rows,'2026-12-15T00:00:00+00:00',strict=False),[])

 def test_final_data_pseudo_can_use_final_only_without_publication_time(self):
  f=self.d/'final.csv'
  f.write_text('series_id,period,value,published_at,source_id,vintage_quality\nCPIAUCSL,2026-11,326.1,,final_snapshot,final_only\n')
  rows=load_monthly_csv(str(f))
  self.assertEqual(visible_monthly(rows,'2026-12-15T00:00:00+00:00',strict=True),[])
  self.assertEqual(visible_monthly(rows,'2026-12-15T00:00:00+00:00',strict=False)[0]['value'],326.1)

 def test_same_time_conflict_rejected(self):
  f=self.d/'m.csv'
  header=['series_id','period','value','published_at','source_id','vintage_quality','published_at_source','availability_date','availability_evidence_realtime_start','availability_evidence_type','availability_evidence_series_id','availability_evidence_period','availability_evidence_value','availability_evidence_response_sha256','availability_evidence_verified','availability_evidence_body_path','actual_available_interval_upper_bound_inclusive']
  rows=[
   ['X','2026-10','10','2026-11-01T00:00:00+00:00','s','real_time','official_bls_release_embargo_notice','2026-11-01','2026-11-01','direct_fred_series_observation_endpoint_probe','X','2026-10','10','a'*64,'true','data/raw/test/response.json','2026-11-01T00:00:00+00:00'],
   ['X','2026-10','12','2026-11-01T00:00:00+00:00','s','real_time','official_bls_release_embargo_notice','2026-11-01','2026-11-01','direct_fred_series_observation_endpoint_probe','X','2026-10','12','b'*64,'true','data/raw/test/response-2.json','2026-11-01T00:00:00+00:00']
  ]
  f.write_text(','.join(header)+'\n'+'\n'.join(','.join(r) for r in rows)+'\n')
  with self.assertRaises(ValueError):visible_monthly(load_monthly_csv(str(f)),'2026-12-01T00:00:00+00:00',strict=False)

if __name__=='__main__':unittest.main()
