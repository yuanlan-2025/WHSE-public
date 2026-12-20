# Third-party data status

This document records the license and redistribution status of external data sources used by WHSE. It is a framework pending final per-file review and written permission where required.

| Source | License / terms | Redistribution in public candidate | Notes |
|---|---|---|---|
| UCDP Candidate Events | CC BY 4.0 | Manifests only (no raw observations) | Cite Hegre et al. 2020; see docs/UCDP_SOURCE_NOTES.md |
| BLS release calendars | US Government public domain | Excluded (data-acquisition artifacts) | Cite BLS; do not use BLS logo |
| FRED / ALFRED | Limited license; prohibits archiving, redistribution, and software/AI development use | **Excluded** (blocked) | Written interpretation/permission pending; see notes below |
| Federal Reserve H.15 / G.17 | Distributed via FRED; independent redistribution terms not established | **Excluded** (UNKNOWN) | DDP planned changes: preformatted data packages removal 2027-03-31; DDP page shutdown 2027-07-01; users directed to FRED |
| Derived reports | License and redistribution status depend on the applicable upstream rights, source terms, and nature of the derived material; per-file review pending | Excluded (per-file review pending) | 204 files pending upstream attribution |

## FRED / ALFRED

FRED's current terms prohibit storing, caching, archiving, redistributing, or incorporating FRED Content into any database, and prohibit using FRED Content in connection with the development or training of software or AI/ML systems. Two copyright labels ("Public Domain: Citation requested" and "Copyrighted: Citation required") permit certain uses with attribution, but third-party-owned series require direct permission from the data owner; FRED cannot grant that permission. These labels do not, by themselves, establish permission for WHSE's software-development, storage, redistribution, or public-release use cases.

No written interpretation or permission has been obtained. Accordingly, no FRED/ALFRED observational data, acquisition/caching workflows, or derived values are included in this candidate. Only interface abstractions and source annotations are retained in the code, and those are subject to per-item review.

## Status

WHSE-public has been published as a public repository. Publication of the repository does not grant permission to use or redistribute third-party data or derived materials. The following data-use cases remain excluded or unresolved pending the relevant rights-holder determinations: written interpretation from St. Louis Fed for the proposed FRED/ALFRED use cases; per-series permission for third-party-owned data; independent licensing for H.15/G.17; and per-file upstream rights and attribution review for derived reports.

This framework is not a grant of permission. No FRED/ALFRED observational data, acquisition/caching workflows, or derived values are authorized by this document.

In this public snapshot, the FRED/H.15/G.17 acquisition and probe modules are not included (no FRED API calls, no FRED_API_KEY references remain). Only local, offline PIT evidence-parsing helpers and non-FRED source annotations are retained.
