# Monthly live forecast protocol

## Freeze boundary

Choose one fixed UTC cutoff, preferably the final calendar day at 23:59 UTC. A release must be published before the first instant of the target month. The cutoff, target interval, time zone, source manifest, model code hash, prompt hash (if any), and data hashes are frozen.

## Forecast unit

A forecast is not a free-form paragraph. It is a resolvable claim with: forecast ID, domain, geography, operational definition, inclusion/exclusion rules, target interval, probability or numeric distribution, source hierarchy, model ID/version, cutoff, evidence manifest, and known uncertainty.

## Outcome resolution

Every question has a pre-registered primary source and fallback source. Conflicts are recorded, not silently reconciled. A disputed or unobservable outcome is marked `UNRESOLVED`; it is not forced to 0 or 1. Outcome resolution must be independent of the forecasting model.

## Scores

- Binary probabilities: Brier score and log loss; lower is better.
- Calibration: predicted-probability bins versus observed frequencies.
- Numeric quantities: MAE and RMSE; add interval coverage and interval width.
- Benchmark: historical base rate, persistence, and any available contemporaneous professional forecast.
- Report by domain, geography, event class, and model version; never hide a poor domain inside one aggregate score.

## Update discipline

Keep `forecast` and `score` artifacts append-only. Candidate model changes are tested against archived data and a frozen holdout. A model that improves training or recent fit but degrades the holdout is not promoted. Never rewrite a past probability after seeing the outcome.

## First live release caution

The first release should be treated as a baseline measurement exercise, not a claim that the engine can predict the world. Prefer a compact set of high-quality, clearly resolvable questions over hundreds of vague predictions.
