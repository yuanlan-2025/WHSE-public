# WHSE data and point-in-time policy (v0.5)

## Evidence classes

WHSE keeps these concepts separate:

- **Reference period**: the month/quarter described by an observation.
- **Official publication time (published_at)**: a timestamp stated by an authoritative source. For BLS CPI and Employment Situation releases, WHSE may populate it only by parsing the explicit embargo-lift notice on the date-specific official BLS release page and validating the weekday and release date. The calendar's scheduled time is not substituted when the notice is absent.
- **Endpoint availability evidence**: a timestamped response from the exact data endpoint used by WHSE. For FRED monthly observations, the release probe records the first HTTP success and the first response containing the target observation, with the previous definitive negative response and the positive response.
- **WHSE archive observation time**: when WHSE first archived a source item or snapshot. This is not the same as publication or endpoint availability.
- **ALFRED vintage date**: a day-granular real-time boundary. It does not establish intraday availability.

RSS publication metadata, scheduled calendar times, HTTP Date, HTTP Last-Modified, and ALFRED vintage dates must never be relabeled as exact endpoint-availability timestamps.

## Legacy FRED/ALFRED strict PIT eligibility

The existing ALFRED-backed path is source-specific and remains unchanged. A row in that legacy path is strict-PIT eligible only when all of the following are true:

1. Its vintage quality is real_time, estimated, or availability_date_only. The last category is accepted only when direct endpoint evidence is attached; an ALFRED date-only vintage alone is never sufficient.
2. published_at exists, is timezone-aware, and its source is explicitly authoritative (for example, official_bls_release_embargo_notice). RSS timestamps and scheduled calendar times are not accepted.
3. The exact series ID, observation period, numeric value, and ALFRED realtime_start vintage date match a direct FRED observations-endpoint response.
4. Both the raw BLS release-page body and the raw post-scheduled FRED response body are present inside the repository and independently SHA-256 verified by the attachment routine.
5. The endpoint response is observed at or after the official embargo-lift time. A pre-embargo response is never promoted to public PIT evidence.
6. The cutoff is at or after both the authoritative publication time and the positive endpoint-observation interval's upper bound.

The endpoint interval is conservative. If the cutoff falls before its positive upper bound, the row is excluded; WHSE does not interpolate an availability time inside the interval. actual_available_at remains null unless an exact time is independently established. The interval upper bound means only that WHSE had successfully retrieved the target value by that time; it is not a claim about the global first instant at which every client could access it.

The legacy gate is implemented in whse/pit.py. attach_probe_evidence verifies the archived response body and attaches evidence only when the post-scheduled FRED value matches the row. assess_pit_eligibility is fail-closed and returns an explicit exclusion reason.

## Direct-source BLS PIT path

A separate direct-source verifier is implemented in whse/source_evidence.py. It does not call FRED or depend on ALFRED vintage dates. For the supported BLS CPI and Employment Situation series, it verifies the official date-specific BLS release notice, the official release URL family, the embargo timestamp, the exact BLS API v1 POST request payload, and the exact series/period/value in the returned BLS API response. The request, notice, and response bytes must be archived under the evidence root and SHA-256 verified.

The BLS API request and response timestamps in the current bundle are self-reported claims. The verifier checks their syntax and ordering but cannot authenticate the collector clock or prove contemporaneous capture. SHA-256 verifies byte integrity, not timestamp truth. Consequently, the direct-source verifier currently returns evidence_valid=true but eligible=false for a structurally valid bundle; strict PIT eligibility is blocked pending an independently verifiable trusted timestamp attestation bound to the response digest. This path supports prospective evidence collection and cannot reconstruct unarchived historical API vintages. It is currently a verifier API, not a network client or a replacement for the legacy CLI pipeline. See docs/DIRECT_SOURCE_PIT.md for its exact schema and limits.

The two strict-PIT paths are independent. A legacy ALFRED row is not automatically a direct BLS row, and a direct BLS row must not be forced through the ALFRED provenance chain.

## Non-strict modes

The explicit monthly final_data_pseudo mode (monthly.visible_monthly with strict=false) is a separate, hindsight-contaminated mode. It may use final_only rows for periods not later than the cutoff month, even if the final revision was published later. It must never be described as strict PIT or real-time forecasting evidence. Macro model-selection visibility remains cutoff-aware even in non-strict mode so later revisions cannot leak into nested selection history.

unknown and availability_date_only rows without direct endpoint evidence are excluded from both strict and pseudo visibility.

## Forecast and evaluation integrity

- Prediction artifacts are immutable after sealing.
- LLMs may assist research but cannot independently adjudicate facts, eligibility, or scores.
- Release-time and endpoint-availability evidence are source-backed and machine-checked.
- If evidence is absent, malformed, conflicting, or hash-invalid, the row is excluded rather than guessed.
- Forecast accuracy and calibration are reported only after the corresponding PIT eligibility and data lineage checks pass.
