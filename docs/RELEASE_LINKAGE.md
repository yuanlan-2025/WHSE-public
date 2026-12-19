# BLS RSS to ALFRED release linkage

WHSE links each BLS CPI and Employment Situation RSS item to the ALFRED observation month explicitly named in the feed title. The join is by the literal month named in the BLS title and the reference year resolved from the BLS archive URL release date. For example, a January release explicitly titled “in December” maps to December of the preceding year. If the title month is ambiguous or the archive date is absent/invalid, the reference period remains unresolved. The event date is never used as a proxy for data availability.

For each linked series/event, the report retains:
- BLS RSS item ID, title, reference month, and feed timestamp;
- WHSE's earliest verified archive observation timestamp for that feed item;
- ALFRED first and latest vintage dates and values for the matching observation month;
- whether the feed timestamp's calendar date equals any archived ALFRED vintage date and, separately, the first archived ALFRED vintage date;
- the FRED snapshot paths, retrieval timestamps, row counts, and SHA-256 verification results.

The loader verifies every referenced raw FRED snapshot against both the index entry and the per-series manifest before using its rows. It combines full output_type=2 archives with incremental output_type=3 archives. Conflicting values for the same series, observation month, and ALFRED vintage date fail closed.

## Interpretation limits

This is an auditable month/vintage association, not proof of first-public availability. BLS RSS timestamps describe feed metadata. ALFRED vintage dates are day-granular inclusive availability boundaries. Neither establishes the exact intraday time at which the underlying observation endpoint first became accessible. The report therefore keeps `published_at` and `actual_available_at` null and marks every linked row ineligible for strict PIT use.

## Run

```bash
python tools/parse_release_calendars.py --snapshot-dir data/raw/official_release_calendars/<snapshot>/<run>
python tools/link_bls_releases_to_alfred.py \
  --feed-events reports/official_release_calendars/scheduled_release_events_<stamp>.jsonl \
  --fred-root <alfred-archive-root>
```

The scheduled release-calendar workflow runs the linkage after parsing and archives the resulting JSON report with the source snapshots. The report is descriptive provenance, not a forecast score or a claim of predictive skill.


## Federal funds rate source distinction

The monthly FRED series `FEDFUNDS` must not be mapped to the FOMC statement archive. FOMC statements communicate policy decisions; they are not the recurring publication schedule for the effective federal funds rate observations.

The underlying daily effective-rate series is `DFF`, published in the Federal Reserve Board's H.15 Selected Interest Rates release. The Board states that H.15 is posted at 4:15 p.m. Eastern on business days, except holidays or Board closures. WHSE records the H.15/statistical-calendar source mapping against daily `DFF` only. The monthly `FEDFUNDS` series is an aggregation over daily rates; its month-completion, aggregation, and first-publication timing remain unresolved and must not inherit a single daily H.15 timestamp. Neither the H.15 scheduled time nor its page publication alone proves FRED endpoint availability.


## Structured FOMC archive events

The archived year-specific FOMC press-release page is parsed into separate date-only event classes: policy statements, economic projections, meeting minutes, policy-strategy notices, implementation notes, and other press releases. The date is taken from the official archive link identifier, not treated as an exact publication timestamp. These archive-derived events retain `published_at` and `actual_available_at` as null, use `time_precision=date`, and are not automatically linked to a macro observation series. A meeting date, statement date, minutes date, and effective data availability date are distinct facts.


## Historical calendar point-in-time knowability

Each parsed official calendar event now carries `first_observed_by_whse_at`: the earliest retrieval timestamp among archived WHSE snapshots whose raw source bytes verify against both the snapshot index and source manifest. This is calculated for BLS master calendar, BLS CPI and Employment schedules, their RSS feeds, BEA, Federal Reserve G.17, and FOMC archive events. For HTML events without publisher event IDs, identity is based only on explicit event attributes, not snapshot hashes or retrieval timestamps.

Strict historical use must call `assess_calendar_event_knowability(event, cutoff_at)`. An event is knowable only when its first verified WHSE observation is present and no later than the cutoff. The current snapshot's `snapshot_observed_at`, scheduled date, archive date, and RSS `feed_published_at` cannot retroactively establish that WHSE knew the event earlier. Missing first-observation evidence fails closed.

## Probe request timing

For a positive FRED endpoint observation to qualify as post-publication, the HTTP request itself must have started at or after the explicit official BLS embargo timestamp. A request started before publication but completed afterwards is not post-publication evidence. When a prior definitive negative FRED response also started after publication, it supplies a tighter lower bound. If no such negative exists, the positive response still establishes an upper bound for PIT cutoffs after its response time, but no lower bound is claimed. This avoids treating response latency as evidence of when the endpoint was queried.


The helper `visible_calendar_events(events, cutoff_at)` applies this gate to an event collection and returns both the as-of event list and an exclusion report grouped by reason. This is the required entry point for constructing historical event calendars; callers should not filter by scheduled date alone.
