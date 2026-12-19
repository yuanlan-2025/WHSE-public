import tempfile,unittest
from pathlib import Path
from whse.provenance import build_manifest,write_manifest,verify_manifest
class ProvenanceTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name); (self.root/"raw").mkdir()
  (self.root/"raw"/"data.csv").write_text("x,y\n1,2\n",encoding="utf-8")
 def tearDown(self): self.tmp.cleanup()
 def build(self):
  return build_manifest(root=str(self.root),files=["raw/data.csv"],cutoff_at="2026-12-01T00:02:00Z",created_at="2026-12-01T00:01:00Z",sources=[{"source_id":"fred","retrieved_at":"2026-12-01T00:00:30Z","published_at":"2026-11-30T12:00:00Z"}])
 def test_roundtrip(self):
  out=self.root/"manifest.json"; write_manifest(self.build(),str(out)); self.assertTrue(verify_manifest(root=str(self.root),manifest_path=str(out))["valid"])
 def test_tampering_detected(self):
  out=self.root/"manifest.json"; write_manifest(self.build(),str(out)); (self.root/"raw"/"data.csv").write_text("changed"); self.assertFalse(verify_manifest(root=str(self.root),manifest_path=str(out))["valid"])
 def test_create_only(self):
  out=self.root/"manifest.json"; write_manifest(self.build(),str(out))
  with self.assertRaises(FileExistsError): write_manifest(self.build(),str(out))
 def test_reject_traversal(self):
  with self.assertRaises(ValueError): build_manifest(root=str(self.root),files=["../secret"],cutoff_at="2026-12-01T00:00:00Z")
 def test_reject_naive_timestamp(self):
  with self.assertRaises(ValueError): build_manifest(root=str(self.root),files=["raw/data.csv"],cutoff_at="2026-12-01T00:00:00")
 def test_separate_source_times(self): self.assertNotEqual(self.build()["sources"][0]["published_at"],self.build()["sources"][0]["retrieved_at"])
 def test_reject_publication_after_cutoff(self):
  with self.assertRaises(ValueError): build_manifest(root=str(self.root),files=["raw/data.csv"],cutoff_at="2026-12-01T00:00:00Z",sources=[{"source_id":"future","published_at":"2026-12-02T00:00:00Z"}])
 def test_reject_retrieval_after_cutoff(self):
  with self.assertRaises(ValueError): build_manifest(root=str(self.root),files=["raw/data.csv"],cutoff_at="2026-12-01T00:00:00Z",sources=[{"source_id":"late","retrieved_at":"2026-12-02T00:00:00Z"}])
 def test_reject_duplicate_source_id(self):
  with self.assertRaises(ValueError): build_manifest(root=str(self.root),files=["raw/data.csv"],cutoff_at="2026-12-01T00:02:00Z",sources=[{"source_id":"x"},{"source_id":"x"}])
 def test_verify_rejects_future_dated_source_metadata(self):
  out=self.root/"manifest.json"; m=self.build(); m["sources"][0]["published_at"]="2026-12-03T00:00:00+00:00"; write_manifest(m,str(out))
  with self.assertRaises(ValueError): verify_manifest(root=str(self.root),manifest_path=str(out))
 def test_reject_manifest_created_after_cutoff(self):
  with self.assertRaises(ValueError): build_manifest(root=str(self.root),files=["raw/data.csv"],cutoff_at="2026-12-01T00:00:00Z",created_at="2026-12-01T00:01:00Z")
if __name__=="__main__": unittest.main()
