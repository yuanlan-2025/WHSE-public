"""GDELT DOC 2.0 recent-news coverage adapter.

The returned values are coverage attention signals, not verified event counts.
DOC article search is a rolling near-term window; this adapter is not a full
historical archive and must not be used to fabricate old point-in-time inputs.
"""
from __future__ import annotations
import json, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path

BASE = "https://api.gdeltproject.org/api/v2/doc/doc"


def fetch_coverage_timeline(query: str, timespan: str = "1month", mode: str = "TimelineVol") -> dict:
    if not query.strip(): raise ValueError("query is required")
    if mode not in {"TimelineVol","TimelineVolRaw","TimelineTone","TimelineSourceCountry","TimelineLang"}:
        raise ValueError("unsupported GDELT timeline mode")
    params={"query":query,"mode":mode,"format":"json","timespan":timespan}
    url=BASE+"?"+urllib.parse.urlencode(params)
    req=urllib.request.Request(url,headers={"User-Agent":"WHSE/1.3.0"})
    with urllib.request.urlopen(req,timeout=60) as response:
        payload=json.loads(response.read().decode("utf-8"))
    return {"source":"GDELT_DOC_2_0","query":query,"mode":mode,"timespan":timespan,
            "retrieved_at_utc":datetime.now(timezone.utc).isoformat(),
            "interpretation":"news coverage attention signal; not a verified event count",
            "payload":payload,"api_url":BASE}


def write_snapshot(snapshot: dict, path: str) -> None:
    Path(path).parent.mkdir(parents=True,exist_ok=True)
    with open(path,"x",encoding="utf-8") as f: json.dump(snapshot,f,ensure_ascii=False,indent=2)
