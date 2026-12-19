# Conflict/security domain engine (v0.5.0)

## Scope

The first conflict module is a transparent, standard-library baseline for **monthly event counts**. It is not a replica of ACLED CAST or VIEWS and does not claim predictive skill. Binary escalation/event probabilities remain a separate target family and must be forecast and scored separately.

## Input contract

CSV columns (one observation/revision per row):

`geography_id,parent_id,geography_level,period,event_count,published_at,source_id`

- `period`: calendar month `YYYY-MM`.
- `event_count`: nonnegative integer count, not a media-coverage proxy.
- `published_at`: timezone-aware ISO-8601 publication/availability timestamp.
- `parent_id`: parent geography ID, blank for a root.
- `geography_level`: declared level such as `admin1`, `country`, `global`.
- `source_id`: stable source identifier.

At a cutoff, only rows published by that cutoff are eligible. When multiple eligible revisions exist for one geography/month, the latest publication wins. Missing months are not silently imputed: the geography is skipped for forecasting unless its retained history is contiguous and meets the minimum history requirement.

## Methods included

- `recent_mean`: mean of the most recent N months (default 6).
- `last_value`: persistence baseline.
- `seasonal_naive`: value from 12 months earlier (requires 12 months).
- `pooled_trend`: nonnegative linear-trend extrapolation over the recent window.

These are transparent comparators, not a claim that one is suitable for every conflict series. No Tweedie/negative-binomial model is included yet; those require real, appropriately licensed training data and empirical comparison. Count intervals can be constructed from rolling-origin out-of-sample absolute residuals using `empirical_interval`; in-sample residuals must never be substituted. `bottom_up_reconcile` aggregates child forecasts to parent totals; it is not a MinT reconciliation algorithm.

## CLI

```bash
python -m whse.cli forecast-conflict examples/conflict_demo.csv \
  --cutoff 2025-04-30T23:59:00+00:00 --target-month 2025-05 \
  --method recent_mean --window 6
```

The demo is synthetic and must not be interpreted as real conflict information. Use `--out` to create a new JSON result; existing files are never overwritten.

## Evaluation and safeguards

1. Evaluate each geography at rolling origins; retain the exact data vintage available at each origin where possible.
2. If only final/revised data is available, label the evaluation `final_data_pseudo`, not strict real-time.
3. Compare against recent-mean, persistence and seasonal-naive baselines on identical target months.
4. Report MAE/RMSE for counts, interval coverage/width, and calibration/skill by geography level, region, event subtype and horizon.
5. Keep count and binary-event scorecards separate. A Poisson/negative-binomial conversion to `P(count >= 1)` is allowed only when the distribution and fitted parameters are explicit and validated.
6. Track source coverage, missingness, reporting delay, revisions, geographic boundary changes and event-definition changes. A low count can mean low violence or low reporting.
7. Never treat GDELT article volume as verified event counts. ACLED data access and downstream use remain subject to ACLED's terms; the public CAST code license does not grant rights to ACLED data.

## Current limitations

No licensed conflict event dataset, API credentials, source-vintage archive, or historical benchmark is bundled. Therefore this release can validate schemas and execute methods, but cannot produce a defensible real-world conflict forecast or establish accuracy. The module is intentionally conservative: insufficient or discontinuous history yields no forecast rather than fabricated values.

## UCDP API adapter

UCDP is the preferred first data source for a legally usable prototype: its current download center states that datasets are free under CC BY 4.0 with attribution, and its Candidate Events dataset is issued monthly with a stated lag of no more than one month globally. The UCDP API is version-pinned and requires an access token issued by the API maintainer. See `docs/UCDP_SOURCE_NOTES.md` for operational details and citations.

Set `UCDP_API_TOKEN` in the process environment; do not paste it into chat, commit it, or place it in a config file. Example:

```bash
export UCDP_API_TOKEN="..."
python -m whse.cli fetch-ucdp --resource gedevents --version 26.0.10 \
  --snapshot-out data/raw/ucdp_candidate_<version>.json \
  --monthly-csv data/processed/ucdp_candidate_<version>_monthly.csv \
  --published-at 2026-11-15T00:00:00+00:00
```

The release timestamp above is an illustration only: replace it with the verified official publication timestamp for the exact release. The adapter deliberately requires `--published-at` before it will create a point-in-time monthly panel; it will not substitute retrieval time. If the exact release time cannot be verified, the snapshot can still be preserved, but the derived panel must not be treated as strict real-time data. The API token is required even though the dataset itself is open under CC BY 4.0. API limits and access are governed by UCDP's current documentation.

The adapter stores the full version-pinned API response and a content hash, then aggregates events by `date_end` to country and first-level administrative geography. This is an operational event-count definition for the WHSE prototype, not an official UCDP monthly statistic. The `date_end` choice means an event spanning multiple days is assigned to its end month. The event taxonomy and source coverage must be recorded in each release's manifest.

## v0.6 evaluation and occurrence probability

`evaluate-conflict` performs one-step rolling-origin evaluation independently for each geography. It reports:
- Count MAE, RMSE and mean Poisson deviance.
- Brier score, log loss and observed base rate for the binary target `event_count > 0`.
- Every origin-level prediction and outcome, so aggregate metrics can be audited.

The occurrence probability is derived from the count forecast. The default negative-binomial option estimates overdispersion by the method of moments using training history only; Poisson is a comparison option. This is **not** a separately trained escalation model and does not represent conflict onset/escalation semantics beyond at least one coded event in the geography-month. A distinct onset/escalation model requires a separately defined target, geography, at-risk population and resolution protocol.

Example:

```bash
python -m whse.cli evaluate-conflict examples/conflict_demo.csv \
  --method recent_mean --min-train 12 --distribution negative_binomial
```

The demo is synthetic and too small for scientific conclusions. Use multiple frozen historical vintages, compare all candidate methods on identical origins, and retain a temporal holdout before drawing conclusions.
