"""Unauthenticated UCDP public CSV downloader.

Only HTTPS URLs on ucdp.uu.se are accepted. Raw bytes are archived unchanged;
a point-in-time panel is produced only when an independently verified release
timestamp is supplied by the caller.
"""
from __future__ import annotations
from datetime import datetime
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlparse
import csv, hashlib, io, json

def fetch_public_csv(url: str, version: str, *, opener=urlopen) -> dict:
    parsed=urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != "ucdp.uu.se":
        raise ValueError("only HTTPS downloads hosted on ucdp.uu.se are allowed")
    if not parsed.path.lower().endswith(".csv"):
        raise ValueError("URL must point directly to a CSV file")
    if not version.strip():
        raise ValueError("dataset version is required")
    req=Request(url,headers={"User-Agent":"WHSE/1.3.0"})
    with opener(req,timeout=120) as response:
        raw=response.read()
    if not raw or b"\\x00" in raw[:4096]:
        raise ValueError("download is empty or does not look like a text CSV")
    text=raw.decode("utf-8-sig")
    reader=csv.DictReader(io.StringIO(text))
    if not reader.fieldnames or not {"date_end","country_id","country"}.issubset(set(reader.fieldnames)):
        raise ValueError("CSV schema does not match expected UCDP event fields")
    records=list(reader)
    return {"source":"UCDP","resource":"gedevents_csv","version":version,
            "download_url":url,"retrieved_at":datetime.now().astimezone().isoformat(),
            "record_count":len(records),"raw_sha256":hashlib.sha256(raw).hexdigest(),
            "raw_bytes":raw,"records":records}

def write_public_snapshot(snapshot: dict, raw_path: str|Path,
                          manifest_path: str|Path) -> dict:
    raw_path=Path(raw_path); manifest_path=Path(manifest_path)
    raw_path.parent.mkdir(parents=True,exist_ok=True)
    manifest_path.parent.mkdir(parents=True,exist_ok=True)
    with raw_path.open("xb") as f: f.write(snapshot["raw_bytes"])
    manifest={k:v for k,v in snapshot.items() if k not in ("raw_bytes","records")}
    manifest.update(raw_file=str(raw_path),records_in_memory=len(snapshot["records"]))
    with manifest_path.open("x",encoding="utf-8") as f:
        json.dump(manifest,f,indent=2,ensure_ascii=False,sort_keys=True);f.write("\\n")
    return manifest

def monthly_counts_from_csv_snapshot(snapshot: dict, *, published_at: str) -> list[dict]:
    from .ucdp_api import monthly_counts
    return monthly_counts(snapshot,published_at=published_at)
