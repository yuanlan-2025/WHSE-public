"""Offline parser and mapping prototype for direct Board G.17 sources.

This module is an offline parsing/validation prototype (H1). It performs no
network access, does not call FRED/ALFRED, and does not declare any
observation strict-PIT eligible. The collection/evidence contract for the
bytes this module parses is documented in ``docs/G17_DIRECT_SOURCE_PIT.md``.

Parsed sources:
- ``revh_sa.txt``: the Board's fixed-width revision-history file of seasonally
  adjusted index levels and percentage changes (``init`` and ``rev1``..``rev6``
  stages for four industry groups and nine suffixes).
- ``release_dates.htm``: the Board's historical release-dates ``<pre>`` table
  indexed by release month, including ``NA`` and dual-date rows.

Mapping convention (derived and cross-checked against the May 2026 stages):
``release_month = observation_month + (stage_index + 1)`` months, where
``stage_index`` is 0 for ``init`` and 1..6 for ``rev1``..``rev6``. The table's
first column is the release month, not the observation month.
"""
from __future__ import annotations

import hashlib
import html
import re
from decimal import Decimal
from dataclasses import dataclass, field
from datetime import date
from typing import Iterable, Iterator

STAGES: tuple[str, ...] = ("init", "rev1", "rev2", "rev3", "rev4", "rev5", "rev6")
# Offset in months from the observation month to the release month.
STAGE_RELEASE_MONTH_OFFSET: dict[str, int] = {
    stage: index + 1 for index, stage in enumerate(STAGES)
}

INDUSTRIES: dict[str, str] = {
    "b50001": "Total industrial production",
    "b00004": "Manufacturing",
    "g21": "Mining",
    "g2211a2": "Electric and gas utilities",
}

SUFFIX_NAMES: dict[str, str] = {
    "s": "Index level",
    "s85": "85th percentile for index level",
    "s15": "15th percentile for index level",
    "pct": "Monthly percentage change",
    "pct85": "85th percentile for monthly percentage change",
    "pct15": "15th percentile for monthly percentage change",
    "qpct": "Quarterly percentage change",
    "qpct85": "85th percentile for quarterly percentage change",
    "qpct15": "15th percentile for quarterly percentage change",
}

MONTHLY_SUFFIXES = frozenset({"s", "s85", "s15", "pct", "pct85", "pct15"})
QUARTERLY_SUFFIXES = frozenset({"qpct", "qpct85", "qpct15"})
PERIODS_PER_YEAR: dict[str, int] = {
    **{suffix: 12 for suffix in MONTHLY_SUFFIXES},
    **{suffix: 4 for suffix in QUARTERLY_SUFFIXES},
}

# The Board's revhist.htm says: "Data begin in January 1972 for all of the index
# levels except the fifth and sixth revisions, which begin in 2007." The actual
# file contains rev5/rev6 values earlier than 2007; see
# documented_rev5_rev6_start_discrepancies().
DOCUMENTED_REV5_REV6_START_YEAR = 2007

MONTHS: dict[str, int] = {
    name: index
    for index, name in enumerate(
        [
            "January",
            "February",
            "March",
            "April",
            "May",
            "June",
            "July",
            "August",
            "September",
            "October",
            "November",
            "December",
        ],
        1,
    )
}

# Fixed-width layout of revh_sa.txt documented by the Board:
# columns 1-25: quoted series code padded with spaces
# columns 26-29: four-digit year
# columns 30-149: up to 12 monthly values (or 4 quarterly values), 10 chars each
CODE_FIELD_WIDTH = 25
YEAR_FIELD_START = 25
YEAR_FIELD_END = 29
VALUE_FIELD_START = 29
VALUE_FIELD_WIDTH = 10

_DESCRIPTOR_LINE = re.compile(r'"(?:Initial|First|Second|Third|Fourth|Fifth|Sixth|Seventh)\b[^"]*"')
_YEAR_FIELD = re.compile(r"\d{4}")
_VALUE_TOKEN = re.compile(r"-?\d+\.\d{4}")

_RELEASE_MONTH_LINE = re.compile(r"^([A-Za-z]+)\s+(\d{4})\s+(.+?)\s*$")
_RELEASE_DATE_TOKEN = re.compile(r"^(\d{1,2})-([A-Za-z]+)-(\d{4})$")


@dataclass(frozen=True)
class G17Issue:
    """A structural or semantic problem found while parsing a G.17 source."""

    line_number: int | None
    kind: str
    detail: str


@dataclass(frozen=True)
class RevhRow:
    """One fixed-width row of revh_sa.txt (one series code and one year)."""

    code: str
    stage: str
    industry: str
    suffix: str
    year: int
    values: tuple[Decimal | None, ...]
    line_number: int

    @property
    def periods_per_year(self) -> int:
        return len(self.values)

    def value(self, period: int) -> float | None:
        """Return the value for a 1-based month (or quarter for ``qpct*``)."""
        if not 1 <= period <= len(self.values):
            raise ValueError(
                f"period {period} out of range 1..{len(self.values)} for {self.code}"
            )
        return self.values[period - 1]


@dataclass(frozen=True)
class RevhObservation:
    """One non-missing observation from a parsed revh_sa.txt row."""

    code: str
    stage: str
    industry: str
    suffix: str
    year: int
    period: int
    value: Decimal
    line_number: int

    @property
    def period_label(self) -> str:
        if self.suffix in QUARTERLY_SUFFIXES:
            return f"{self.year:04d}-Q{self.period}"
        return f"{self.year:04d}-{self.period:02d}"


@dataclass
class RevhSaFile:
    """Parsed revh_sa.txt content plus any fail-closed structural issues."""

    rows: tuple[RevhRow, ...] = ()
    issues: tuple[G17Issue, ...] = ()
    descriptor_count: int = 0

    @property
    def ok(self) -> bool:
        return not self.issues

    def row(self, code: str, year: int) -> RevhRow | None:
        for row in self.rows:
            if row.code == code and row.year == year:
                return row
        return None

    def observations(self) -> Iterator[RevhObservation]:
        for row in self.rows:
            for period, value in enumerate(row.values, 1):
                if value is not None:
                    yield RevhObservation(
                        code=row.code,
                        stage=row.stage,
                        industry=row.industry,
                        suffix=row.suffix,
                        year=row.year,
                        period=period,
                        value=value,
                        line_number=row.line_number,
                    )

    def first_available(self, code: str) -> tuple[int, int] | None:
        """Return the earliest (year, period) with a non-missing value."""
        best: tuple[int, int] | None = None
        for row in self.rows:
            if row.code != code:
                continue
            for period, value in enumerate(row.values, 1):
                if value is None:
                    continue
                candidate = (row.year, period)
                if best is None or candidate < best:
                    best = candidate
                break
        return best


def _parse_revh_data_line(
    line: str, line_number: int, issues: list[G17Issue]
) -> RevhRow | None:
    if len(line) < YEAR_FIELD_END:
        issues.append(
            G17Issue(line_number, "truncated_line", f"line shorter than year field: {len(line)} chars")
        )
        return None
    if not line.startswith('"'):
        issues.append(
            G17Issue(line_number, "invalid_line_format", "data row must start with a quoted series code")
        )
        return None
    closing = line.find('"', 1)
    if closing < 0:
        issues.append(G17Issue(line_number, "malformed_code_field", "unterminated quoted series code"))
        return None
    code = line[1:closing]
    if closing >= CODE_FIELD_WIDTH or line[closing + 1 : CODE_FIELD_WIDTH].strip():
        issues.append(
            G17Issue(
                line_number,
                "malformed_code_field",
                f"code field must be a quoted code padded to column {CODE_FIELD_WIDTH}: {code!r}",
            )
        )
        return None
    parts = code.split(".")
    if len(parts) != 3:
        issues.append(
            G17Issue(line_number, "malformed_series_code", f"expected stage.industry.suffix, got {code!r}")
        )
        return None
    stage, industry, suffix = parts
    valid = True
    if stage not in STAGE_RELEASE_MONTH_OFFSET:
        issues.append(G17Issue(line_number, "unknown_stage", f"unknown stage {stage!r} in {code!r}"))
        valid = False
    if industry not in INDUSTRIES:
        issues.append(
            G17Issue(line_number, "unknown_industry", f"unknown industry {industry!r} in {code!r}")
        )
        valid = False
    if suffix not in PERIODS_PER_YEAR:
        issues.append(G17Issue(line_number, "unknown_suffix", f"unknown suffix {suffix!r} in {code!r}"))
        valid = False
    if not valid:
        return None

    year_text = line[YEAR_FIELD_START:YEAR_FIELD_END]
    if not _YEAR_FIELD.fullmatch(year_text):
        issues.append(G17Issue(line_number, "invalid_year", f"year field {year_text!r} is not a four-digit year"))
        return None
    year = int(year_text)
    if not 1900 <= year <= 2100:
        issues.append(G17Issue(line_number, "invalid_year", f"year {year} outside supported range 1900..2100"))
        return None

    periods = PERIODS_PER_YEAR[suffix]
    expected_length = VALUE_FIELD_START + periods * VALUE_FIELD_WIDTH
    if len(line) < expected_length:
        issues.append(
            G17Issue(
                line_number,
                "truncated_line",
                f"expected {expected_length} chars for {periods} values, got {len(line)}",
            )
        )
        return None
    if len(line) > expected_length:
        issues.append(
            G17Issue(
                line_number,
                "unexpected_trailing_characters",
                f"expected {expected_length} chars, got {len(line)}",
            )
        )
        return None

    values: list[Decimal | None] = []
    for index in range(periods):
        start = VALUE_FIELD_START + index * VALUE_FIELD_WIDTH
        field_text = line[start : start + VALUE_FIELD_WIDTH]
        token = field_text.strip()
        if token.lower() == "na":
            values.append(None)
            continue
        if not _VALUE_TOKEN.fullmatch(token):
            issues.append(
                G17Issue(
                    line_number,
                    "invalid_value",
                    f"period {index + 1} of {code!r} {year}: {token!r} is not 'na' or a 4-decimal number",
                )
            )
            return None
        values.append(Decimal(token))

    numeric_positions = [index for index, value in enumerate(values) if value is not None]
    if numeric_positions:
        first, last = numeric_positions[0], numeric_positions[-1]
        if any(value is None for value in values[first : last + 1]):
            issues.append(
                G17Issue(
                    line_number,
                    "interior_missing_value",
                    f"'na' appears between numeric values in {code!r} {year}",
                )
            )
            return None

    return RevhRow(
        code=code,
        stage=stage,
        industry=industry,
        suffix=suffix,
        year=year,
        values=tuple(values),
        line_number=line_number,
    )


def parse_revh_sa(data: bytes | str) -> RevhSaFile:
    """Parse and validate revh_sa.txt fixed-width content (offline).

    Fail-closed behaviour: malformed rows are reported as issues and are not
    added to ``rows``; duplicate (code, year) rows keep the first occurrence and
    report a ``duplicate_key`` issue. Missing values (``na``) are preserved as
    ``None`` and may only appear as a leading or trailing run in a row.
    """
    text = data.decode("utf-8") if isinstance(data, (bytes, bytearray)) else data
    text = text.lstrip("\ufeff")
    rows: list[RevhRow] = []
    issues: list[G17Issue] = []
    seen_keys: dict[tuple[str, int], int] = {}
    descriptor_count = 0

    for line_number, raw_line in enumerate(text.splitlines(), 1):
        line = raw_line.rstrip("\r")
        if not line.strip():
            continue
        if line.startswith("Series"):
            # The file has one column header for monthly rows and another for
            # quarterly rows (e.g. "... Q1 Q2 Q3 Q4").
            continue
        stripped = line.strip()
        if (
            stripped.startswith('"')
            and stripped.endswith('"')
            and _DESCRIPTOR_LINE.fullmatch(stripped)
        ):
            descriptor_count += 1
            continue
        row = _parse_revh_data_line(line, line_number, issues)
        if row is None:
            continue
        key = (row.code, row.year)
        if key in seen_keys:
            issues.append(
                G17Issue(
                    line_number,
                    "duplicate_key",
                    f"duplicate row for {row.code!r} {row.year}; first seen at line {seen_keys[key]}",
                )
            )
            continue
        seen_keys[key] = line_number
        rows.append(row)

    return RevhSaFile(rows=tuple(rows), issues=tuple(issues), descriptor_count=descriptor_count)


def documented_rev5_rev6_start_discrepancies(revh: RevhSaFile) -> dict[str, tuple[int, int]]:
    """Return rev5/rev6 series whose first non-missing period predates 2007.

    The revhist.htm documentation states that fifth and sixth revisions begin
    in 2007, while the actual revh_sa.txt file contains earlier values for some
    series. This helper surfaces that discrepancy instead of silently dropping
    or accepting those rows.
    """
    result: dict[str, tuple[int, int]] = {}
    codes = sorted({row.code for row in revh.rows if row.stage in ("rev5", "rev6")})
    for code in codes:
        first = revh.first_available(code)
        if first is not None and first[0] < DOCUMENTED_REV5_REV6_START_YEAR:
            result[code] = first
    return result


@dataclass(frozen=True)
class ReleaseDateEntry:
    """One release-month row of the Board's historical release-dates table."""

    year: int
    month: int
    raw: str
    status: str  # "single", "missing", "multiple", "invalid"
    dates: tuple[date, ...] = ()
    line_number: int | None = None

    @property
    def release_month_label(self) -> str:
        return f"{self.year:04d}-{self.month:02d}"


@dataclass
class ReleaseDatesTable:
    """Parsed historical release-dates table indexed by (year, month)."""

    entries: dict[tuple[int, int], ReleaseDateEntry] = field(default_factory=dict)
    issues: tuple[G17Issue, ...] = ()

    @property
    def ok(self) -> bool:
        return not self.issues

    def entry(self, year: int, month: int) -> ReleaseDateEntry | None:
        return self.entries.get((year, month))


def _parse_release_date_token(token: str) -> date | None:
    match = _RELEASE_DATE_TOKEN.fullmatch(token.strip())
    if not match:
        return None
    day_text, month_name, year_text = match.groups()
    month = MONTHS.get(month_name)
    if month is None:
        return None
    try:
        return date(int(year_text), month, int(day_text))
    except ValueError:
        return None


def _extract_pre_text(data: bytes | str) -> str:
    text = data.decode("utf-8") if isinstance(data, (bytes, bytearray)) else data
    match = re.search(r"<pre[^>]*>(.*?)</pre>", text, re.IGNORECASE | re.DOTALL)
    if match:
        return html.unescape(match.group(1))
    return text


def parse_g17_release_dates(data: bytes | str) -> ReleaseDatesTable:
    """Parse the historical release-dates ``<pre>`` table (offline).

    Accepts either the raw ``<pre>`` block text or the full HTML page. Each row
    is ``Month YYYY   value`` where value is one release date, ``NA``, or two
    release dates joined by ``and``. ``NA`` and dual-date rows are preserved
    with explicit statuses instead of being dropped.
    """
    text = _extract_pre_text(data).lstrip("\ufeff")
    entries: dict[tuple[int, int], ReleaseDateEntry] = {}
    issues: list[G17Issue] = []

    for line_number, raw_line in enumerate(text.splitlines(), 1):
        line = raw_line.strip()
        if not line:
            continue
        match = _RELEASE_MONTH_LINE.fullmatch(line)
        if not match:
            issues.append(
                G17Issue(line_number, "invalid_release_month_line", f"unparsed release-dates line: {line!r}")
            )
            continue
        month_name, year_text, value_text = match.groups()
        month = MONTHS.get(month_name)
        if month is None:
            issues.append(
                G17Issue(line_number, "invalid_release_month", f"unknown month name {month_name!r}: {line!r}")
            )
            continue
        year = int(year_text)
        if not 1900 <= year <= 2100:
            issues.append(
                G17Issue(line_number, "invalid_release_month", f"year {year} outside 1900..2100: {line!r}")
            )
            continue
        key = (year, month)
        if key in entries:
            issues.append(
                G17Issue(
                    line_number,
                    "duplicate_release_month",
                    f"duplicate release month {year:04d}-{month:02d}; first seen at line {entries[key].line_number}",
                )
            )
            continue

        value = value_text.strip()
        if value.upper() == "NA":
            entry = ReleaseDateEntry(year, month, line, "missing", (), line_number)
        else:
            if " and " in value:
                tokens = [part.strip() for part in value.split(" and ")]
                parsed_dates = (
                    [_parse_release_date_token(part) for part in tokens]
                    if len(tokens) == 2
                    else []
                )
                if len(parsed_dates) == 2 and all(parsed_dates):
                    dated = tuple(d for d in parsed_dates if d is not None)
                    if any((item.year, item.month) != key for item in dated):
                        issues.append(G17Issue(line_number, "release_date_month_mismatch", f"candidate date(s) must fall in release month {year:04d}-{month:02d}: {line!r}"))
                        entry = ReleaseDateEntry(year, month, line, "invalid", dated, line_number)
                    else:
                        entry = ReleaseDateEntry(year, month, line, "multiple", dated, line_number)
                else:
                    issues.append(
                        G17Issue(line_number, "invalid_release_date", f"unparseable dual release date: {line!r}")
                    )
                    entry = ReleaseDateEntry(year, month, line, "invalid", (), line_number)
            else:
                parsed = _parse_release_date_token(value)
                if parsed is None:
                    issues.append(
                        G17Issue(line_number, "invalid_release_date", f"unparseable release date: {line!r}")
                    )
                    entry = ReleaseDateEntry(year, month, line, "invalid", (), line_number)
                else:
                    if (parsed.year, parsed.month) != key:
                        issues.append(G17Issue(line_number, "release_date_month_mismatch", f"candidate date must fall in release month {year:04d}-{month:02d}: {line!r}"))
                        entry = ReleaseDateEntry(year, month, line, "invalid", (parsed,), line_number)
                    else:
                        entry = ReleaseDateEntry(year, month, line, "single", (parsed,), line_number)
        entries[key] = entry

    return ReleaseDatesTable(entries=entries, issues=tuple(issues))


def _shift_month(year: int, month: int, offset: int) -> tuple[int, int]:
    index = year * 12 + (month - 1) + offset
    return index // 12, index % 12 + 1


def release_month_for(stage: str, observation_year: int, observation_month: int) -> tuple[int, int]:
    """Return (release_year, release_month) for an observation and stage.

    Validates stage, year and observation month (1..12) strictly.
    """
    if stage not in STAGE_RELEASE_MONTH_OFFSET:
        raise ValueError(f"unknown stage {stage!r}; expected one of {STAGES}")
    if not 1900 <= observation_year <= 2100:
        raise ValueError(f"observation year {observation_year} outside 1900..2100")
    if not 1 <= observation_month <= 12:
        raise ValueError(f"observation month {observation_month} outside 1..12")
    return _shift_month(
        observation_year, observation_month, STAGE_RELEASE_MONTH_OFFSET[stage]
    )


def classify_release_type(release_date: date, annual_revision_dates: Iterable[date] = ()) -> str:
    """Classify a release date as ``regular``, ``annual`` or ``unknown``.

    ``annual`` requires the date to be explicitly listed as an annual revision
    date (from an official schedule snapshot); an unlisted date is ``regular``
    only when it comes from a verified single-date release table row. This
    helper itself cannot know whether the date is evidenced, so callers must
    keep source evidence alongside the result.
    """
    if release_date is None:
        return "unknown"
    if release_date in set(annual_revision_dates):
        return "annual"
    return "regular"


@dataclass(frozen=True)
class StageMapping:
    """Mapping of one (observation month, stage) to a G.17 release event."""

    stage: str
    observation_year: int
    observation_month: int
    release_year: int | None
    release_month: int | None
    status: str  # mapped_single_date, release_month_missing, release_month_multiple_dates, release_month_invalid, release_month_not_in_table
    revision_type: str  # regular, annual, unknown
    release_date: date | None
    candidate_release_dates: tuple[date, ...]
    annual_revision_in_window: bool
    mapping_basis: str

    @property
    def observation_month_label(self) -> str:
        return f"{self.observation_year:04d}-{self.observation_month:02d}"

    @property
    def release_month_label(self) -> str | None:
        if self.release_year is None or self.release_month is None:
            return None
        return f"{self.release_year:04d}-{self.release_month:02d}"


def map_stage_to_release(
    stage: str,
    observation_year: int,
    observation_month: int,
    release_dates: ReleaseDatesTable,
    annual_revision_dates: Iterable[date] = (),
    *,
    suffix: str,
) -> StageMapping:
    """Map a monthly observation and stage to a release month/date (offline).

    The suffix is mandatory. ``qpct*`` quarterly suffixes are not mapped until
    an official quarterly release mapping is evidenced. For monthly suffixes,
    ``release_month = observation_month + (stage_index + 1)``. Missing (``NA``),
    dual-date and unlisted release months never produce a release date; they
    are returned with status ``release_month_*`` and ``revision_type``
    ``unknown`` so downstream strict-PIT checks fail closed.

    ``annual_revision_in_window`` is true when an explicit annual revision date
    lies after the start of the observation month and on or before the mapped
    release date; the current mutable file may then contain values affected by
    that annual revision and must not be treated as a contemporaneous snapshot.
    """
    if suffix not in PERIODS_PER_YEAR:
        raise ValueError(f"unknown G.17 suffix {suffix!r}")
    # Validate stage/year/month even when quarterly mapping is unsupported.
    release_year, release_month = release_month_for(
        stage, observation_year, observation_month
    )
    if suffix in QUARTERLY_SUFFIXES:
        return StageMapping(
            stage=stage, observation_year=observation_year,
            observation_month=observation_month, release_year=None,
            release_month=None, status="quarterly_mapping_unsupported",
            revision_type="unknown", release_date=None,
            candidate_release_dates=(), annual_revision_in_window=False,
            mapping_basis=f"quarterly suffix {suffix} has no verified release mapping",
        )
    annual_dates = tuple(sorted(set(annual_revision_dates)))
    annual_set = set(annual_dates)
    basis = (
        f"release_month = observation_month + {STAGE_RELEASE_MONTH_OFFSET[stage]} "
        f"(stage {stage})"
    )
    entry = release_dates.entry(release_year, release_month)
    if entry is None:
        return StageMapping(
            stage=stage,
            observation_year=observation_year,
            observation_month=observation_month,
            release_year=release_year,
            release_month=release_month,
            status="release_month_not_in_table",
            revision_type="unknown",
            release_date=None,
            candidate_release_dates=(),
            annual_revision_in_window=False,
            mapping_basis=basis,
        )
    if entry.status == "single":
        single = entry.dates[0]
        revision_type = "annual" if single in annual_set else "regular"
        observation_month_start = date(observation_year, observation_month, 1)
        in_window = any(
            observation_month_start < annual_date <= single for annual_date in annual_dates
        )
        return StageMapping(
            stage=stage,
            observation_year=observation_year,
            observation_month=observation_month,
            release_year=release_year,
            release_month=release_month,
            status="mapped_single_date",
            revision_type=revision_type,
            release_date=single,
            candidate_release_dates=(single,),
            annual_revision_in_window=in_window,
            mapping_basis=basis,
        )
    status = {
        "missing": "release_month_missing",
        "multiple": "release_month_multiple_dates",
        "invalid": "release_month_invalid",
    }.get(entry.status, "release_month_invalid")
    return StageMapping(
        stage=stage,
        observation_year=observation_year,
        observation_month=observation_month,
        release_year=release_year,
        release_month=release_month,
        status=status,
        revision_type="unknown",
        release_date=None,
        candidate_release_dates=entry.dates,
        annual_revision_in_window=False,
        mapping_basis=basis,
    )


@dataclass(frozen=True)
class ReleaseEvent:
    """A dated G.17 release event with an explicit revision type."""

    release_date: date
    revision_type: str  # regular, annual
    source: str  # primary source for backward-compatible display
    sources: tuple[str, ...] = ()
    release_month: str | None = None


def build_release_events(
    release_dates: ReleaseDatesTable,
    annual_revision_dates: Iterable[date] = (),
) -> tuple[ReleaseEvent, ...]:
    """Combine single-date release rows and annual revision dates into events.

    An annual revision date is always typed ``annual`` even if a release-dates
    row shares the date; it is never folded into the regular monthly sequence.
    Rows with missing/dual/invalid dates produce no event here.
    """
    annual_dates = sorted(set(annual_revision_dates))
    annual_set = set(annual_dates)
    events: dict[date, ReleaseEvent] = {}
    for entry in release_dates.entries.values():
        if entry.status != "single":
            continue
        single = entry.dates[0]
        events[single] = ReleaseEvent(
            release_date=single,
            revision_type="annual" if single in annual_set else "regular",
            source="release_dates_table",
            sources=("release_dates_table", "annual_revision_schedule") if single in annual_set else ("release_dates_table",),
            release_month=entry.release_month_label,
        )
    for annual_date in annual_dates:
        if annual_date not in events:
            events[annual_date] = ReleaseEvent(
                release_date=annual_date,
                revision_type="annual",
                source="annual_revision_schedule",
                sources=("annual_revision_schedule",),
                release_month=None,
            )
    return tuple(
        sorted(events.values(), key=lambda event: (event.release_date, event.revision_type, event.source))
    )


def sha256_bytes(data: bytes) -> str:
    """Return the lowercase SHA-256 hex digest used to bind an evidence snapshot."""
    return hashlib.sha256(data).hexdigest()
