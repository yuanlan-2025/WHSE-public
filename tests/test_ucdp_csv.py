import unittest, tempfile
from pathlib import Path
from whse.ucdp_csv import fetch_public_csv, write_public_snapshot, monthly_counts_from_csv_snapshot

class Response:
    def __init__(self,body): self.body=body
    def __enter__(self): return self
    def __exit__(self,*args): pass
    def read(self): return self.body

class PublicCSVTests(unittest.TestCase):
    def test_download_and_parse(self):
        raw=b"id,date_end,country_id,country,adm_1\n1,2026-01-02,4,Test,North\n"
        snap=fetch_public_csv("https://ucdp.uu.se/downloads/candidateged/test.csv","test",
            opener=lambda req,timeout=0:Response(raw))
        self.assertEqual(snap["record_count"],1)
        self.assertEqual(len(snap["raw_sha256"]),64)
    def test_reject_non_ucdp_host(self):
        with self.assertRaises(ValueError):
            fetch_public_csv("https://example.com/data.csv","x",opener=lambda *a,**k:None)
    def test_reject_non_csv(self):
        with self.assertRaises(ValueError):
            fetch_public_csv("https://ucdp.uu.se/data.json","x",opener=lambda *a,**k:None)
    def test_snapshot_preserves_raw_and_is_create_only(self):
        raw=b"id,date_end,country_id,country,adm_1\n1,2026-01-02,4,Test,North\n"
        snap=fetch_public_csv("https://ucdp.uu.se/downloads/candidateged/test.csv","test",
            opener=lambda req,timeout=0:Response(raw))
        with tempfile.TemporaryDirectory() as d:
            rp=Path(d)/"raw.csv"; mp=Path(d)/"manifest.json"
            write_public_snapshot(snap,rp,mp)
            self.assertEqual(rp.read_bytes(),raw)
            with self.assertRaises(FileExistsError): write_public_snapshot(snap,rp,mp)

if __name__=="__main__": unittest.main()
