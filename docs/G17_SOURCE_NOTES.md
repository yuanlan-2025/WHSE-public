# G.17 source notes: direct Board vintages and release evidence

Checked: 2026-12-20

## Source and rights boundary

The source is the Board of Governors of the Federal Reserve System's G.17 Industrial Production and Capacity Utilization statistical release. The Board's disclaimer states that, unless otherwise indicated, information on its website is public domain and may be copied and distributed without permission, with Board attribution. Third-party material identified on a page remains excluded; Board seals, logos, and official insignia must not be reproduced or used to imply endorsement.

Preferred source path: direct Board pages and Board-hosted files under `federalreserve.gov/releases/g17/`. Do not route acquisition through FRED. Retain the exact page/file, URL, retrieval time, SHA-256, and relevant source notes.

## Official release schedule and archive

The G.17 landing page states that monthly releases are scheduled at 9:15 a.m. Eastern Time and annual revisions at noon. It provides historical release dates and previous release materials. The historical release-date page lists release dates back to September 1947. Monthly HTML, PDF, and ASCII releases are available from December 1997 onward; earlier PDF releases are available through FRASER.

The historical release-date list is indexed by release month, not the observation month. For example, the December 16, 2026 release contains the November 2026 observation. A mapping from reference month to release month must be explicit and verified against the actual release page; do not infer dates by simply attaching a day number to the observation month.

Official entry points:
- G.17 release page: https://www.federalreserve.gov/releases/g17/
- Historical release dates: https://www.federalreserve.gov/releases/g17/release_dates.htm
- Data downloads: https://www.federalreserve.gov/releases/g17/download.htm
- Historical release HTML/PDF/ASCII archive: linked from the release page
- Board disclaimer: https://www.federalreserve.gov/disclaimer.htm

## Revision-history dataset

The Board publishes `revh_sa.txt` from the G.17 revision-history page:
https://www.federalreserve.gov/releases/g17/revhist.htm

The Board's documentation says this file contains seasonally adjusted index levels for total industrial production, manufacturing, mining, and utilities, showing:
- the initial estimate (`init`);
- first through sixth revisions (`rev1` ... `rev6`);
- corresponding revision histories for reliability estimates.

The series begin in January 1972 for index levels (fifth and sixth revisions begin in 2007). The file is ASCII with four decimal places for modern observations. The file is updated as part of the current release cycle and is a current downloadable revision-history artifact, not an immutable historical file for every release.

The Board describes the publication stages as approximate:
- `init`: about 15 days after the observation month ends;
- `rev1`: about 45 days;
- `rev2`: about 75 days;
- `rev3`: about 105 days;
- `rev4`: about 135 days;
- `rev5`: about 165 days;
- `rev6`: about 195 days.

The Board explicitly gives the example that the initial February 2008 estimate was published in mid-March 2008, at the same time as the first revision of January 2008. It also explains that the initial growth rate for month t uses `init[t]` divided by `rev1[t-1]`, rather than dividing two initial levels. This matters for reproducing the published first estimate of growth.

## WHSE PIT implications

The G.17 material is a promising direct-source route for an industrial-production PIT series, but this note does not declare it strict-PIT eligible by itself.

Required implementation/audit steps:
1. Pin the exact `revh_sa.txt` bytes and SHA-256 for every WHSE retrieval; retain the raw bytes and response headers.
2. Parse `init` and `rev1` through `rev6` separately. Never label the current latest value as the initial vintage.
3. Reconstruct the release-month mapping for each reference month using the Board's historical release-date list and confirm it against the corresponding date-specific G.17 release page.
4. Preserve the G.17 release page body and the exact data file/page that establishes the value available at that release.
5. Record the official scheduled/publication time separately from WHSE retrieval time. The 9:15 a.m. schedule is strong official release-time evidence, but direct endpoint availability should still be verified or conservatively bounded by a WHSE-observed response.
6. Treat annual/major revisions as distinct release events. The Board notes that annual revisions can alter historical values and break the normal six-month revision sequence.
7. Keep non-seasonally adjusted series, supplementary tables, and other series outside the four documented groups out of this specific revision-history adapter until separately audited.

The release-history file may enable a retrospective vintage reconstruction for the four documented seasonally adjusted index groups. It does not prove that every value in the wider G.17 release is archived at every historical vintage, and it does not provide an exact intraday timestamp for each observation by itself.

## Known limitations and caveats

- Revision-stage timing is described as approximate, not an exact publication timestamp.
- The current `revh_sa.txt` file can itself change; its current bytes are not a substitute for preserving prior snapshots.
- Historical release dates are dates, not endpoint-availability observations.
- The G.17 release includes revisions and annual benchmark changes that can affect long historical spans.
- Series definitions and codes can change at annual revisions; preserve the relevant documentation and mapping by vintage.
- The Board's public-domain notice applies to Board-origin material unless otherwise indicated. Any third-party source or material identified in a release must be reviewed separately.

## Current status

Rights path: **Board-origin G.17 material may be copied and redistributed with attribution, subject to the Board's stated exceptions.**

PIT path: **promising / implementation audit required**. No G.17 observation is promoted to strict-PIT solely because it appears in the current revision-history file or because an approximate release lag can be calculated.
