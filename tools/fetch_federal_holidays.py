# -*- coding: utf-8 -*-
"""Capture the official federal holiday list and check the registry against it.

The release-event registry lists the federal holidays that move a business
day, and it is not allowed to infer them at runtime. The list therefore needs
an independent source: the Office of Personnel Management publishes the
federal holiday schedule, with the observed dates the government actually
takes off, and that page is captured here.

The tool writes the captured page and a manifest that holds, for every year,
the holiday dates as published. A reader can compare the registry with the
manifest without trusting the tool that produced either.

Usage:
    py -3 tools/fetch_federal_holidays.py [--capture-id ID] [--out-root DIR]
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_ROOT = REPO_ROOT / "data" / "raw" / "official_release_calendars"

OPM_URL = "https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/"
MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11,
    "december": 12,
}
ROW_RE = re.compile(
    r"<tr[^>]*>(.*?)</tr>", re.S | re.I)
CELL_RE = re.compile(r"<t[dh][^>]*>(.*?)</t[dh]>", re.S | re.I)
DATE_RE = re.compile(
    r"(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),\s+"
    r"([A-Z][a-z]+)\s+(\d{1,2})")


def resolve_observed_year(
    schedule_year: int, month: int, day: int, day_of_week: str
) -> int:
    """Return the calendar year of a date published under a schedule year.

    The OPM tables are grouped by the year of the holiday, not always by the
    year in which it is observed. New Year's Day of 2028, for example, is
    observed on Friday 31 December 2027. The published weekday resolves that
    ambiguity: the schedule year or the preceding year makes the date fall on
    the stated weekday.
    """
    for candidate in (schedule_year, schedule_year - 1):
        try:
            observed = date(candidate, month, day)
        except ValueError:
            continue
        if observed.strftime("%A") == day_of_week:
            return candidate
    raise ValueError(
        "the published weekday does not match any adjacent year: "
        f"schedule_year={schedule_year}, month={month}, day={day}, "
        f"day_of_week={day_of_week!r}"
    )


def fetch(url: str, timeout: int = 45) -> tuple[int, bytes, dict, str | None]:
    request = Request(url, headers={
        "User-Agent": "WHSE-FEDFUNDS-release-evidence/1.0",
        "Accept": "text/html,*/*",
    })
    try:
        with urlopen(request, timeout=timeout) as response:
            return response.status, response.read(), dict(response.headers.items()), None
    except HTTPError as exc:
        return exc.code, exc.read(), dict(exc.headers.items()), "http_error"
    except (URLError, TimeoutError, OSError) as exc:
        return 0, b"", {}, type(exc).__name__


def parse_year_tables(page: str, years: set[int] | None = None) -> dict[int, list[dict]]:
    """Read the per-year holiday tables of the OPM page.

    Every table starts with a ``Date``/``Holiday`` header and lists the
    observed dates the government takes off. The year is the heading that
    precedes the table, so the page is walked in order and the most recent
    year heading decides which year a table belongs to.

    ``years`` limits the result to the schedule years the caller needs. The
    historical tables on the same page are left untouched, so an unrelated
    historical schedule cannot break the current capture.
    """
    result: dict[int, list[dict]] = {}
    wanted = set(years) if years is not None else None
    position = 0
    for match in re.finditer(r"<table.*?</table>", page, re.S | re.I):
        before = page[position:match.start()]
        found_years = re.findall(r"\b(20\d{2})\b", re.sub(r"<[^>]+>", " ", before))
        current_year = int(found_years[-1]) if found_years else None
        position = match.end()
        if current_year is None:
            continue
        if wanted is not None and current_year not in wanted:
            continue
        rows = []
        for row in ROW_RE.findall(match.group(0)):
            cells = [
                re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", cell))).strip()
                for cell in CELL_RE.findall(row)
            ]
            if len(cells) < 2:
                continue
            date_match = DATE_RE.search(cells[0])
            if not date_match:
                continue
            month = MONTHS.get(date_match.group(2).lower())
            if month is None:
                continue
            day = int(date_match.group(3))
            day_of_week = date_match.group(1)
            observed_year = resolve_observed_year(
                current_year, month, day, day_of_week)
            rows.append({
                "date": f"{observed_year:04d}-{month:02d}-{day:02d}",
                "holiday": cells[1],
                "day_of_week": day_of_week,
                "schedule_year": current_year,
            })
        if rows:
            result.setdefault(current_year, []).extend(rows)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-root", default=str(OUT_ROOT))
    parser.add_argument("--capture-id", default=None)
    parser.add_argument("--years", default="2026,2027,2028")
    args = parser.parse_args(argv)

    captured_at = args.capture_id or datetime.now(timezone.utc).strftime(
        "%Y%m%dT%H%M%SZ")
    out_dir = Path(args.out_root) / captured_at
    out_dir.mkdir(parents=True, exist_ok=True)

    status, body, headers, error = fetch(OPM_URL)
    page = body.decode("utf-8", errors="replace")
    print(f"opm federal holidays: status={status} bytes={len(body)} error={error}")

    tables = parse_year_tables(page, years=set(int(y) for y in args.years.split(",") if y.strip()))
    wanted = [int(y) for y in args.years.split(",") if y.strip()]
    holidays: dict[str, list[dict]] = {}
    for year in wanted:
        rows = tables.get(year, [])
        holidays[str(year)] = rows
        print(f"  {year}: {len(rows)} published holidays")

    snapshot_path = out_dir / "opm_federal_holidays.html"
    snapshot_path.write_bytes(body)

    manifest = {
        "manifest_schema": "whse.fed_federal_holidays.v1",
        "captured_at": captured_at,
        "captured_at_is_publication_time": False,
        "source": {
            "publisher": "U.S. Office of Personnel Management",
            "document": "Federal Holidays",
            "url": OPM_URL,
        },
        "policy": {
            "observed_dates": "The page lists the dates the government actually observes, including the shifts that a holiday on a weekend causes.",
            "schedule_year": "Tables are grouped by the holiday's schedule year. A holiday for the next year can be observed at the end of the previous year; the published weekday determines the actual calendar year.",
            "capture_time": "Transport metadata only. It is never a publication time.",
        },
        "http_status": status,
        "bytes": len(body),
        "sha256": hashlib.sha256(body).hexdigest(),
        "last_modified_header": (headers.get("Last-Modified")
                                 or headers.get("last-modified")),
        "local_path": snapshot_path.relative_to(REPO_ROOT).as_posix(),
        "years": holidays,
    }
    manifest_path = out_dir / "federal_holidays.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("written:", manifest_path.relative_to(REPO_ROOT).as_posix())
    return 0 if status == 200 else 1


if __name__ == "__main__":
    sys.exit(main())
