#!/usr/bin/env python3
"""Attach archived BLS/FRED release-probe evidence to matching ALFRED monthly rows."""
from __future__ import annotations

import argparse
import csv
import io
import json
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from whse.monthly import load_monthly_csv
from whse.pit import assess_pit_eligibility, attach_probe_evidence_to_rows


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--monthly-csv", required=True, help="ALFRED monthly observation CSV")
    parser.add_argument("--probe-bundle", required=True, help="combined_evidence.json from a release probe")
    parser.add_argument("--alfred-index", required=True, help="schema 1.1 acquisition or provenance-reindex index binding the input CSV snapshot")
    parser.add_argument("--output-csv", required=True, help="new create-only enriched CSV path")
    parser.add_argument("--repo-root", default=".", help="repository root used to verify archived raw response bodies")
    parser.add_argument("--cutoff-at", help="optional timezone-aware cutoff timestamp for row-level strict PIT decisions")
    parser.add_argument("--report-json", help="optional create-only JSON attachment report")
    args = parser.parse_args(argv)

    input_path = Path(args.monthly_csv)
    bundle_path = Path(args.probe_bundle)
    output_path = Path(args.output_csv)
    report_path = Path(args.report_json) if args.report_json else None
    if not input_path.is_file():
        raise FileNotFoundError(input_path)
    if not bundle_path.is_file():
        raise FileNotFoundError(bundle_path)
    if output_path.resolve() == input_path.resolve():
        raise ValueError("output CSV must not overwrite the source monthly CSV")
    if output_path.exists():
        raise FileExistsError(output_path)
    if report_path and report_path.exists():
        raise FileExistsError(report_path)
    if report_path and report_path.resolve() in {input_path.resolve(), bundle_path.resolve(), output_path.resolve()}:
        raise ValueError("report JSON path must be distinct from input, bundle, and output paths")

    with input_path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        original_fields = list(reader.fieldnames or [])
    rows = load_monthly_csv(str(input_path))
    input_csv_sha256 = hashlib.sha256(input_path.read_bytes()).hexdigest()
    bundle_body = bundle_path.read_bytes()
    bundle_sha256 = hashlib.sha256(bundle_body).hexdigest()
    bundle = json.loads(bundle_body.decode("utf-8"))
    enriched, report = attach_probe_evidence_to_rows(
        rows, bundle, root=args.repo_root, bundle_path=bundle_path,
        alfred_index_path=args.alfred_index,
    )

    decisions = {}
    if args.cutoff_at:
        for row in enriched:
            if row.get("availability_evidence_type"):
                decision = assess_pit_eligibility(row, args.cutoff_at, evidence_root=args.repo_root)
                row["strict_pit_eligible"] = decision["eligible"]
                row["strict_pit_exclusion_reason"] = decision["reason"]
                decisions[str(row["series_id"]) + ":" + str(row["period"])] = decision
        report["cutoff_at"] = args.cutoff_at
        report["cutoff_decisions"] = decisions

    report.update({
        "input_csv_path": input_path.as_posix(),
        "input_csv_sha256": input_csv_sha256,
        "probe_bundle_path": bundle_path.resolve().as_posix(),
        "probe_bundle_sha256": bundle_sha256,
    })
    if not report["attached_series_ids"]:
        if report_path:
            report_path.parent.mkdir(parents=True, exist_ok=True)
            with report_path.open("x", encoding="utf-8") as handle:
                json.dump(report, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 2

    extra_fields = sorted({key for row in enriched for key in row} - set(original_fields))
    if args.cutoff_at:
        for field in ("strict_pit_eligible", "strict_pit_exclusion_reason"):
            if field not in original_fields and field not in extra_fields:
                extra_fields.append(field)
    fieldnames = original_fields + extra_fields
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(enriched)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_body = buffer.getvalue().encode("utf-8")
    with output_path.open("xb") as handle:
        handle.write(output_body)
    report["enriched_csv_path"] = output_path.as_posix()
    report["enriched_csv_sha256"] = hashlib.sha256(output_body).hexdigest()
    if report_path:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        with report_path.open("x", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
