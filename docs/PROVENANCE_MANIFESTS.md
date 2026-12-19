# Evidence provenance manifests (v1.3.0)

WHSE evidence manifests are create-only JSON records over exact evidence bytes. Each file entry records a root-relative path, byte size, and SHA-256 digest. Symlinks, path traversal, duplicate file entries, missing files, and files outside the evidence root are rejected.

Source metadata is kept separate from file metadata. `published_at` and `retrieved_at` are distinct optional timezone-aware timestamps. If either is supplied, it must not be later than the forecast cutoff. Duplicate source IDs are rejected. Verification repeats these point-in-time checks, so editing a manifest to add post-cutoff metadata is not accepted.

Commands:

```bash
python -m whse.cli create-evidence-manifest --root data --files raw/snapshot.json --cutoff 2026-12-31T23:59:00Z --sources-json '[{"source_id":"example","published_at":"2026-12-31T12:00:00Z","retrieved_at":"2026-12-31T13:00:00Z"}]' --out evidence/manifest.json
python -m whse.cli verify-evidence-manifest --root data --manifest evidence/manifest.json
python -m whse.cli verify-ledger --ledger forecasts.jsonl
```

A valid manifest proves byte-level consistency against the recorded digests. It does not independently authenticate a provider's declared publication timestamp or establish the semantic truth of source data. Retain the manifest's own SHA-256 separately alongside the sealed forecast.
