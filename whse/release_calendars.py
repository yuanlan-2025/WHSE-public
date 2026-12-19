"""Parse archived official macro release calendars into auditable scheduled events.

The parser is deliberately conservative: it extracts only explicitly tabulated
calendar events. It never infers actual data availability from a scheduled time.
"""
from __future__ import annotations
import argparse, csv, hashlib, html, json, re, xml.etree.ElementTree as ElementTree
from email.utils import parsedate_to_datetime
from datetime import date, datetime
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
MONTHS = {m.lower(): i for i, m in enumerate(
    ["January","February","March","April","May","June","July","August","September","October","November","December"], 1
)}
SERIES_MAP = {
    "consumer price index": ["CPIAUCSL", "CPILFESL"],
    "employment situation": ["UNRATE", "PAYEMS"],
}
EVENT_SCHEMA = "whse.scheduled_release_event.v1"

def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def unfold_ics(text: str) -> list[str]:
    physical = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    lines: list[str] = []
    for line in physical:
        if line.startswith((" ", "\t")) and lines:
            lines[-1] += line[1:]
        else:
            lines.append(line)
    return lines

def parse_ics(text: str, source_id: str, source_url: str, snapshot_sha256: str) -> list[dict]:
    lines = unfold_ics(text)
    events: list[dict] = []
    inside = False
    props: dict[str, tuple[str, dict[str, str]]] = {}
    for line in lines + ["END:VEVENT"]:
        if line == "BEGIN:VEVENT":
            inside, props = True, {}
            continue
        if line == "END:VEVENT" and inside:
            summary = props.get("SUMMARY", ("", {}))[0]
            start, params = props.get("DTSTART", ("", {}))
            if start and re.fullmatch(r"\d{8}T\d{4,6}", start):
                fmt = "%Y%m%dT%H%M%S" if len(start) == 15 else "%Y%m%dT%H%M"
                local = datetime.strptime(start, fmt).replace(tzinfo=ET)
                normalized = summary.replace("\\,", ",").replace("\\;", ";")
                mapped = SERIES_MAP.get(normalized.casefold(), [])
                events.append({
                    "event_schema": EVENT_SCHEMA, "event_id": props.get("UID", ("", {}))[0],
                    "source_id": source_id, "source_url": source_url, "source_sha256": snapshot_sha256,
                    "event_title": normalized, "series_ids": mapped, "reference_period": None,
                    "scheduled_at": local.isoformat(), "timezone": params.get("TZID", "US-Eastern"),
                    "time_precision": "minute" if len(start) == 13 or start.endswith("00") else "second",
                    "event_kind": "scheduled_release", "evidence_kind": "official_calendar_entry",
                    "actual_available_at": None, "actual_availability_status": "not_established",
                    "calendar_publication_time": None, "feed_published_at": None, "published_at": None,
                    "availability_class": "scheduled_time_only" if mapped else "unmapped_calendar_event",
                })
            inside = False
            continue
        if inside and ":" in line:
            left, value = line.split(":", 1)
            bits = left.split(";")
            key = bits[0].upper()
            params = {}
            for bit in bits[1:]:
                if "=" in bit:
                    k, v = bit.split("=", 1); params[k.upper()] = v.strip('"')
            props[key] = (value, params)
    return events


class AnchorParser(HTMLParser):
    """Collect visible anchor text and hrefs without interpreting page prose as events."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.anchors=[]
        self.current=None
    def handle_starttag(self, tag, attrs):
        if tag=="a":
            self.current={"href":dict(attrs).get("href",""),"text":""}
    def handle_data(self, data):
        if self.current is not None:
            self.current["text"] += data
    def handle_endtag(self, tag):
        if tag=="a" and self.current is not None:
            self.current["text"]=" ".join(self.current["text"].split())
            self.anchors.append(self.current)
            self.current=None

def parse_fomc_archive(text, source_id, source_url, digest):
    """Parse dated FOMC archive links; archive dates are dates, never exact release times."""
    parser=AnchorParser(); parser.feed(text); out=[]
    for anchor in parser.anchors:
        href=html.unescape(anchor["href"])
        match=re.search(r"/newsevents/pressreleases/monetary(20\d{2})(\d{2})(\d{2})([a-z]?)\.htm$",href,re.I)
        if not match:
            continue
        year,month,day=int(match.group(1)),int(match.group(2)),int(match.group(3))
        try:
            event_date=date(year,month,day).isoformat()
        except ValueError:
            continue
        title=anchor["text"]
        lower=title.casefold()
        if "minutes of the federal open market committee" in lower:
            kind="fomc_minutes"
        elif "issues fomc statement" in lower:
            kind="fomc_statement"
        elif "economic projections" in lower:
            kind="fomc_economic_projections"
        elif "longer-run goals" in lower or "monetary policy strategy" in lower:
            kind="fomc_policy_strategy"
        elif "implementation note" in lower:
            kind="fomc_implementation_note"
        else:
            kind="fomc_other_press_release"
        if href.startswith("/"):
            href="https://www.federalreserve.gov"+href
        out.append({
            "event_schema":EVENT_SCHEMA,"event_id":href,
            "source_id":source_id,"source_url":source_url,"source_sha256":digest,
            "event_title":title,"series_ids":[],"reference_period":None,
            "event_date":event_date,"scheduled_at":None,"timezone":"America/New_York",
            "time_precision":"date","event_kind":kind,"evidence_kind":"official_archive_link_date",
            "actual_available_at":None,"actual_availability_status":"not_established",
            "calendar_publication_time":None,"feed_published_at":None,"published_at":None,
            "availability_class":"archive_date_only"
        })
    seen=set(); unique=[]
    for event in out:
        key=(event["event_id"],event["event_kind"])
        if key not in seen:
            seen.add(key); unique.append(event)
    return unique

class TableParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables=[]; self.table=None; self.row=None; self.cell=None; self.capture_small=False
    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        if tag=="table":
            self.table={"id":a.get("id",""),"class":a.get("class",""),"rows":[]}; self.tables.append(self.table)
        elif self.table is not None and tag=="tr":
            self.row=[]
        elif self.row is not None and tag in ("td","th"):
            self.cell={"tag":tag,"text":"","class":a.get("class","")}
        elif self.cell is not None and tag in ("div","small","strong","a","span"):
            self.cell["text"] += " "
    def handle_data(self, data):
        if self.cell is not None:
            self.cell["text"] += data
    def handle_endtag(self, tag):
        if tag in ("td","th") and self.cell is not None and self.row is not None:
            self.cell["text"]=" ".join(self.cell["text"].split())
            self.row.append(self.cell); self.cell=None
        elif tag=="tr" and self.row is not None and self.table is not None:
            self.table["rows"].append(self.row); self.row=None
        elif tag=="table" and self.table is not None:
            self.table=None

def _date(text: str, year: int | None = None) -> datetime | None:
    s=" ".join(html.unescape(text).replace("\xa0"," ").split()).replace(".", "")
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%b %d %Y"):
        try: return datetime.strptime(s, fmt)
        except ValueError: pass
    if year is not None:
        for fmt in ("%B %d", "%b %d"):
            try: return datetime.strptime(f"{s} {year}", fmt)
            except ValueError: pass
    return None

def _event(source_id, source_url, digest, title, series, date, time, reference=None, event_id=None, availability="scheduled_time_only"):
    if date is None: return None
    t=" ".join((time or "").split()).upper().replace(" ", "")
    parsed_time=None
    for fmt in ("%I:%M%p", "%I%p"):
        try: parsed_time=datetime.strptime(t,fmt).time(); break
        except ValueError: pass
    if parsed_time is None: return None
    local=datetime.combine(date.date(), parsed_time).replace(tzinfo=ET)
    return {
        "event_schema":EVENT_SCHEMA,"event_id":event_id,
        "source_id":source_id,"source_url":source_url,"source_sha256":digest,
        "event_title":title,"series_ids":series,"reference_period":reference,
        "scheduled_at":local.isoformat(),"timezone":"America/New_York","time_precision":"minute",
        "event_kind":"scheduled_release","evidence_kind":"official_calendar_table",
        "actual_available_at":None,"actual_availability_status":"not_established",
        "calendar_publication_time":None,"feed_published_at":None,"published_at":None,"availability_class":availability,
    }

def parse_bls_html(text, source_id, source_url, digest):
    p=TableParser(); p.feed(text); out=[]
    for table in p.tables:
        if "release-list" not in (table["id"]+" "+table["class"]): continue
        for row in table["rows"]:
            if len(row)<3: continue
            ref=row[0]["text"]; d=_date(row[1]["text"])
            # If a source omits the release year, derive it from the reference month
            # and roll forward when the release occurs in the next calendar year.
            m=re.search(r"\\b(20\\d{2})\\b",ref)
            if d is None and m:
                y=int(m.group(1)); d=_date(row[1]["text"]+", "+str(y))
                if d and d.month < MONTHS.get(ref.split()[0].lower(), 1): d=d.replace(year=y+1)
            if d is None: continue
            series=["CPIAUCSL","CPILFESL"] if source_id=="bls_cpi" else ["UNRATE","PAYEMS"]
            title="Consumer Price Index" if source_id=="bls_cpi" else "Employment Situation"
            e=_event(source_id,source_url,digest,title,series,d,row[2]["text"],reference=ref)
            if e: out.append(e)
    return out

def parse_bea_html(text, source_id, source_url, digest):
    p=TableParser(); p.feed(text); out=[]; year=None
    for table in p.tables:
        if table["id"]!="release-schedule-table": continue
        for row in table["rows"]:
            if len(row)<3: continue
            date_text=row[0]["text"]
            # Date cell contains e.g. "December 18 8:30 AM".
            dm=re.search(r"([A-Za-z]+\s+\d{1,2})",date_text)
            tm=re.search(r"(\d{1,2}:\d{2}\s*[AP]M)",date_text,re.I)
            if not dm or not tm: continue
            # Year is taken only from the explicit table heading immediately before rows when present.
            if year is None: 
                # BEA current schedule page labels its table by a Year YYYY header.
                m=re.search(r"Year\s+(20\d{2})",text)
                if m: year=int(m.group(1))
            if year is None: continue
            d=_date(dm.group(1)+", "+str(year))
            title=row[2]["text"]
            lower=title.casefold()
            series=["GDPC1"] if ("gross domestic product" in lower or re.search(r"\bgdp\b",lower)) else []
            kind="GDP estimate release" if series else "BEA scheduled release"
            e=_event(source_id,source_url,digest,title,series,d,tm.group(1),availability="scheduled_time_only" if series else "unmapped_calendar_event")
            if e:
                e["event_kind"]=kind
                out.append(e)
    return out

def parse_g17_html(text, source_id, source_url, digest):
    # The Fed page explicitly states 9:15 a.m. for monthly releases and noon
    # for annual revisions. These are scheduled times, not proof of first data access.
    out=[]
    heading=re.search(r"The G\.17 release will be issued on the following dates\.(.*?)<h5>\s*Historical Release Dates",text,re.I|re.S)
    if heading:
        section=heading.group(1)
        for pm in re.finditer(r"<strong>(20\d{2}):</strong>(.*?)</p>",section,re.I|re.S):
            year=int(pm.group(1))
            body=html.unescape(re.sub(r"<[^>]+>"," ",pm.group(2))).replace("\xa0"," ")
            for mm in re.finditer(r"\b(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2})\b([^,.;]*)",body,re.I):
                month,day,tail=mm.group(1),int(mm.group(2)),mm.group(3).casefold()
                annual="annual revision" in tail
                d=datetime(year,MONTHS[month.casefold()],day)
                tm="12:00 PM" if annual else "09:15 AM"
                title="G.17 Annual Revision" if annual else "G.17 Monthly Release"
                e=_event(source_id,source_url,digest,title,["INDPRO"],d,tm,
                    availability="scheduled_time_only")
                if e:
                    e["event_kind"]="scheduled_annual_revision" if annual else "scheduled_monthly_release"
                    e["evidence_kind"]="official_release_dates_section"
                    out.append(e)
    # Also preserve explicit date-only release/revision notices on the landing page.
    patterns=[r"(?:release dated|published on)\s+(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2}),\s*(20\d{2})"]
    for pat in patterns:
        for m in re.finditer(pat,text,re.I):
            d=datetime.strptime(f"{m.group(1)} {m.group(2)} {m.group(3)}","%B %d %Y")
            out.append({
                "event_schema":EVENT_SCHEMA,"event_id":None,"source_id":source_id,"source_url":source_url,
                "source_sha256":digest,"event_title":"Industrial Production and Capacity Utilization (G.17) release/revision notice",
                "series_ids":["INDPRO"],"reference_period":None,"scheduled_at":d.date().isoformat(),
                "timezone":"America/New_York","time_precision":"date","event_kind":"published_release_notice_date",
                "evidence_kind":"official_landing_page_notice","actual_available_at":None,
                "actual_availability_status":"date_only_notice_not_exact_access_time",
                "calendar_publication_time":None,"feed_published_at":None,"published_at":None,"availability_class":"date_only_notice",
            })
    seen=set(); unique=[]
    for e in out:
        k=(e["scheduled_at"],e["event_title"])
        if k not in seen: seen.add(k); unique.append(e)
    return unique


def _feed_reference_period(title, archive_url=None):
    """Resolve a BLS reference month from its explicit title month and archive date.

    BLS archive URLs encode the release date. If the title gives only a month,
    the reference year is derived relative to that release date (monthly data are
    released after the reference month). This labels the observation period; it
    is not evidence of publication or endpoint availability.
    """
    full=re.search(r"\b(January|February|March|April|May|June|July|August|September|October|November|December)\s+(20\d{2})\b",title,re.I)
    if full:
        return f"{full.group(1).title()} {full.group(2)}", "explicit_title_month_and_year"
    aliases={name.casefold():name.title() for name in MONTHS}
    aliases.update({name[:3].casefold():name.title() for name in MONTHS})
    found=re.findall(r"\b(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.?(?=\s|[,;:]|$)",title,re.I)
    normalized=[]
    for token in found:
        key=token.casefold().rstrip(".")
        if key in aliases:
            normalized.append(aliases[key])
        elif key[:3] in aliases:
            normalized.append(aliases[key[:3]])
    unique=list(dict.fromkeys(normalized))
    if len(unique)!=1 or not archive_url:
        return None, "unresolved_or_ambiguous_title_month"
    release=re.search(r"_(\d{2})(\d{2})(20\d{2})\.htm(?:l)?$",archive_url,re.I)
    if not release:
        return None, "archive_release_date_missing"
    release_month,release_day,release_year=map(int,release.groups())
    try:
        datetime(release_year,release_month,release_day)
    except ValueError:
        return None, "archive_release_date_invalid"
    reference_month=MONTHS[unique[0].casefold()]
    reference_year=release_year-1 if reference_month>=release_month else release_year
    return f"{unique[0]} {reference_year}", "explicit_title_month_plus_archive_release_date"


def parse_bls_rss(text, source_id, source_url, digest):
    """Preserve official RSS item timestamps as feed metadata, never actual availability."""
    root=ElementTree.fromstring(text)
    series=(["CPIAUCSL","CPILFESL"] if source_id=="bls_cpi_rss"
            else ["UNRATE","PAYEMS"])
    out=[]
    def local(tag):
        return tag.rsplit("}",1)[-1].lower()
    for item in root.iter():
        if local(item.tag) not in ("item","entry"):
            continue
        fields={}
        for child in list(item):
            key=local(child.tag)
            value=(child.text or "").strip()
            if key=="link" and not value:
                value=child.attrib.get("href","")
            fields[key]=value
        title=fields.get("title","").strip()
        raw_date=fields.get("pubdate") or fields.get("published") or fields.get("updated")
        if not title or not raw_date:
            continue
        try:
            try:
                dt=parsedate_to_datetime(raw_date)
            except (TypeError, ValueError, OverflowError):
                dt=datetime.fromisoformat(raw_date.replace("Z","+00:00"))
        except (TypeError, ValueError, OverflowError):
            continue
        if dt.tzinfo is None:
            continue
        feed_time=dt.isoformat()
        link=fields.get("link") or source_url
        guid=fields.get("guid") or fields.get("id") or link
        reference_period, reference_period_basis = _feed_reference_period(title, link)
        archive_date_match=re.search(r"_(\d{2})(\d{2})(20\d{2})\.htm(?:l)?$",link,re.I)
        archive_release_date=None
        if archive_date_match:
            mm,dd,yy=map(int,archive_date_match.groups())
            try: archive_release_date=date(yy,mm,dd).isoformat()
            except ValueError: archive_release_date=None
        out.append({
            "event_schema":EVENT_SCHEMA,"event_id":guid,"source_id":source_id,
            "source_url":source_url,"source_sha256":digest,"event_title":title,
            "series_ids":series,"reference_period":reference_period,"reference_period_basis":reference_period_basis,"release_archive_date":archive_release_date,"scheduled_at":None,
            "timezone":str(dt.tzinfo),"time_precision":"feed_timestamp",
            "event_kind":"official_rss_news_release_item","evidence_kind":"official_rss_item",
            "actual_available_at":None,"actual_availability_status":"not_established",
            "calendar_publication_time":None,"feed_published_at":feed_time,
            "published_at":None,"availability_class":"feed_publication_metadata_only",
            "feed_item_url":link
        })
    return out


def _parse_archived_calendar_source(source_id: str, body: bytes, source_url: str, digest: str) -> list[dict]:
    text = body.decode("utf-8-sig", errors="strict")
    if source_id == "bls_master_calendar":
        return parse_ics(text, source_id, source_url, digest)
    if source_id in ("bls_cpi", "bls_employment"):
        return parse_bls_html(text, source_id, source_url, digest)
    if source_id in ("bls_cpi_rss", "bls_employment_rss"):
        return parse_bls_rss(text, source_id, source_url, digest)
    if source_id == "bea_schedule":
        return parse_bea_html(text, source_id, source_url, digest)
    if source_id == "fed_g17":
        return parse_g17_html(text, source_id, source_url, digest)
    if source_id == "fed_fomc_archive":
        return parse_fomc_archive(text, source_id, source_url, digest)
    return []


def _calendar_event_identity(event: dict) -> str:
    # A stable publisher ID alone is insufficient: schedules and RSS entries can
    # be revised in place. Fingerprint the event's explicit semantic attributes
    # together with its ID so a revised date/title becomes knowable only from
    # the first snapshot containing that exact version.
    identity = {
        "event_id": str(event.get("event_id")) if event.get("event_id") not in (None, "") else None,
        "event_title": event.get("event_title"),
        "event_date": event.get("event_date"),
        "scheduled_at": event.get("scheduled_at"),
        "reference_period": event.get("reference_period"),
        "series_ids": sorted(event.get("series_ids") or []),
        "event_kind": event.get("event_kind"),
        "evidence_kind": event.get("evidence_kind"),
        "feed_published_at": event.get("feed_published_at"),
        "feed_item_url": event.get("feed_item_url"),
        "timezone": event.get("timezone"),
        "time_precision": event.get("time_precision"),
    }
    return json.dumps(identity, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def first_observed_calendar_events(repository_root: Path) -> dict[tuple[str, str], str]:
    """Find each official calendar event's earliest verified WHSE snapshot observation.

    Snapshot retrieval time is the earliest time WHSE can prove it knew the
    event. Every raw body is SHA-256 checked against both index and manifest.
    This is archive knowability, not publisher publication or endpoint availability.
    """
    root = Path(repository_root).resolve()
    base = root / "data" / "raw" / "official_release_calendars"
    first: dict[tuple[str, str], str] = {}
    if not base.exists():
        return first
    for index_path in sorted(base.glob("*/*/index.json")):
        index = json.loads(index_path.read_text(encoding="utf-8"))
        observed = index.get("retrieved_at_utc")
        try:
            observed_dt = datetime.fromisoformat(str(observed).replace("Z", "+00:00"))
            if observed_dt.tzinfo is None or observed_dt.utcoffset() is None:
                raise ValueError
        except (TypeError, ValueError):
            raise RuntimeError(f"Invalid calendar snapshot retrieval timestamp: {index_path}")
        observed = observed_dt.isoformat()
        for entry in index.get("entries", []):
            sid = entry.get("source_id")
            if sid not in {
                "bls_master_calendar", "bls_cpi", "bls_employment",
                "bls_cpi_rss", "bls_employment_rss", "bea_schedule",
                "fed_g17", "fed_fomc_archive",
            }:
                continue
            raw = (root / entry["raw_path"]).resolve()
            manifest_path = (root / entry["manifest_path"]).resolve()
            if not raw.is_relative_to(root) or not manifest_path.is_relative_to(root):
                raise RuntimeError("Historical calendar snapshot path escapes repository root")
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            body = raw.read_bytes()
            digest = hashlib.sha256(body).hexdigest()
            if digest != entry.get("sha256") or digest != manifest.get("sha256"):
                raise RuntimeError(f"Historical calendar SHA-256 mismatch: {raw}")
            if manifest.get("source_url") is None:
                raise RuntimeError(f"Historical calendar manifest has no source_url: {manifest_path}")
            for event in _parse_archived_calendar_source(sid, body, manifest["source_url"], digest):
                key = (sid, _calendar_event_identity(event))
                previous = first.get(key)
                if previous is None or observed_dt < datetime.fromisoformat(previous):
                    first[key] = observed
    return first


def first_observed_feed_items(repository_root: Path):
    """Compatibility wrapper preserving the historical (source_id, event_id) key shape."""
    first = first_observed_calendar_events(repository_root)
    output = {}
    for (source_id, fingerprint), observed in first.items():
        if source_id not in ("bls_cpi_rss", "bls_employment_rss"):
            continue
        identity = json.loads(fingerprint)
        event_id = identity.get("event_id")
        if event_id:
            key = (source_id, event_id)
            previous = output.get(key)
            if previous is None or datetime.fromisoformat(observed) < datetime.fromisoformat(previous):
                output[key] = observed
    return output

def parse_snapshot(snapshot_dir: Path):
    index=json.loads((snapshot_dir/"index.json").read_text(encoding="utf-8"))
    all_events=[]; source_counts=[]
    for entry in index["entries"]:
        raw=snapshot_dir/Path(entry["raw_path"]).name
        manifest_path=snapshot_dir/Path(entry["manifest_path"]).name
        manifest=json.loads(manifest_path.read_text(encoding="utf-8"))
        body=raw.read_bytes(); digest=sha256(body)
        if digest!=entry["sha256"] or digest!=manifest["sha256"]:
            raise RuntimeError(f"SHA-256 mismatch: {raw.name}")
        sid=entry["source_id"]; url=manifest["source_url"]
        events=_parse_archived_calendar_source(sid,body,url,digest)
        for event in events:
            event["snapshot_observed_at"]=index["retrieved_at_utc"]
        all_events.extend(events); source_counts.append({"source_id":sid,"events_parsed":len(events),"sha256_verified":True})
    first_seen=first_observed_calendar_events(Path(__file__).resolve().parents[1])
    for event in all_events:
        event["first_observed_by_whse_at"]=first_seen.get((event["source_id"],_calendar_event_identity(event)))
    all_events.sort(key=lambda e:(e.get("scheduled_at") or e.get("feed_published_at") or "",e["source_id"],e["event_title"]))
    return index,all_events,source_counts

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--snapshot-dir",required=True)
    ap.add_argument("--out-root",default="reports/official_release_calendars")
    args=ap.parse_args()
    snap=Path(args.snapshot_dir); index,events,counts=parse_snapshot(snap)
    out=Path(args.out_root); out.mkdir(parents=True,exist_ok=True)
    stamp=index["retrieved_at_utc"].replace(":","").replace("-","")
    jsonl=out/f"scheduled_release_events_{stamp}.jsonl"
    csvp=out/f"scheduled_release_events_{stamp}.csv"
    with jsonl.open("x",encoding="utf-8") as f:
        for e in events: f.write(json.dumps(e,ensure_ascii=False,sort_keys=True)+"\n")
    fields=list(dict.fromkeys(k for event in events for k in event)) if events else ["event_schema","source_id","event_title","scheduled_at"]
    with csvp.open("x",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(events)
    summary={"report_version":"1.2","snapshot_index":str(snap/"index.json"),"snapshot_retrieved_at_utc":index["retrieved_at_utc"],"events_total":len(events),"mapped_series_events":sum(bool(e["series_ids"]) for e in events),"events_by_source":counts,"feed_events_total":sum(e["source_id"] in ("bls_cpi_rss","bls_employment_rss") for e in events),"feed_first_observed_populated":sum(bool(e.get("first_observed_by_whse_at")) for e in events if e["source_id"] in ("bls_cpi_rss","bls_employment_rss")),"calendar_first_observed_populated":sum(bool(e.get("first_observed_by_whse_at")) for e in events),"snapshot_observed_at_populated":sum(bool(e.get("snapshot_observed_at")) for e in events),"actual_available_at_populated":sum(bool(e.get("actual_available_at")) for e in events),"published_at_populated":sum(bool(e.get("published_at")) for e in events),"interpretation":"Official schedule and feed metadata plus earliest verified WHSE archive-observation timestamps for calendar events; these establish when WHSE had the event in its archive, not publisher first-publication time or exact data endpoint availability."}
    summaryp=out/f"scheduled_release_events_{stamp}.summary.json"
    summaryp.write_text(json.dumps(summary,ensure_ascii=False,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"status":"success","summary":summary,"jsonl":str(jsonl),"csv":str(csvp),"summary_path":str(summaryp)},ensure_ascii=False,indent=2))
    return 0
if __name__=="__main__": raise SystemExit(main())
