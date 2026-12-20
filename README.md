# WHSE — World History Simulation Engine

WHSE is a research-oriented, point-in-time forecasting and evaluation engine. It publishes falsifiable forecasts, preserves the evidence and data vintages available at each forecast cutoff, and scores outcomes using pre-registered rules.

## Research scope

- Forecast domains: monthly macroeconomic indicators and conflict/security event counts
- Evaluation: rolling-origin backtests, paired baseline comparisons, leakage-controlled prediction intervals, and nested rolling model selection
- Provenance: create-only evidence manifests, SHA-256 verification, path-safety checks, and ledger integrity audit
- Python: 3.10+
- Core runtime dependencies: Python standard library only

## Design principles

WHSE separates research logic from data acquisition. The core package (`whse/`) contains forecasting, evaluation, and provenance modules that operate on caller-supplied data. Data acquisition, storage, and licensing are handled separately and are described in `docs/DATA_POLICY.md` and `THIRD_PARTY_DATA.md`.

A strict point-in-time (PIT) claim requires an authoritative source publication timestamp plus a hash-verified direct-endpoint observation for the exact series, period, and value. Retrieval times and HTTP `Last-Modified` headers are never substituted for publication times. See `docs/DATA_POLICY.md`.

## Data

This repository ships **no raw observational dataset**. Data manifests record provenance metadata only (source, retrieval time, SHA-256, citation). Raw data must be acquired by the user under the applicable source licenses; see `THIRD_PARTY_DATA.md` for the per-source license and redistribution status. For direct BLS evidence capture independent of FRED/ALFRED, see `docs/DIRECT_SOURCE_PIT.md`. Because third-party data licensing is still under review, this build excludes all restricted datasets from the public candidate.

UCDP Candidate Events data is distributed under CC BY 4.0 with citation (see `docs/UCDP_SOURCE_NOTES.md`). Other sources may carry redistribution or usage restrictions and are not bundled.

## CLI examples

```bash
whse validate data.csv
whse backtest data.csv --start-year 2010 --end-year 2025 --data-mode strict_realtime
whse evaluate-macro monthly.csv --method recent_mean
whse evaluate-macro-nested monthly.csv
whse compare-macro monthly.csv
whse forecast-conflict conflict.csv --cutoff 2026-12-31T23:59:00Z --target-month 2027-01
```

## Provenance module

Create a create-only manifest over exact evidence bytes:

```bash
whse create-evidence-manifest --root data --files raw/snapshot.json raw/events.csv --cutoff 2026-12-31T23:59:00Z --sources-json '[{"source_id":"source","published_at":"2026-12-31T12:00:00Z","retrieved_at":"2026-12-31T13:00:00Z"}]' --out evidence/2026-12-manifest.json
whse verify-evidence-manifest --root data --manifest evidence/2026-12-manifest.json
whse verify-ledger --ledger forecasts.jsonl
```

Publication time and retrieval time are separate fields. Manifests are create-only and record file paths, byte sizes, and SHA-256 hashes. A valid hash proves byte consistency, not the truthfulness of a source's metadata.

## Research limitations

- No claim of real-world predictive skill is made.
- Latest-vintage outcome scoring is not equivalent to a fully historical real-time replay.
- API credentials, if used, belong in environment variables and must never be committed.

## Security

Never commit API keys, access tokens, credentials, or private raw data.

## License

Original WHSE source code and project-authored documentation are licensed under the MIT License; see [LICENSE](LICENSE). This license does not grant rights to third-party datasets, data, trademarks, or other materials that are separately licensed or subject to source-specific terms. Those materials remain governed by their applicable terms, as documented in `THIRD_PARTY_DATA.md`, `docs/DATA_POLICY.md`, and the relevant source notes.
