import json,tempfile,unittest
from whse.ucdp_api import fetch_snapshot,monthly_counts,write_snapshot,write_monthly_csv
class Response:
 def __init__(self,payload):self.payload=payload
 def __enter__(self):return self
 def __exit__(self,*args):pass
 def read(self):return json.dumps(self.payload).encode()
class UCDPTests(unittest.TestCase):
 def test_token_required_without_network(self):
  with self.assertRaisesRegex(ValueError,"token required"):fetch_snapshot("gedevents","26.1",token="")
 def test_pagination_and_version_pin(self):
  calls=[]
  def opener(req,timeout=0):
   calls.append(req.full_url);page=1 if "page=1" in req.full_url else 2
   return Response({"TotalPages":2,"TotalCount":2,"Result":[{"id":page}]})
  snap=fetch_snapshot("gedevents","26.1",token="test-token",page_size=1,opener=opener)
  self.assertEqual([x["id"] for x in snap["records"]],[1,2]);self.assertIn("/gedevents/26.1?",calls[0])
 def test_incomplete_pages_rejected(self):
  def opener(req,timeout=0):
   page=1 if "page=1" in req.full_url else 2
   return Response({"TotalPages":2,"TotalCount":2,"Result":[{"id":1}] if page==1 else []})
  with self.assertRaisesRegex(ValueError,"incomplete"):fetch_snapshot("gedevents","26.1",token="x",page_size=1,opener=opener)
 def test_monthly_counts_release_time(self):
  snap={"resource":"gedevents","version":"26.0.10","records":[{"date_end":"2026-01-02","country_id":10,"country":"X","adm_1":"North"},{"date_end":"2026-01-15","country_id":10,"country":"X","adm_1":"North"},{"date_end":"2026-02-01","country_id":10,"country":"X","adm_1":"South"}]}
  rows=monthly_counts(snap,published_at="2026-02-20T10:00:00+00:00");country=[r for r in rows if r["geography_level"]=="country"]
  self.assertEqual([(r["period"],r["event_count"]) for r in country],[("2026-01",2),("2026-02",1)])
  self.assertTrue(all(r["published_at"].startswith("2026-02-20") for r in rows))
 def test_release_time_must_be_aware(self):
  with self.assertRaisesRegex(ValueError,"timezone"):monthly_counts({"records":[]},published_at="2026-02-20T10:00:00")
 def test_snapshots_are_create_only(self):
  with tempfile.TemporaryDirectory() as d:
   p=f"{d}/snap.json";write_snapshot({"records":[]},p)
   with self.assertRaises(FileExistsError):write_snapshot({"records":[]},p)
 def test_monthly_csv_create_only(self):
  with tempfile.TemporaryDirectory() as d:
   p=f"{d}/panel.csv";write_monthly_csv([],p)
   with self.assertRaises(FileExistsError):write_monthly_csv([],p)

 def test_monthly_counts_accepts_official_datetime_date_end(self):
  snap={"resource":"gedevents","version":"26.0.10","records":[
   {"id":1,"date_end":"2026-10-06 00:00:00.000","country_id":700,"country":"Afghanistan","adm_1":"Laghman province"},
   {"id":2,"date_end":"2026-10-18 00:00:00.000","country_id":700,"country":"Afghanistan","adm_1":"Kandahar province"}]}
  rows=monthly_counts(snap,published_at="2026-11-01T00:00:00+00:00")
  country=[r for r in rows if r["geography_level"]=="country"]
  self.assertEqual([(r["period"],r["event_count"]) for r in country],[("2026-10",2)])
 def test_quality_report_counts_dates_countries_and_duplicates(self):
  from whse.ucdp_api import candidate_quality_report
  rows=[
   {"id":1,"date_end":"2026-10-06 00:00:00.000","country_id":700,"country":"Afghanistan","adm_1":"Laghman"},
   {"id":1,"date_end":"2026-10-18 00:00:00.000","country_id":700,"country":"Afghanistan","adm_1":"Kandahar"},
   {"id":3,"date_end":"not-a-date","country_id":700,"country":"Afghanistan","adm_1":""}]
  report=candidate_quality_report(rows)
  self.assertEqual(report["records"],3)
  self.assertEqual(report["invalid_date_end_count"],1)
  self.assertEqual(report["duplicate_id_count"],1)
  self.assertEqual(report["country_count"],1)
 def test_monthly_counts_fail_closed_on_invalid_date(self):
  snap={"resource":"gedevents","version":"x","records":[
   {"date_end":"not-a-date","country_id":1,"country":"X"}]}
  with self.assertRaisesRegex(ValueError,"invalid date_end"):
   monthly_counts(snap,published_at="2026-02-20T10:00:00+00:00")


 def test_descriptive_monthly_counts_do_not_invent_publication_time(self):
  from whse.ucdp_api import monthly_counts_descriptive
  snap={"resource":"gedevents","version":"26.0.10","records":[
   {"id":1,"date_end":"2026-10-06 00:00:00.000","country_id":700,"country":"Afghanistan","adm_1":"Laghman province"}]}
  rows=monthly_counts_descriptive(snap)
  self.assertEqual(rows[0]["period"],"2026-10")
  self.assertEqual(rows[0]["event_count"],1)
  self.assertNotIn("published_at",rows[0])
  self.assertEqual(rows[0]["vintage_version"],"26.0.10")


 def test_release_month_basis_uses_version_not_event_end_month(self):
  from whse.ucdp_api import monthly_counts_descriptive, candidate_quality_report
  rows=[
   {"id":1,"date_start":"2026-10-30 00:00:00.000","date_end":"2026-11-06 00:00:00.000","country_id":700,"country":"Afghanistan","adm_1":"Laghman"},
   {"id":2,"date_start":"2026-09-29 00:00:00.000","date_end":"2026-10-02 00:00:00.000","country_id":700,"country":"Afghanistan","adm_1":"Kandahar"}]
  snap={"resource":"gedevents","version":"26.0.10","records":rows}
  report=candidate_quality_report(rows,"26.0.10")
  self.assertEqual(report["cross_month_date_range_count"],2)
  self.assertEqual(report["rows_with_start_or_end_in_release_month"],2)
  panel=monthly_counts_descriptive(snap,period_basis="release_month")
  country=[x for x in panel if x["geography_level"]=="country"]
  self.assertEqual(country[0]["period"],"2026-10")
  self.assertEqual(country[0]["event_count"],2)


 def test_release_month_endpoint_rule_flags_event_spanning_month(self):
  from whse.ucdp_api import candidate_quality_report
  rows=[{"id":622744,"date_start":"2026-01-01 00:00:00.000","date_end":"2026-03-11 00:00:00.000"}]
  report=candidate_quality_report(rows,"26.0.2")
  self.assertEqual(report["rows_with_start_or_end_in_release_month"],0)
  self.assertEqual(report["rows_without_start_or_end_in_release_month"],1)


 def test_code_status_sensitivity_clear_only(self):
  from whse.ucdp_api import monthly_counts_descriptive
  snap={"resource":"gedevents","version":"26.0.10","records":[
   {"id":1,"date_start":"2026-10-01","date_end":"2026-10-01","country_id":700,"country":"Afghanistan","adm_1":"Laghman","code_status":"Clear"},
   {"id":2,"date_start":"2026-10-02","date_end":"2026-10-02","country_id":700,"country":"Afghanistan","adm_1":"Laghman","code_status":"Check deaths"}]}
  all_rows=monthly_counts_descriptive(snap,period_basis="release_month",code_status="all")
  clear_rows=monthly_counts_descriptive(snap,period_basis="release_month",code_status="clear_only")
  all_country=[r for r in all_rows if r["geography_level"]=="country"][0]
  clear_country=[r for r in clear_rows if r["geography_level"]=="country"][0]
  self.assertEqual(all_country["event_count"],2)
  self.assertEqual(clear_country["event_count"],1)
  self.assertIn("status=clear_only",clear_country["source_id"])

if __name__=="__main__":unittest.main()
