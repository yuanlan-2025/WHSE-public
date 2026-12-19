# WHSE v0.4 architecture

- Ingestion adapters write immutable raw files and manifests.
- Canonical annual panel stores entity, indicator, observation year, value, release date, source, and vintage class.
- `strict_realtime` and `final_data_pseudo` are separate modes, not interchangeable flags hidden in a report.
- Revision resolution is explicit: select the latest release known by the cutoff for each entity/indicator/observation year.
- Forecast baseline suite: persistence, robust damped trend, and pooled ridge autoregression.
- Pooled autoregression trains only on consecutive annual windows and same-indicator peers; missing years are not compressed into adjacent lags.
- Every forecast records latest observed year and observation lag.
- Evaluation is one-step-ahead expanding-window. Multi-step forecasts are not yet enabled; horizons must be separately trained and scored.
- Latest available actual revisions are used for outcome scoring, separate from the input vintage used to create the forecast.

No causal network or event probability layer is activated until timestamped event and intervention data have a defensible label policy.

## Monthly forecasting layer (v0.4)

The annual walk-forward engine remains available for slow-moving macro indicators. The monthly layer adds an append-only event/value forecast ledger, explicit resolution metadata, one-calendar-month target enforcement, separate score sidecars, and probability/numeric scoring. Source adapters provide ALFRED as-of-date snapshots and GDELT news-attention signals. Neither adapter alone establishes verified global event truth.

## v0.4 external forecasting research integrations

- `statsforecast_adapter` is an optional adapter to Nixtla StatsForecast; the base install remains standard-library-only. It requires complete monthly observations and rejects gaps rather than silently compressing time.
- `benchmark` provides a WHSE-owned JSONL interchange schema, model-level Brier/log-loss/calibration reports, and paired question bootstrap comparisons. This is inspired by ForecastBench methodology but is not its native dataset schema or official difficulty-adjusted Brier implementation.
- ForecastBench is treated as an external benchmark and methodological reference. WHSE must preserve its own operational definitions, source hierarchy, point-in-time evidence, and one-month global scope.
- Darts is a candidate later-stage adapter for multivariate/deep-learning experiments; it is not installed in the core runtime because this stage needs transparent, auditable baselines first.
