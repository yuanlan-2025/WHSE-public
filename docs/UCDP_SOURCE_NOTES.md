# UCDP source notes (checked 2026-12-14)

## Why UCDP is the first integration

The UCDP download center says its datasets are free of charge under CC BY 4.0, subject to attribution. The UCDP Candidate Events Dataset is based on GED and has monthly releases with no more than a month of global lag. Historical monthly Candidate release versions are listed in the UCDP archive, which is useful for vintage-aware research. The standard GED is a final annual dataset and must not be treated as if it had been known contemporaneously.

Official sources:

- Dataset downloads and license: https://ucdp.uu.se/downloads/
- API documentation and authentication: https://ucdp.uu.se/apidocs/
- Historical versions: https://ucdp.uu.se/downloads/olddw.html
- GED 25.1 codebook: https://ucdp.uu.se/downloads/ged/ged251.pdf

## Public CSV acquisition (preferred)

The public download center lists Candidate Events version 26.0.10 and historical monthly releases. Direct CSV download is available without an API token. WHSE's `fetch-ucdp-csv` command restricts downloads to HTTPS on `ucdp.uu.se`, validates the expected event columns, archives the raw CSV unchanged, and writes a manifest with a SHA-256 digest.

Example current archive URL (re-check before use):
https://ucdp.uu.se/downloads/candidateged/GEDEvent_v26_01_26_10.csv

The downloader does not infer the release timestamp from the version label or retrieval time.

## API access

- API is free, but authenticated access requires an access token requested from the API maintainer. The documentation asks for a short description of research/intended use.
- Token is sent in the `x-ucdp-access-token` HTTP header.
- API calls must pin a dataset version; the documentation says versioned calls return the same data at that version.
- Pagination uses `pagesize` and `page`; the response provides `TotalCount`, `TotalPages` and `Result`.
- Documented limit: 5,000 requests/day; errors count toward the limit.
- Current docs list Candidate monthly version `26.0.10` and quarterly version `26.01.26.09` (checked 2026-12-14). Re-check available versions before every acquisition; do not hardcode “latest”.

## Critical point-in-time caveat

A dataset version is immutable, but an event row's `date_end` is not its public availability timestamp. A monthly release's exact public release timestamp must be sourced independently and recorded. WHSE therefore requires the operator to supply a timezone-aware `published_at` value before producing a monthly as-of panel. If only a release month is known, do not fabricate a day/time: retain the raw snapshot and classify the resulting backtest as pseudo-real-time or delayed-vintage, not strict real-time.

## WHSE normalization choices

- Count event rows by `date_end` month (not fatality totals).
- Create separate country and first-level administrative series from `country_id` and `adm_1`.
- Admin1 identifiers are namespaced by country ID to avoid same-name collisions.
- Use source version as `source_id`; retain raw response bytes via JSON snapshot and SHA-256.
- Do not mix annual final GED and monthly Candidate releases in a single series without explicit source/version and revision controls.
- Do not use Candidate Events as a complete census of all violent events: its coding and eligibility differ from final GED and may revise over time.

## Adapter limitations

The API adapter fetches version-pinned API pages and writes an immutable snapshot. The public CSV adapter performs the same archival role without authentication. It does not independently verify the publication timestamp, resolve country/admin boundary changes, infer missing event rows, or prove the Candidate series is equivalent to final GED. The API token is never included in the output snapshot. Keep it in a secret manager or process environment.

## Archived Candidate v26.0.10: first live structural audit

WHSE archived the official global monthly Candidate CSV for October 2026:
`data/raw/ucdp_candidate/GEDEvent_v26_0_10.csv`.

The source file contains 2,418 rows and 1,963,135 bytes. Its SHA-256 is
`4f985429c1c16cc06e9246f61a3c3e2950b6a5549c59d93813cd6b8723fbc7e0`.
The manifest records retrieval at `2026-12-15T03:49:30.410147+00:00`, but
`published_at` remains null because the exact public release timestamp has
not been independently verified.

A live structural audit found:
- 2,418/2,418 rows have parseable `date_end` values.
- No missing country identifiers, missing event IDs, or duplicate event IDs.
- 48 country IDs and 291 country/admin1 name combinations.
- Event end dates range from 2026-10-01 to 2026-11-06; 2,410 rows fall in
  October 2026 and 8 in November 2026.

Important implementation detail: UCDP CSV `date_end` values are ISO datetime
strings such as `2026-10-06 00:00:00.000`, not necessarily date-only strings.
The normalizer now parses both forms and fails closed on malformed dates or
missing country identifiers instead of silently dropping rows.

The descriptive monthly panel is stored at
`reports/ucdp_candidate/GEDEvent_v26_0_10.monthly_counts.descriptive.csv`.
It deliberately has no `published_at` column and must not be fed into the
strict point-in-time conflict forecasting engine. A forecast-eligible panel
can be generated only after an authoritative, timezone-aware release timestamp
is established and recorded separately from retrieval time.

The quality report is
`reports/ucdp_candidate/GEDEvent_v26_0_10.quality.json`. These diagnostics
establish file integrity and structural consistency only; they do not verify
the substantive truth of each coded event, completeness of reporting, or
prospective forecasting skill.

## Candidate v1.5 monthly release semantics

The 2026 Candidate Codebook v1.5 states that data are extracted from UCDP systems
on the 20th of each month. This is an extraction schedule, **not independently
verified public posting time**; WHSE must not silently convert it into
`published_at`. The codebook also states that a monthly release includes events
whose `date_start` or `date_end` falls within the exported month. One event can
therefore appear in more than one monthly release when its probable date range
crosses month boundaries.

The codebook identifies `id` as the persistent event identifier across
versions; `relid` can change when an event is updated. WHSE's version-diff
logic therefore keys events on `id` and treats changes to `relid` as ordinary
field revisions, not as a new event identity.

For every snapshot, preserve three separate concepts:
1. **Release month**: the month named by the version (e.g. 2026-10 for 26.0.10).
2. **Event date range**: `date_start` and `date_end`, including uncertainty
   encoded by `date_prec`.
3. **Public availability timestamp**: exact timezone-aware publication time,
   only when independently verified.

Do not treat the date-end-month descriptive panel as the release-month panel.
WHSE now produces separate descriptive panels for start month, end month and
monthly release month. None is eligible for strict as-of forecasting until a
valid public availability timestamp is established.

Official 2026 Candidate Codebook v1.5:
https://ucdp.uu.se/downloads/candidateged/ucdp-candidate-codebook1.5.pdf

## 2026 monthly release archive and status sensitivity

WHSE has archived the ten global monthly Candidate releases for 2026-01 through
2026-10 (versions 26.0.1–26.0.10). Across those ten separate monthly snapshots
there are 18,034 rows in total; this is a sum of monthly release records, **not**
18,034 unique events, because an event whose date interval crosses month
boundaries may appear in more than one release. The combined release-month
panels contain 3,119 geography-month rows for all Candidate statuses and
1,889 geography-month rows for Clear-only events.

Each version has its own immutable raw CSV, manifest, SHA-256, retrieval time,
and structural quality report. All ten versions passed the date, country,
event-ID, duplicate-ID, raw-hash and row-count checks. The official codebook's endpoint-month check (date_start OR date_end in the
release month) is now recorded separately from interval overlap. Any records
outside that endpoint rule are retained and reported as exceptions for
investigation; they are not silently discarded or relabelled as passing.
Structural checks do not independently prove that each coded event is true
or complete.

Candidate `code_status` must be treated as a target-definition choice. In
version 26.0.10, 1,351 of 2,418 records are `Clear`; the other 1,067 are
various `Check...` categories. WHSE therefore keeps two parallel panels:
`GEDEvent_2026_monthly_release_panel.all_candidate.descriptive.csv` and
`GEDEvent_2026_monthly_release_panel.clear_only.descriptive.csv`.
Forecast definitions must state which population they use; do not silently
switch between them or treat all provisional rows as equally certain.

The monthly release panels are descriptive snapshots. Exact public
publication timestamps remain unverified, so none of these panels is currently
eligible for strict point-in-time backtesting. Retrieval times are not used as
publication times.

## HTTP Last-Modified observations (2026-12-15 probe)

A GitHub-hosted runner sent HTTP HEAD requests to the ten archived CSV URLs.
All ten returned HTTP 200 and an origin `Last-Modified` header. The observed
values were:

| Version | HTTP Last-Modified (UTC) |
|---|---|
| 26.0.1 | 2026-02-20 21:24:53 |
| 26.0.2 | 2026-03-20 19:48:36 |
| 26.0.3 | 2026-04-20 19:19:46 |
| 26.0.4 | 2026-05-20 21:54:49 |
| 26.0.5 | 2026-06-20 19:04:26 |
| 26.0.6 | 2026-07-20 17:45:56 |
| 26.0.7 | 2026-08-20 22:26:48 |
| 26.0.8 | 2026-09-20 20:44:14 |
| 26.0.9 | 2026-10-20 20:37:37 |
| 26.0.10 | 2026-11-21 00:32:40 |

The download-center HTML page returned `Last-Modified: 2026-11-21 00:40:30 GMT`.
The file and page timestamps are close for version 26.0.10, and the monthly
CSV timestamps align with the codebook's stated 20th-of-month extraction
schedule.

These are useful server-side observations, but HTTP `Last-Modified` is not,
by itself, authoritative proof of when the file first became publicly
downloadable. WHSE therefore stores the probe separately in
`reports/ucdp_candidate/http_metadata_2026-12-15.json` and leaves every
manifest's `published_at` null. A future evaluation may run a separately
labelled `http_last_modified_proxy` sensitivity track, but must not mix it
with strict real-time results unless UCDP confirms the public availability
semantics of this header.

## Quarterly cumulative vintages and matched-scope revision audit

In addition to the ten monthly slices, WHSE archived three official 2026
quarterly cumulative releases: 26.01.26.03 (4,849 rows),
26.01.26.06 (10,051 rows), and 26.01.26.09 (16,633 rows). Each has an
immutable raw CSV, SHA-256 manifest, retrieval time and HTTP Last-Modified
observation. The latter is still not treated as verified public availability.

The quarterly releases make a more defensible revision comparison possible.
WHSE compared 26.01.26.03 with 26.01.26.09 using a union-defined Q1 scope:
an event is in scope if either its start or end date falls in January–March
2026 in either snapshot. This prevents date changes from silently turning a
scope shift into an addition/removal.

Results for 5,596 event IDs in that union-defined scope:
- 1,666 unchanged;
- 2,790 retained but with one or more field changes;
- 393 present in the Q1 release but absent from the Q3 release;
- 747 absent from the Q1 release but present in the Q3 release.

Among changed fields, the largest groups were conflict/actor taxonomy (2,212
events affected), source metadata (773), date/precision fields (390),
coding status (261), geography (168), and fatality estimates (116). These
are field-change occurrence counts, not counts of true/false events or
independent factual corrections. The largest individual changed field was
`conflict_dset_id` (2,189 occurrences), followed by source article/office/
headline fields.

Artifacts:
- `data/raw/ucdp_candidate_quarterly/` — quarterly CSVs and manifests;
- `reports/ucdp_candidate_quarterly/q1_scope_revision_summary.json` — summary;
- `reports/ucdp_candidate_quarterly/q1_scope_revision_event_diffs.csv` — event-level classification and changed-field list;
- `reports/ucdp_candidate_quarterly/q1_scope_revision_audit.json` — initial raw comparison.

This is the first empirical estimate of Candidate dataset revision intensity
in WHSE. It is not a strict real-time forecast backtest, and it does not
establish event truth or completeness. Public posting timestamps still need
independent verification.

## Monthly endpoint-rule exceptions

The official codebook's release rule is that an event has either
`date_start` OR `date_end` in the release month. The ten monthly files contain
seven endpoint-rule exceptions across five versions: 26.0.2 (1), 26.0.3 (2),
26.0.4 (2), 26.0.5 (1), and 26.0.9 (1). All seven are retained and listed in
their version quality reports. These may reflect later edits to event date
ranges or other source-scope behavior; they are not silently dropped and
should be investigated against the quarterly snapshots.


### Cross-vintage follow-up (2026-12-15)

A reproducible follow-up audit traced all seven endpoint-rule exception IDs through
all 13 archived monthly and quarterly snapshots. Six retained exactly the same
`date_start` and `date_end` values in every later snapshot where they appeared.
One event (ID `624231`, first observed in monthly version `26.0.4`) had its
`date_end` revised from 2026-05-05 to 2026-05-31 in `26.0.5`, then to
2026-06-30 in `26.0.6` and 2026-07-31 in `26.0.7` / quarterly `26.01.26.09`.
The original April-release record had start 2026-03-02 and end 2026-05-05, so
neither endpoint was in April. This demonstrates a later date-field revision
for one exception, but does not explain why the original record was included.
For the other six, date fields were stable across observed follow-up vintages;
that persistence also does not explain the inclusion rule.

The audit intentionally checks persistent event IDs across both monthly and
quarterly files. Missing IDs in subsequent monthly files are not treated as
deletions because monthly files are month-specific slices, not cumulative
snapshots. The quarterly files provide the cumulative follow-up where present.

Artifacts:
- `tools/audit_ucdp_monthly_endpoint_exceptions.py` — reproducible audit script;
- `reports/ucdp_candidate/monthly_endpoint_exception_revision_audit.json` — summary;
- `reports/ucdp_candidate/monthly_endpoint_exception_revision_audit.csv` — event-level follow-up evidence;

The result supports a narrow conclusion: at least one exception later underwent
date revision, while six retained stable date fields in the observed follow-up
snapshots. None of this changes the strict point-in-time restriction: exact
public availability timestamps remain unverified.
