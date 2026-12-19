# Data directory

This build ships **no raw observational data**. Only provenance manifests under `raw/ucdp_candidate/` are included; these contain metadata (source URL, retrieval time, SHA-256, license, citation) and no observational values.

Raw data must be acquired by the user from the originating sources under their respective licenses. See `../THIRD_PARTY_DATA.md` for the per-source license and redistribution status. Restricted datasets (including FRED/ALFRED observational snapshots and Federal Reserve H.15/G.17 files) are deliberately excluded from this public candidate pending license review.

The `processed/` directory is not included.
