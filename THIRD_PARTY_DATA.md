# Third-party data status

This document records source-specific license and redistribution status for external data sources used or considered by WHSE. A source's permission to publish data does not establish the historical time at which a particular endpoint first made a value available. Licensing, provenance, publication time, and endpoint availability are audited separately.

| Source | License / terms | Redistribution in public candidate | Notes |
|---|---|---|---|
| UCDP Candidate Events | CC BY 4.0 | Permitted with attribution; no raw observations currently bundled | UCDP's current download center expressly permits use and redistribution under CC BY 4.0, subject to citing the dataset-specific publications. Exact monthly public-release timestamps remain unverified; see `docs/UCDP_SOURCE_NOTES.md`. |
| BLS-origin data and release materials | U.S. government public domain, except previously copyrighted photographs/illustrations and protected BLS marks | Permitted for public-domain material with BLS attribution; per-item exclusions apply | BLS asks API users to cite retrieval date and include its post-retrieval analysis disclaimer. Do not use the BLS emblem/logo. |
| Federal Reserve Board-origin H.15 / G.17 materials | Board website information is public domain unless otherwise indicated | Permitted for Board-origin material with Board attribution; exclude or separately review identified non-Board materials | Use direct Board release pages/XML/text files, not FRED as an intermediary. H.15 includes some separately sourced Treasury/market material; source notes and footnotes must be retained and reviewed for the specific series. Do not use Board seals/logos or imply endorsement. |
| FRED / ALFRED | Restricted API/service terms plus series-owner terms | **Excluded** | Current terms restrict software/AI development use and API-based storage, caching, archiving, database incorporation and redistribution. Third-party series require direct rights-holder permission. Written interpretation for WHSE's proposed use cases remains pending. |
| Derived reports | Depends on upstream rights, report authorship, and transformations | Excluded pending per-file review | 204 historical report files require source, version, license, attribution, and third-party-content review. |
| Other third-party sources (ACLED, GDELT, World Bank, IMF, UN, etc.) | Source-specific | Not authorized by this register | Review each source's current terms and exact artifact before acquisition or redistribution. |

## UCDP Candidate Events

The UCDP Dataset Download Center states that all current UCDP datasets are free of charge and licensed under CC BY 4.0, permitting use and redistribution with citation to the relevant publication. For Candidate Events, cite:

Hegre, Håvard, Mihai Croicu, Kristine Eck, and Stina Högbladh (July 2020), “Introducing the UCDP Candidate Events Dataset,” *Research & Politics*.

Official sources:
- Dataset downloads and license: https://ucdp.uu.se/downloads/
- Historical versions: https://ucdp.uu.se/downloads/olddw.html
- API documentation: https://ucdp.uu.se/apidocs/

The historical-version index lists versioned CSV files, but a version label or archive listing does not prove the first public posting timestamp. The Candidate codebook's monthly extraction date is not assumed to be the public posting time. HTTP `Last-Modified` is retained as transport metadata only and is not promoted to authoritative `published_at` without confirmation from UCDP. WHSE's current UCDP snapshots therefore remain descriptive/delayed-vintage until exact public availability is independently established.

## BLS

BLS states that, except for previously copyrighted photographs and illustrations, its published material is in the public domain and may be used without specific permission; BLS requests attribution. Its public API terms additionally ask users to cite the retrieval date and state that BLS cannot vouch for data or analyses after retrieval. The BLS emblem and logo are registered trademarks and must not be reproduced without authorization.

For WHSE:
- Preserve BLS as the source and record the actual retrieval timestamp.
- Preserve the official release page and the exact raw data response used.
- Treat a release-calendar entry as scheduled-time evidence only. For strict PIT, use the date-specific official release notice/embargo-lift evidence and a hash-verified response from the exact data endpoint.
- Do not reproduce BLS logos, emblems, or excluded third-party images/illustrations.

Official sources:
- Copyright information: https://www.bls.gov/opub/copyright-information.htm
- API terms: https://www.bls.gov/developers/termsOfService.htm

## Federal Reserve Board H.15 / G.17

The Board's website disclaimer states that, unless otherwise indicated, information on the Board's website is in the public domain and may be copied and distributed without permission, with citation to the Board. It separately requires permission for photographs, graphics, or other material identified as associated with a non-Board source. Board seals, logos, and official insignia are protected and must not be used without written permission.

This supports a direct-source path for Board-origin H.15 and G.17 release materials, subject to the following controls:
- Retrieve from `federalreserve.gov` release pages and their Board-hosted XML/text/download endpoints, not through FRED.
- Retain the exact release page, file bytes, source URL, retrieval timestamp, and SHA-256.
- Preserve series-level source notes and footnotes. H.15 includes some series sourced from the U.S. Treasury or market inputs; those are not automatically re-licensed by the Board's general website notice and require separate source-specific review.
- Do not reproduce Board seals/logos or imply Board endorsement.
- Distinguish a release date or scheduled posting time from proven first endpoint availability. The G.17 page lists historical release dates and scheduled times; H.15 states its daily release is posted Monday-Friday at 4:15 p.m., excluding holidays and Board closures. These are authoritative release metadata, but endpoint availability still requires direct observation/archive evidence.

Official sources:
- Board disclaimer and copyright notice: https://www.federalreserve.gov/disclaimer.htm
- H.15: https://www.federalreserve.gov/releases/h15/
- G.17: https://www.federalreserve.gov/releases/g17/
- G.17 historical release dates: https://www.federalreserve.gov/releases/g17/release_dates.htm

The Board announced that DDP preformatted packages are scheduled for retirement on 2027-03-31 and the DDP page for removal on 2027-07-01. Board-hosted XML remains available on statistical release pages. WHSE should use those direct release-page endpoints for eligible Board-origin series rather than treating DDP retirement as a reason to route through FRED.

## FRED / ALFRED

FRED's current terms restrict use of FRED Services/Content in connection with software or AI/ML development and prohibit using the FRED API for storing, caching, archiving, providing stored content to third parties, or incorporating FRED Content into a database or compilation. FRED also states that third-party series may be owned by others and that FRED cannot grant permission on their behalf.

No written interpretation or permission has been obtained for WHSE's proposed use cases. Accordingly:
- No FRED/ALFRED observational data, acquisition/caching workflows, or derived values are included in this public candidate.
- No assumption is made that a series-level “Public Domain” label overrides the API/service terms.
- Any third-party-owned series requires permission directly from its rights holder.
- Any future use requires a written determination addressing the exact proposed software-development, API, storage, caching, archiving, backtesting, forecasting, derived-value, and public-display workflows.

Official sources:
- FRED API terms: https://fred.stlouisfed.org/docs/api/terms_of_use.html
- FRED legal terms: https://fred.stlouisfed.org/legal/

## Status

WHSE-public is a public repository under the MIT License for original WHSE code and project-authored documentation only. That software license does not grant rights to third-party datasets or override source-specific terms.

The current status is:
- UCDP Candidate: data redistribution permitted under CC BY 4.0 with required citation; exact monthly publication timestamps remain unresolved.
- BLS: public-domain materials may be used with attribution, subject to exclusions and API citation/disclaimer requirements; strict PIT evidence remains a separate requirement.
- Board-origin H.15/G.17: direct Board materials may be copied and distributed under the Board's general public-domain notice unless otherwise indicated; series-level third-party exceptions must be respected.
- FRED/ALFRED: blocked pending written interpretation/permission; no observations, automated retrieval, caching, archiving, or derived values are authorized by this document.
- Derived reports and all other external sources: per-file/per-source review remains required.

This register is a status record, not a grant of permission and not legal advice. No source is treated as cleared beyond the scope expressly stated above.
