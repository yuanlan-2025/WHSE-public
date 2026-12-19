# WHSE domain-engine architecture

## Shared contract

Every domain engine consumes a versioned, point-in-time feature snapshot and emits one or more forecasts with:
- target identifier and operational definition;
- geography/entity and hierarchy level;
- target period and horizon;
- value/probability and uncertainty representation;
- cutoff timestamp and source manifest hash;
- model code, model artifact, configuration and dependency versions;
- validation window and calibration metadata.

All engines publish to the same append-only ledger. A domain engine cannot resolve its own outcomes or edit prior forecasts.

## Initial domain modules

| Domain | Primary target families | Candidate methods | Main readiness risk |
|---|---|---|---|
| Macro/finance | inflation, activity, rates, trade, commodities | StatsForecast, econometrics, state-space and panel models | real-time vintage coverage and release lags |
| Conflict/security | event counts, escalation occurrence, geographic spread | LightGBM/Tweedie, lag/rolling features, hierarchical reconciliation, conformal intervals | licensed data, under-reporting, boundary changes, label revisions |
| Elections/politics | election outcomes, cabinet changes, policy events | polling aggregation, Bayesian hierarchical models, structured event probabilities | sparse events, polling quality, definition drift |
| Disasters/climate | event occurrence, severity, affected area | domain-specific hazard models and calibrated count/severity models | base-rate rarity, exposure changes, forecast-vs-observation alignment |
| Technology/public health | adoption milestones, outbreak thresholds, regulation | survival/event-history models and structured expert forecasts | inconsistent labels and fast-changing definitions |

## Conflict module lessons from CAST and VIEWS

1. Model counts and probabilities separately. A count forecast (e.g. events per four-week period) should not be silently converted into a binary event probability without a declared distributional model.
2. Preserve spatial coherence: admin1 totals, country totals and global totals should reconcile within declared constraints.
3. Use zero-aware count distributions where appropriate; assess whether Tweedie, negative-binomial or hurdle models outperform simple baselines.
4. Estimate intervals from rolling-origin residuals and test empirical coverage by geography and horizon.
5. Record source coverage and reporting delays; conflict datasets can be revised and under-reported.
6. Compare against naive, seasonal-naive, persistence and published specialist baselines.

## LLM boundary

LLMs can extract event claims, actors, locations, policy changes and source passages from cutoff-eligible documents. They may propose candidate variables or questions. They do not become the numerical conflict-count model, adjudicator or scoring authority. Their incremental value must be tested by ablation against the same domain engine without LLM features.
