# G.17 direct-source fixtures (H1)

These excerpts are offline test fixtures for `whse/g17_direct.py`. They are
small slices of Federal Reserve Board G.17 source material retrieved on
2026-12-20 from `federalreserve.gov` (not FRED, not FRASER, not the DDP API).

| Fixture | Source URL | Full source SHA-256 (at retrieval) |
|---|---|---|
| `revh_sa_excerpt.txt` | https://www.federalreserve.gov/releases/g17/ipdisk/revh_sa.txt (redirects to `.../Current/ipdisk/revh_sa.txt`) | `b6543d27685ae44f2b39867f9f876933cc88cc027a4cd69ae996ec8f8f1821e9` |
| `release_dates_excerpt.txt` | https://www.federalreserve.gov/releases/g17/release_dates.htm | `22a34b974748ec450bee74cb628029921633f61cc1ae2dcbe3fcab88a9d95a85` |

The full files are **not** included. `revh_sa_excerpt.txt` keeps the header,
two descriptor lines and selected rows (May 2026 stage rows, 2025/2026 rows,
rev5/rev6 1989 rows, quarterly `qpct` rows and one manufacturing pair).
`release_dates_excerpt.txt` keeps the 2025-2027 rows of the release-dates
`<pre>` table, including the 2025 `NA` and dual-date rows.

Rights: Board-origin G.17 material is treated as public domain with Board
attribution per the Board's disclaimer (see `THIRD_PARTY_DATA.md` and
`docs/G17_SOURCE_NOTES.md`). These excerpts contain no FRASER material.

These fixtures only exercise offline parsing. They are not an evidence bundle
and do not establish strict PIT eligibility; see `docs/G17_DIRECT_SOURCE_PIT.md`.
