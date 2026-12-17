from __future__ import annotations

import argparse
from pathlib import Path

from all_passes_parser import build_all_passes


PROJECT_ROOT = Path(__file__).resolve().parent
DEFAULT_INPUT = PROJECT_ROOT.parent / "A3"
DEFAULT_OUTPUT = PROJECT_ROOT / "parsed_output" / "all_passes_telemetry.csv"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build all-passes telemetry CSV from LAPAN-A3 detailed logs."
    )
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=DEFAULT_INPUT,
        help=f"A3 data directory (default: {DEFAULT_INPUT})",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"CSV output path (default: {DEFAULT_OUTPUT})",
    )
    args = parser.parse_args()

    summary = build_all_passes(args.input_dir, args.output)
    print(f"CSV output: {summary.output_path}")
    print(f"Files with decoded samples: {summary.source_files:,}")
    print(f"Exact duplicate files skipped: {summary.skipped_duplicate_files:,}")
    print(f"Future-dated telemetry rows skipped: {summary.skipped_future_rows:,}")
    print(f"Telemetry rows: {summary.sample_rows:,}")
    for telemetry_type, count in sorted(summary.telemetry_counts.items()):
        print(f"  {telemetry_type}: {count:,}")


if __name__ == "__main__":
    main()
