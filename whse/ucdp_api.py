"""UCDP version-pinned API snapshot and monthly count normalizer.

Requires an API token issued by UCDP. Tokens are read from UCDP_API_TOKEN and
are never written to snapshots. Dataset release time must be supplied by the
operator: event records do not establish their own publication/availability time.
"""
from __future__ import annotations
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import hashlib, json, os

BASE="https://ucdpapi.pcr.uu.se/api"

def fetch_snapshot(resource: str, version: str, *, token: str|None=None,
                   page_size: int=1000, max_pages: int=10000,
                   opener=urlopen) -> dict:
    if not resource or "/" in resource or not version or "/" in version:
        raise ValueError("resource and version must be simple non-empty path segments")
    token=token or os.environ.get("UCDP_API_TOKEN")
    if not token: raise ValueError("UCDP API token required; set UCDP_API_TOKEN")
    if not 1<=page_size<=1000: raise ValueError("page_size must be between 1 and 1000")
    if max_pages<1: raise ValueError("max_pages must be >= 1")
    pages=[]; total_pages=None; total_count=None
    for page in range(1,max_pages+1):
        query=urlencode({"pagesize":page_size,"page":page})
        req=Request(f"{BASE}/{resource}/{version}?{query}",headers={"x-ucdp-access-token":token,"User-Agent":"WHSE/1.3.0"})
        with opener(req,timeout=60) as response:
            payload=json.loads(response.read().decode("utf-8"))
        if not isinstance(payload,dict) or not isinstance(payload.get("Result"),list):
            raise ValueError(f"unexpected UCDP API response on page {page}")
        if total_pages is None:
            total_pages=int(payload.get("TotalPages",0)); total_count=int(payload.get("TotalCount",0))
            if total_pages<0 or total_pages>max_pages: raise ValueError("UCDP page count exceeds configured max_pages")
        pages.extend(payload["Result"])
        if page>=total_pages: break
    else:
        raise ValueError("UCDP pagination did not complete within max_pages")
    if total_count is not None and len(pages)!=total_count:
        raise ValueError(f"UCDP pagination incomplete: expected {total_count}, received {len(pages)}")
    retrieved=datetime.now().astimezone().isoformat()
    body={"source":"UCDP","resource":resource,"version":version,"retrieved_at":retrieved,
          "total_count":total_count,"total_pages":total_pages,"records":pages}
    canonical=json.dumps(body,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()
    body["records_sha256"]=hashlib.sha256(canonical).hexdigest()
    return body

def write_snapshot(snapshot: dict, path: str|Path) -> str:
    p=Path(path);p.parent.mkdir(parents=True,exist_ok=True)
    with p.open("x",encoding="utf-8") as f: json.dump(snapshot,f,ensure_ascii=False,sort_keys=True,indent=2);f.write("\n")
    return hashlib.sha256(p.read_bytes()).hexdigest()

def _event_date(value: object):
    """Parse UCDP date_end, which is commonly an ISO datetime, not date-only."""
    from datetime import date, datetime
    if value is None or not str(value).strip():
        raise ValueError("empty date_end")
    raw=str(value).strip()
    try:
        return datetime.fromisoformat(raw.replace("Z","+00:00")).date()
    except ValueError:
        try:
            return date.fromisoformat(raw)
        except ValueError as exc:
            raise ValueError(f"invalid UCDP date_end: {raw!r}") from exc


def candidate_quality_report(records: list[dict], version: str|None=None) -> dict:
    """Structural diagnostics for one immutable Candidate vintage."""
    from collections import Counter
    end_dates=[]; start_dates=[]; invalid_end=[]; invalid_start=[]
    missing_country=[]; missing_ids=[]; ids=[]
    end_months=Counter(); start_months=Counter(); code_status=Counter()
    countries=set(); admin1=set(); cross_month=0
    for index,event in enumerate(records,1):
        s=None; d=None
        try:
            d=_event_date(event.get("date_end"))
            end_dates.append(d); end_months[f"{d.year:04d}-{d.month:02d}"]+=1
        except ValueError as exc:
            invalid_end.append({"row":index,"reason":str(exc)})
        try:
            s=_event_date(event.get("date_start"))
            start_dates.append(s); start_months[f"{s.year:04d}-{s.month:02d}"]+=1
        except ValueError as exc:
            invalid_start.append({"row":index,"reason":str(exc)})
        if event.get("country_id") in (None,"") or not str(event.get("country","")).strip():
            missing_country.append(index)
        if event.get("id") in (None,""):
            missing_ids.append(index)
        else:
            ids.append(str(event["id"]))
        code_status[str(event.get("code_status") or "MISSING")]+=1
        if event.get("country_id") not in (None,""):
            countries.add(str(event["country_id"]))
        if event.get("country_id") not in (None,"") and str(event.get("adm_1","")).strip():
            admin1.add((str(event["country_id"]),str(event["adm_1"]).strip()))
        if s is not None and d is not None and s.year*12+s.month != d.year*12+d.month:
            cross_month+=1
    duplicates=sorted(k for k,n in Counter(ids).items() if n>1)
    release_month=None; release_interval_matches=None; release_interval_mismatches=[]
    if version:
        parts=version.split(".")
        if len(parts)==3 and parts[1]=="0" and parts[0].isdigit() and parts[2].isdigit():
            release_month=f"{2000+int(parts[0]):04d}-{int(parts[2]):02d}"
            release_interval_matches=0
            release_interval_mismatches=[]
            release_year,release_month_number=(int(x) for x in release_month.split("-"))
            release_index=release_year*12+release_month_number
            for row_number,event in enumerate(records,1):
                try:
                    s=_event_date(event.get("date_start")); d=_event_date(event.get("date_end"))
                    start_month=f"{s.year:04d}-{s.month:02d}"
                    end_month=f"{d.year:04d}-{d.month:02d}"
                    if start_month==release_month or end_month==release_month:
                        release_interval_matches+=1
                    elif len(release_interval_mismatches)<20:
                        release_interval_mismatches.append({
                            "row":row_number,"id":event.get("id"),
                            "date_start":event.get("date_start"),"date_end":event.get("date_end")
                        })
                except ValueError:
                    pass
    return {
        "records":len(records),
        "valid_date_start":len(start_dates),
        "invalid_date_start_count":len(invalid_start),
        "invalid_date_start_examples":invalid_start[:20],
        "valid_date_end":len(end_dates),
        "invalid_date_end_count":len(invalid_end),
        "invalid_date_end_examples":invalid_end[:20],
        "cross_month_date_range_count":cross_month,
        "missing_country_count":len(missing_country),
        "missing_country_examples":missing_country[:20],
        "missing_id_count":len(missing_ids),
        "duplicate_id_count":len(duplicates),
        "duplicate_id_examples":duplicates[:20],
        "date_start_min":min(start_dates).isoformat() if start_dates else None,
        "date_start_max":max(start_dates).isoformat() if start_dates else None,
        "date_end_min":min(end_dates).isoformat() if end_dates else None,
        "date_end_max":max(end_dates).isoformat() if end_dates else None,
        "date_start_months":dict(sorted(start_months.items())),
        "date_end_months":dict(sorted(end_months.items())),
        "code_status_counts":dict(sorted(code_status.items())),
        "release_month_from_version":release_month,
        "rows_with_start_or_end_in_release_month":release_interval_matches,
        "rows_without_start_or_end_in_release_month":len(records)-release_interval_matches if release_interval_matches is not None else None,
        "release_month_endpoint_mismatch_examples":release_interval_mismatches[:20] if release_interval_matches is not None else [],
        "country_count":len(countries),
        "admin1_name_count":len(admin1),
    }


def monthly_counts_descriptive(snapshot: dict, period_basis: str="date_end",
                               code_status: str="all") -> list[dict]:
    """Descriptive counts by event date or release month, with status sensitivity."""
    if period_basis not in {"date_start","date_end","release_month"}:
        raise ValueError("period_basis must be date_start, date_end, or release_month")
    if code_status not in {"all","clear_only"}:
        raise ValueError("code_status must be all or clear_only")
    records=snapshot.get("records")
    if not isinstance(records,list): raise ValueError("snapshot records must be a list")
    quality=candidate_quality_report(records, str(snapshot.get("version") or ""))
    if period_basis in {"date_start","release_month"} and quality["invalid_date_start_count"]:
        raise ValueError(f"cannot aggregate: {quality['invalid_date_start_count']} rows have invalid date_start")
    if period_basis in {"date_end","release_month"} and quality["invalid_date_end_count"]:
        raise ValueError(f"cannot aggregate: {quality['invalid_date_end_count']} rows have invalid date_end")
    if quality["missing_country_count"]:
        raise ValueError(f"cannot aggregate: {quality['missing_country_count']} rows lack country identifiers")
    selected_records=records if code_status=="all" else [r for r in records if str(r.get("code_status","")).strip().lower()=="clear"]
    buckets={}
    for event in selected_records:
        if period_basis=="date_start":
            d=_event_date(event.get("date_start"))
            period=f"{d.year:04d}-{d.month:02d}"
        elif period_basis=="date_end":
            d=_event_date(event.get("date_end"))
            period=f"{d.year:04d}-{d.month:02d}"
        else:
            period=quality.get("release_month_from_version")
            if not period:
                raise ValueError("release_month basis requires a monthly version like 26.0.10")
        country_id=event["country_id"]; country=event["country"]
        country_key=f"UCDP-country-{country_id}"
        keys=[(country_key,None,"country",str(country))]
        adm=event.get("adm_1")
        if adm:
            adm_key=f"UCDP-admin1-{country_id}-{adm}"
            keys.append((adm_key,country_key,"admin1",str(adm)))
        for geo,parent,level,label in keys:
            k=(geo,period)
            if k not in buckets:
                buckets[k]={"geography_id":geo,"parent_id":parent or "",
                    "geography_level":level,"period":period,"event_count":0,
                    "source_id":f"UCDP:{snapshot.get('resource')}:{snapshot.get('version')}:status={code_status}",
                    "vintage_version":str(snapshot.get("version") or ""),
                    "code_status_filter":code_status}
            buckets[k]["event_count"]+=1
    return sorted(buckets.values(),key=lambda r:(r["geography_id"],r["period"]))


def monthly_counts(snapshot: dict, *, published_at: str, code_status: str="all") -> list[dict]:
    """Build a forecast-engine panel only when a verified release time is supplied."""
    dt=datetime.fromisoformat(published_at.replace("Z","+00:00"))
    if dt.tzinfo is None: raise ValueError("published_at must include timezone")
    rows=monthly_counts_descriptive(snapshot, code_status=code_status)
    return [{**row,"published_at":dt.isoformat()} for row in rows]

def write_monthly_csv(rows: list[dict], path: str|Path) -> None:
    import csv
    fields=["geography_id","parent_id","geography_level","period","event_count","published_at","source_id"]
    p=Path(path);p.parent.mkdir(parents=True,exist_ok=True)
    with p.open("x",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
