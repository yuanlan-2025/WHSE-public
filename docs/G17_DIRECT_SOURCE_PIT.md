# G.17 direct-source evidence collection specification (H2)

Status: specification for collecting and evidencing the Federal Reserve Board's
G.17 Industrial Production and Capacity Utilization release directly from
`federalreserve.gov`. This change implements only the offline parsing and
mapping prototype (`whse/g17_direct.py`, `tests/test_g17_direct.py`). It does
not implement a network collector and does not mark any observation strict-PIT
eligible.

Related documents: `docs/G17_SOURCE_NOTES.md`, `docs/DATA_POLICY.md`,
`THIRD_PARTY_DATA.md`, `docs/UPSTREAM_LICENSES.md`.

## 1. Scope and boundaries

- Source: Board of Governors of the Federal Reserve System G.17 release pages
  and Board-hosted files under `https://www.federalreserve.gov/releases/g17/`.
- Never use FRED or ALFRED, and never use the Data Download Program (DDP) API,
  as an acquisition route or fallback. Never redistribute FRASER files (the
  1990-04 to 1997-11 historical PDFs hosted by the St. Louis Fed); their terms
  remain UNKNOWN and outside this path.
- Rights: Board-origin G.17 material is treated as public domain with Board
  attribution under the Board's disclaimer, subject to its stated exceptions
  (third-party marked photos/graphics/materials, Board seals and logos). Code
  licensing (MIT) does not license data; data rights stay separate.
- A scheduled release date or stated posting time is release metadata, not
  proof that the endpoint was first available at that moment.
- `revh_sa.txt` is a mutable current file, not an immutable historical
  snapshot. Its SHA-256 binds only the bytes retrieved at that moment.

## 2. Source endpoints and URL policy

| `source_id` | URL | Role |
|---|---|---|
| `g17_landing` | `https://www.federalreserve.gov/releases/g17/` | Schedule text ("9:15 a.m." / "noon"), annual-revision marker, archive and retirement notices |
| `g17_release_dates` | `https://www.federalreserve.gov/releases/g17/release_dates.htm` | Historical release-dates `<pre>` table indexed by **release month** |
| `g17_revhist` | `https://www.federalreserve.gov/releases/g17/revhist.htm` | Official format and stage documentation |
| `g17_revh_sa` | `https://www.federalreserve.gov/releases/g17/ipdisk/revh_sa.txt` | Current revision-history file; observed redirect to `https://www.federalreserve.gov/releases/g17/Current/ipdisk/revh_sa.txt` |
| `g17_release_page` | `https://www.federalreserve.gov/releases/g17/YYYYMMDD/` (date-specific) or `/Current/` | Dated release page/files for a specific release (HTML/PDF/ASCII) |
| `g17_disclaimer` | `https://www.federalreserve.gov/disclaimer.htm` | Rights reference |

Normative rules for the collector:

1. Scheme must be `https`; port must be absent or `443`; no userinfo, query, or
   fragment; host must be exactly `www.federalreserve.gov`; path must start
   with `/releases/g17/`.
2. Follow redirects manually (do not rely on an automatic client). Record every
   hop (`url`, `status`, `location`). Validate scheme/host/port/path on **every
   hop and on the final URL**, not only on the requested URL. A redirect to
   any other host (including `fred.stlouisfed.org` or `fraser.stlouisfed.org`)
   fails closed. Limit redirect chains (at most 5 hops).
3. Accept only HTTP `200` for an artifact. `404`/`410`/other status marks that
   source unavailable for the run; do not substitute another provider.
4. Retire/notice handling: the G.17 landing page states that the DDP "Build
   Your Package" function was retired, that the preformatted data package will
   be retired on **2027-03-31**, and that the DDP page will be removed on
   **2027-07-01**. Each endpoint configuration records `review_after` and
   `retire_after` dates and a monitoring note; the collector must capture the
   landing-page notice text in the bundle. Only other Board direct endpoints
   on `www.federalreserve.gov` may be a fallback, and only after a separate
   review. Never automatically fall back to FRED or FRASER.
5. A changed page structure (missing release-date table, missing schedule text,
   or a 404/410) marks the source `unavailable` / `changed` and blocks strict
   PIT decisions; it is not silently repaired from another source.

## 3. Evidence bundle contract

A collection run writes one immutable bundle with a manifest. Draft schema id:
`whse.g17_direct.evidence_bundle.v1`.

### 3.1 Bundle-level fields

- `bundle_schema`, `bundle_id`, `collector_name`, `collector_version`
- `run_started_at_utc`, `run_completed_at_utc`: ISO-8601 with `Z`, from the
  actual system clock at execution time; values are recorded when the run
  occurs and are **never backfilled** afterwards
- `artifacts`: list of artifact records (below)
- `annual_revisions`: list of explicit annual-revision events (section 5)
- `observations`: derived values with provenance references (section 4)
- `rights`: Board disclaimer URL, artifact SHA-256, quoted notice text, and
  exclusion flags (third-party material, seals/logos, FRASER)
- `issues`: parse/validation issues; any issue on a source makes dependent
  observations non-eligible

### 3.2 Artifact record (one per fetched file/page)

- `source_id`, `requested_url`, `final_url`, `redirect_chain`
  (`[{"url", "status", "location"}]`), `http_status`
- `response_headers`: preserve the response header block; at minimum `Date`,
  `Last-Modified`, `Content-Type`, `Content-Length`, `ETag` when present
- `raw_bytes_path`: path to the saved exact bytes; `byte_length`; `sha256`
  (lowercase hex of the raw bytes); `content_type`
- `retrieved_at_utc`: actual UTC time of retrieval from the system clock (not
  a value copied from the server `Date` header, which is stored separately as
  `response_headers["Date"]`)
- `request_method`: `GET`
- Artifacts required for a strict decision: `g17_release_dates`,
  `g17_revh_sa`, `g17_landing` (for time text and annual-revision schedule),
  and the relevant `g17_release_page` when claiming first availability. Each
  artifact's raw bytes must be kept; re-hashing them must reproduce `sha256`.

### 3.3 Observations and provenance

Each derived observation records:

- `code` (`stage.industry.suffix`), `stage`, `industry`, `suffix`
- `period` (`YYYY-MM` for monthly suffixes; `YYYY-Qn` for `qpct*`)
- `value` (exact `Decimal` parsed from the 4-decimal source token; missing
  `na` values produce no observation; no binary-float conversion)
- `source_artifact_sha256` (the `revh_sa` snapshot), `line_number`,
  `column_range`, `raw_line_sha256` (hash of the exact raw line bytes)
- `mapping`: `observation_month`, `release_month`, `release_date`,
  `mapping_status`, `mapping_basis`, `revision_type` (`regular` | `annual` |
  `unknown`), `annual_revision_in_window`
- `release_dates_artifact_sha256` and `landing_artifact_sha256` where used

### 3.4 Time evidence

Release-time evidence is stored separately from retrieval time:

- `published_local_time`: the page's literal text, e.g. `"9:15 a.m."` or
  `"noon"`
- `published_timezone`: `null` unless an official Board source explicitly
  establishes the time zone for G.17 release times
- `published_at_utc`: `null` whenever `published_timezone` is not established
  or `published_local_time` is date-only
- `time_basis`: e.g. `release_date_only`,
  `official_page_time_text_without_timezone_evidence`,
  `official_page_time_text_with_timezone_evidence`
- `timezone_evidence`: `{url, quote, artifact_sha256}` or `null`

The reviewed G.17 landing page states the times as "9:15 a.m." and "noon" but
does not state a time zone. A time must not be converted to UTC (or to a
fixed `-05:00`/`-04:00` offset) without explicit official timezone evidence.

## 4. Strict PIT decision contract (fail-closed; implemented in H3)

The future `assess_g17_direct_source_pit` returns `UNKNOWN`, `INELIGIBLE`, or
`ELIGIBLE` only when **all** of the following hold; any missing or unverified
item yields `UNKNOWN` or `INELIGIBLE`, never `ELIGIBLE`:

1. The artifact is a Board direct URL passing section 2 policy (including
   every redirect hop and the final URL), with HTTP 200 and saved raw bytes
   whose SHA-256 matches the bundle.
2. The current `revh_sa` snapshot parses via `parse_revh_sa` with zero issues,
   and the observation exists at that exact code/year/period.
3. The `g17_release_dates` snapshot is present and hash-verified; the mapping
   status is `mapped_single_date` (not missing/`NA`, not dual-date, not
   outside the table); `release_month = observation_month + stage offset`
   (offset 1 for `init` through 7 for `rev6`).
4. `revision_type` is `regular`. An annual revision date is never treated as
   an ordinary monthly release. If `annual_revision_in_window` is true, the
   current mutable file alone is not acceptable evidence; a contemporaneous
   vintage snapshot is required.
5. Release-time evidence is explicit enough for the claim: a unique official
   release date, `published_local_time` text, `published_timezone`, and
   `published_at_utc` all present with `timezone_evidence` citing an official
   snapshot. Otherwise the result is `UNKNOWN`.
6. The cutoff satisfies `published_at_utc <= cutoff_utc` and the evidence
   snapshot was retrieved (actual `retrieved_at_utc`) at or after the release
   and no later than the cutoff. A snapshot fetched later cannot prove what
   was available at an earlier cutoff.
7. The evidence was collected prospectively, or a contemporaneous historical
   snapshot exists. A later retrieval of the current `revh_sa.txt` cannot
   establish an earlier historical cutoff; such reconstruction is labelled
   `reconstructed` and is not strict PIT.
8. The observation is inside the documented data range. The Board's
   `revhist.htm` says index levels begin in January 1972 except the fifth and
   sixth revisions, which begin in 2007. Where the actual file contains
   rev5/rev6 values before 2007 (observed for all four industry groups in the
   reviewed snapshot), those records are flagged and remain `UNKNOWN` pending
   official clarification; they are neither silently accepted nor dropped.

`INELIGIBLE` is used for hard failures, including: non-Board source,
FRASER/FRED-derived data, hash mismatch, value absent from the verified
snapshot, malformed/invalid parsed rows, or an observation before the series
start. `UNKNOWN` is used for missing/unproven evidence: no release-dates
snapshot, `NA` or dual-date rows, unlisted release month, `revision_type`
`unknown`, unproven timezone, backfilled retrieval time, or a retrospective
reconstruction from the current mutable file.

## 5. Annual revision modeling

- Annual revisions are separate release events with `revision_type` `annual`;
  regular monthly releases use `regular`; anything not evidenced is `unknown`.
- The 2026-11-24 annual revision (no regular monthly release that day) is
  added from the landing-page schedule snapshot as its own event. It is never
  mapped as an ordinary rev5/rev6 monthly release. The 2026-11-17 monthly
  release and the 2026-11-24 annual revision are distinct events.
- The landing page states that data referred to in the 2026-11-17 release were
  superseded by the 2026-11-24 annual revision. The collector must snapshot
  that notice together with the schedule; the annual-revision date list must
  carry its own artifact SHA-256 and quoted evidence.
- `whse/g17_direct.py` models this with plain-string revision types
  (`regular`/`annual`/`unknown`), `classify_release_type`,
  `build_release_events`, and `annual_revision_in_window` on each mapping.

## 6. Reuse decision for `release_calendars.parse_g17_html`

`parse_g17_html` was reviewed before deciding whether to reuse it:

- It parses only the near-term schedule paragraph on the G.17 landing page
  (`<strong>YYYY:</strong>` paragraphs with "Month day" tokens). It does not
  parse the historical `release_dates.htm` `<pre>` table at all.
- It cannot represent `NA` release months or dual-date rows (e.g. December
  2025 "03-December-2025 and 23-December-2025"), and it drops row-level raw
  evidence.
- It stamps the scheduled time with `America/New_York` (`ET`) and outputs a
  timezone-aware `scheduled_at`, although the reviewed G.17 page text does not
  state a time zone. That would fabricate timezone evidence required by the
  contract above.

Therefore the historical release-date parser and stage mapper are implemented
independently in `whse/g17_direct.py`. `parse_g17_html` is not used on the G.17
direct evidence path; it remains an existing generic release-calendar helper
for other sources.

## 7. H1 prototype surface (`whse/g17_direct.py`)

- `parse_revh_sa(data)` -> `RevhSaFile`: fixed-width parsing and validation of
  `revh_sa.txt` (stage/industry/suffix codes, year, per-suffix period count,
  exact `Decimal` 4-decimal values or `na`, no interior `na`, no duplicate keys, no truncated
  or trailing-garbage lines, descriptor/header lines skipped). Issues are
  collected fail-closed; malformed rows are not returned.
- `parse_g17_release_dates(data)` -> `ReleaseDatesTable`: parses the
  release-dates `<pre>` table or a full HTML page containing it, preserving
  `single`, `missing` (`NA`), `multiple` (dual date), and `invalid` rows. Each\n  parsed date candidate must match the row's release month; cross-month or\n  cross-year candidates are invalid and retained only for audit.
- `map_stage_to_release(stage, observation_year, observation_month,
  release_dates, annual_revision_dates, *, suffix)` -> `StageMapping`: requires
  an explicit suffix; applies `release_month = observation_month + (stage_index + 1)`
  only to monthly suffixes. Quarterly `qpct*` suffixes return
  `quarterly_mapping_unsupported` until an official quarterly mapping is
  evidenced. It reports
  `mapped_single_date` or a fail-closed status
  (`release_month_missing`, `release_month_multiple_dates`,
  `release_month_invalid`, `release_month_not_in_table`,\n  `quarterly_mapping_unsupported`) with
  `revision_type` `regular`/`annual`/`unknown`.
- `build_release_events(release_dates, annual_revision_dates)` -> dated events
  with `revision_type` and all provenance sources; coincident annual events retain both `release_dates_table` and `annual_revision_schedule` sources.
- `documented_rev5_rev6_start_discrepancies(revh)` -> rev5/rev6 series whose
  first non-missing period precedes the documented 2007 start.
- `sha256_bytes(data)` -> lowercase SHA-256 hex digest for binding snapshots.

## 8. Remaining UNKNOWN items (to resolve in H3/H4 or with the Board)

1. Official timezone for G.17 9:15 a.m. / noon release times (not stated on the
   reviewed G.17 pages).
2. Exact per-release first-availability time; only release dates and stated
   times exist, with no per-release timestamp equivalent to a BLS embargo
   notice.
3. Whether current `rev_k(t)` values equal the values originally published at
   that stage, given later annual revisions and base changes; current file
   alone cannot prove this.
4. The rev5/rev6 pre-2007 values present in the current file despite the
   documented 2007 start.
5. Coverage of the 2025-10/2025-11 `NA` months and the December 2025 dual-date
   row for specific stages.
6. Whether any G.17 page carries unmarked third-party graphics or material.
7. Long-term URL stability after the announced 2027 DDP retirement/removal;
   fallback endpoints must be Board direct and separately reviewed.
