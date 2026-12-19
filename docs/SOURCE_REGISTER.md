# Source register — v0.3

| Source | Domain | Frequency / access | Point-in-time value | Limitations / status |
|---|---|---|---|---|
| World Bank WDI | Macro, population, development | API; no key | Current values are useful for coverage, but the adapter labels them `final_only` | Revisions mean current WDI is not a strict real-time archive |
| FRED / ALFRED | Primarily US and selected international macro/finance series | API key required | Historical real-time periods and vintage-date queries | ALFRED real-time boundary is date-based; not intraday exact release timestamp. Adapter included |
| GDELT DOC 2.0 | News coverage attention, themes, tone | Keyless DOC API; recent rolling search window | Captures observed query results at retrieval; archived raw snapshots required | Coverage volume is not event incidence; API search has limited rolling window. Adapter included |
| ACLED | Political violence, demonstrations, conflict events | Account and API authentication required | Weekly updates; historical event records | Access and terms must be reviewed; no credentials or live ingestion included |
| IMF WEO historical editions | Macro forecasts | Public editions / files | Contemporaneous forecast benchmark when edition files are preserved | Need edition-by-edition ingestion and exact publication timestamps before strict replay |
| UN / EM-DAT / election archives | Demography, disasters, elections | Varies by source | Potential outcome resolution sources | Each dataset requires source-specific release and revision audit before strict use |

No row in this register implies that a live dataset has already been downloaded. Raw snapshots, retrieval timestamps, licenses/terms, hashes, and transformation code must accompany each ingestion.
