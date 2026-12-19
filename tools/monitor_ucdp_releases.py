#!/usr/bin/env python3
"""Discover and create-only archive the current UCDP Candidate CSV releases."""
from __future__ import annotations
import csv, hashlib, html, io, json, os, pathlib, re, sys, tempfile
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen

BASE = "https://ucdp.uu.se"
DOWNLOAD_PAGE = BASE + "/downloads/"
PREFIX = "/downloads/candidateged/"
MONTHLY_RE = re.compile(r"^GEDEvent_v(\d{2})_0_(\d{1,2})\.csv$", re.I)
QUARTERLY_RE = re.compile(r"^GEDEvent_v(\d{2})_(\d{2})_(\d{2})_(\d{2})\.csv$", re.I)
UA = "WHSE release monitor (research tool)"

class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs = []
    def handle_starttag(self, tag, attrs):
        if tag.lower() == "a":
            self.hrefs.extend(html.unescape(v) for k, v in attrs if k.lower() == "href" and v)

def fetch(url, method="GET"):
    req = Request(url, method=method, headers={"User-Agent": UA, "Accept": "text/html,text/csv,application/octet-stream,*/*"})
    with urlopen(req, timeout=90) as response:
        return (response.read() if method != "HEAD" else b""), {k.lower(): v for k, v in response.headers.items()}, response.geturl(), getattr(response, "status", 200)

def discover():
    body, _, final_url, status = fetch(DOWNLOAD_PAGE)
    if status != 200:
        raise RuntimeError(f"Download center HTTP {status}")
    parser = Links()
    parser.feed(body.decode("utf-8", errors="replace"))
    found = {}
    for href in parser.hrefs:
        absolute = urljoin(final_url, href)
        parsed = urlparse(absolute)
        if parsed.scheme != "https" or parsed.netloc.lower() != "ucdp.uu.se" or not parsed.path.startswith(PREFIX):
            continue
        filename = pathlib.PurePosixPath(parsed.path).name
        m = MONTHLY_RE.match(filename)
        q = QUARTERLY_RE.match(filename)
        if m:
            yy, month = m.groups()
            item = {"kind":"monthly","version":f"{yy}.0.{int(month):02d}","filename":filename,"url":absolute,"sort":f"20{yy}{int(month):02d}"}
        elif q:
            y1, m1, y2, m2 = q.groups()
            item = {"kind":"quarterly","version":f"{y1}.{int(m1):02d}.{y2}.{int(m2):02d}","filename":filename,"url":absolute,"sort":f"20{y1}20{y2}{int(m2):02d}"}
        else:
            continue
        found[absolute] = item
    latest = []
    for kind in ("monthly", "quarterly"):
        candidates = [x for x in found.values() if x["kind"] == kind]
        if candidates:
            latest.append(max(candidates, key=lambda x: x["sort"]))
    if not latest:
        raise RuntimeError("No current UCDP Candidate CSV links found")
    return latest

def atomic_create(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError(f"Refusing to overwrite immutable file: {path}")
    fd, tmp = tempfile.mkstemp(prefix=path.name+".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data); handle.flush(); os.fsync(handle.fileno())
        os.link(tmp, path)
    finally:
        try: os.unlink(tmp)
        except FileNotFoundError: pass

def archive(item):
    kind, version = item["kind"], item["version"]
    root = pathlib.Path("data/raw/ucdp_candidate" if kind == "monthly" else "data/raw/ucdp_candidate_quarterly")
    csv_path = root / item["filename"]
    manifest_path = root / (csv_path.stem + ".manifest.json")
    if csv_path.exists() or manifest_path.exists():
        if not (csv_path.exists() and manifest_path.exists()):
            raise RuntimeError(f"Partial immutable archive for {version}; refusing overwrite")
        raw = csv_path.read_bytes()
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        digest = hashlib.sha256(raw).hexdigest()
        expected_bytes = manifest.get("byte_count", manifest.get("bytes"))
        if digest != manifest.get("sha256") or len(raw) != expected_bytes:
            raise RuntimeError(f"Existing archive integrity mismatch for {version}")
        return {"version":version,"kind":kind,"status":"already_archived","rows":manifest.get("record_count",manifest.get("rows")),"sha256":digest}

    raw, headers, final_url, status = fetch(item["url"])
    if status != 200 or not raw or b"\x00" in raw[:4096]:
        raise RuntimeError(f"Invalid CSV response for {version}: HTTP {status}, bytes={len(raw)}")
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
        required = {"id","date_start","date_end","country_id","country","adm_1"}
        if kind == "quarterly": required.add("code_status")
        columns = set(reader.fieldnames or [])
        if not required.issubset(columns):
            raise RuntimeError(f"Required columns missing for {version}: {sorted(required-columns)}")
        rows = list(reader)
    except UnicodeDecodeError as exc:
        raise RuntimeError(f"CSV is not UTF-8 for {version}") from exc
    ids = [str(row.get("id","")).strip() for row in rows]
    if not rows or any(not value for value in ids):
        raise RuntimeError(f"Empty rows or missing event IDs for {version}")
    if len(ids) != len(set(ids)):
        raise RuntimeError(f"Duplicate event IDs in {version}")
    for field in ("date_start","date_end"):
        if any(not str(row.get(field,"")).strip() for row in rows):
            raise RuntimeError(f"Missing {field} values in {version}")
    digest = hashlib.sha256(raw).hexdigest()
    manifest = {
        "source":"UCDP","dataset":"UCDP Candidate Events Dataset (global)","release_type":kind,
        "version":version,"source_url":item["url"],"final_url":final_url,"http_status":status,
        "retrieved_at":datetime.now(timezone.utc).isoformat(),"published_at":None,
        "published_at_note":"Exact public availability timestamp not independently verified; retrieval time and HTTP Last-Modified are not substitutes.",
        "http_last_modified":headers.get("last-modified"),"content_type":headers.get("content-type"),
        "record_count":len(rows),"byte_count":len(raw),"sha256":digest,"required_columns":sorted(required),
        "license":"CC BY 4.0","citation":"Hegre, Croicu, Eck & Högbladh (2020), Introducing the UCDP Candidate Events Dataset; cite the applicable UCDP Candidate codebook.",
        "point_in_time_status":"not_eligible_for_strict_realtime_until_public_release_timestamp_is_verified"
    }
    atomic_create(csv_path, raw)
    atomic_create(manifest_path, (json.dumps(manifest,indent=2,ensure_ascii=False)+"\n").encode("utf-8"))
    return {"version":version,"kind":kind,"status":"archived_new","rows":len(rows),"bytes":len(raw),"sha256":digest,"http_last_modified":headers.get("last-modified")}

def main():
    items = discover()
    results = [archive(item) for item in items]
    print(json.dumps({
        "monitor":"ucdp_candidate_current_release","checked_at":datetime.now(timezone.utc).isoformat(),
        "download_page":DOWNLOAD_PAGE,"discovered_release_count":len(items),"results":results,
        "publication_timestamp_policy":"published_at remains null unless independently verified",
        "scope":"Latest monthly and latest quarterly Candidate CSV linked from current official page; historical backfill is separate."
    },indent=2,ensure_ascii=False))

if __name__ == "__main__":
    try: main()
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise
