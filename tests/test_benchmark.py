import tempfile,unittest
from pathlib import Path
from whse.benchmark import validate_rows,model_report,paired_brier_comparison,write_jsonl,load_jsonl
class BenchmarkTests(unittest.TestCase):
 def setUp(self):
  self.rows=[]
  for q,y in [("q1",1),("q2",0),("q3",1),("q4",0)]:
   self.rows += [{"question_id":q,"model_id":"A","probability":.8 if y else .2,"outcome":y},{"question_id":q,"model_id":"B","probability":.6 if y else .4,"outcome":y}]
 def test_model_report(self):
  r=model_report(self.rows);self.assertEqual(r["n_questions"],4);self.assertLess(r["models"]["A"]["brier"],r["models"]["B"]["brier"])
 def test_paired_comparison(self):
  r=paired_brier_comparison(self.rows,"A","B",bootstrap_samples=200);self.assertEqual(r["interpretation"],"model_a better");self.assertEqual(r["n_shared_questions"],4)
 def test_duplicate_question_model_rejected(self):
  with self.assertRaises(ValueError):validate_rows(self.rows+[self.rows[0]])
 def test_outcome_and_probability_validation(self):
  with self.assertRaises(ValueError):validate_rows([{"question_id":"q","model_id":"m","probability":1,"outcome":1}])
  with self.assertRaises(ValueError):validate_rows([{"question_id":"q","model_id":"m","probability":.5,"outcome":2}])
 def test_jsonl_roundtrip_create_only(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"x.jsonl";write_jsonl(self.rows,p);self.assertEqual(len(load_jsonl(p)),8)
   with self.assertRaises(FileExistsError):write_jsonl(self.rows,p)
 def test_outcome_mismatch_rejected(self):
  x=[dict(r) for r in self.rows];x[-1]["outcome"]=1
  with self.assertRaises(ValueError):paired_brier_comparison(x,"A","B",bootstrap_samples=200)
if __name__=="__main__":unittest.main()
