# Direct-source PIT evidence contract

## Purpose

WHSE must not require FRED/ALFRED as the universal observation transport. The core engine consumes caller-supplied, normalized observations; each source adapter is responsible for producing source-specific evidence. This contract adds a direct BLS path without changing or silently reinterpreting the legacy FRED/ALFRED archive format.

## BLS direct-source path

The first implementation is deliberately narrow:

- Publication evidence: the date-specific official BLS release page on bls.gov, including its explicit embargo-lift notice; the URL family must match CPI or Employment Situation.
- Observation evidence: a raw response from the official BLS Public Data API v1 endpoint (https://api.bls.gov/publicAPI/v1/timeseries/data/). Version 1.0 is the unregistered service tier; BLS documents a 10-year maximum request span and a daily query limit of 25 for unregistered users.
- Supported BLS-native series: CPI-U all items SA (CUSR0000SA0), CPI-U all items less food and energy SA (CUSR0000SA0L1E), civilian unemployment rate SA (LNS14000000), and total nonfarm payroll employment SA (CES0000000001). The verifier's row series_id must be the native BLS identifier, not a FRED alias.
- Supported period: monthly YYYY-MM.
- The explicit embargo timestamp must match the official scheduled release time. The POST request must start at or after that time. The request body must identify exactly one expected series and the target year. The response must be observed by the forecast cutoff.
- The exact series ID, year, monthly period code, and numeric value must match the normalized row.
- The BLS notice, exact API request payload, and API response body must be stored under the evidence root and verified against SHA-256 digests.

The validator is implemented in whse/source_evidence.py as assess_bls_direct_source_pit. It is independent of ALFRED vintage dates and does not call FRED. It is a verification function, not a network client; acquisition remains an explicit caller responsibility.

## Meaning of availability

A successful, hash-verified BLS API response proves byte integrity and that the archived payload contains the exact value. It does not authenticate the bundle's self-reported request-start or observation timestamps. A SHA-256 digest cannot prove when bytes were captured, and a timestamp written by the same collector is not an independent time attestation. The current verifier therefore returns evidence_valid=true but eligible=false for an otherwise consistent bundle. Strict PIT eligibility remains blocked until a trusted, independently verifiable timestamp attestation is implemented and checked (for example, a properly validated external timestamping authority receipt). A cutoff comparison against self-asserted timestamps is not sufficient.

This direct-source route supports prospective evidence collection and byte-level verification, but it does not yet grant strict PIT eligibility. It does not reconstruct historical BLS API responses that WHSE did not archive at the time. Historical release notices alone are insufficient to recreate a historical data vintage.

## Compatibility boundary

- Existing FRED/ALFRED provenance functions remain source-specific and unchanged.
- Existing ALFRED rows do not become direct-BLS evidence merely because their series IDs resemble BLS identifiers.
- No FRED API request, cache, archive, or observation is introduced by this adapter.
- The adapter does not authorize redistribution; source rights and artifact-level exclusions remain governed by THIRD_PARTY_DATA.md.
- The adapter does not download data, store credentials, or alter forecast/evaluation scoring.

## Future adapters

New source adapters should implement the same evidence principles while using their own parser and identity rules: authoritative release notice, exact source endpoint, exact series/period/value, immutable raw bytes, SHA-256, and fail-closed validation. Capture-time claims must be distinguished from independently authenticated time evidence. A generic interface must not weaken source-specific checks or treat schedules, RSS dates, HTTP headers, or archive retrieval dates as publication timestamps.


## Official BLS API references

- API v1 signatures: https://www.bls.gov/developers/api_signature.htm
- API FAQ and registration/rate-limit distinction: https://www.bls.gov/developers/api_faqs.htm
- API v1 Python examples: https://www.bls.gov/developers/api_python.htm


## Native BLS series identity references

- CPI series ID structure and CPI-U all-items series: https://www.bls.gov/cpi/factsheets/cpi-series-ids.htm
- CPI series IDs including all items less food and energy: https://www.bls.gov/bls/errata/cpi-price-corrections-10182016.htm
- Unemployment rate series LNS14000000: https://www.bls.gov/bls/errata/cps-seasonally-adjusted-labor-force-and-unemployment-data-corrected-on-january-10-2024.htm
- Nonfarm employment series CES0000000001: https://www.bls.gov/opub/mlr/2023/article/job-openings-reach-record-highs-in-2022-as-the-labor-market-continues.htm

## Timestamp trust boundary

The request-start and response-observation timestamps currently supplied in the bundle are claims, not authenticated facts. The verifier checks their syntax and ordering but cannot prove that the collector clock was correct, that the timestamps were recorded contemporaneously, or that the bundle was not backdated. Hashes protect the bytes from undetected modification relative to the supplied digest; they do not authenticate metadata or time.

Accordingly, a fully consistent bundle currently returns `evidence_valid: true` and `eligible: false`. No direct-BLS row may be represented as strict-PIT eligible until an independently verifiable trusted timestamp attestation is implemented. The attestation must bind the exact response digest (and preferably the request digest), be verifiable offline against a pinned trust root, and establish a trusted time no later than the forecast cutoff. A plain JSON field, collector log line, HTTP Date header, or self-computed hash is not such an attestation.
