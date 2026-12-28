"""Command line front-end: .IDS -> three-tier CSV (+ Cdl).

Examples
--------
    python ids2csv.py sample_data -o Ivium_Analysis
    python ids2csv.py D:\\data\\CV --area 2 --out Ivium_Analysis   # 2 cm2, confirmed
    python ids2csv.py a.ids b.ids --method any                     # keep every technique
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ids_export import export_csvs
from ids_parser import IDSBlock, cv_blocks, parse_path


def collect(inputs: list[str]) -> list[Path]:
    found: list[Path] = []
    for item in inputs:
        path = Path(item).expanduser()
        if path.is_dir():
            found.extend(sorted(path.rglob("*.ids")))
        elif path.is_file():
            found.append(path)
        else:
            print(f"skip (not found): {item}", file=sys.stderr)
    unique, seen = [], set()
    for path in found:
        key = path.resolve()
        if key not in seen:
            seen.add(key)
            unique.append(path)
    return unique


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Export Ivium .IDS files to per-cycle / per-file / summary CSV.")
    parser.add_argument("inputs", nargs="+", help=".ids files or folders")
    parser.add_argument("-o", "--out", default="Ivium_Analysis", help="output folder")
    parser.add_argument("--method", default="cv", choices=["cv", "any"],
                        help="cv = cyclic voltammetry blocks only (default), any = every block")
    parser.add_argument("--area", type=float, default=None,
                        help="geometric electrode area in cm2; enables j_mA_cm2 and Cdl F/cm2")
    parser.add_argument("--no-cdl", action="store_true", help="skip Cdl estimation")
    args = parser.parse_args(argv)

    files = collect(args.inputs)
    if not files:
        print("no .ids file found", file=sys.stderr)
        return 2

    parsed: dict[Path, list[IDSBlock]] = {}
    reports = {}
    for path in files:
        try:
            blocks, report = parse_path(path)
        except Exception as exc:  # keep going: one bad file must not kill a batch
            print(f"FAILED {path.name}: {exc}", file=sys.stderr)
            continue
        reports[path.name] = report
        parsed[path] = cv_blocks(blocks) if args.method == "cv" else blocks
        note = "" if not report.skipped else f"  ({len(report.skipped)} block(s) skipped)"
        print(f"parsed {path.name}: {len(parsed[path])} block(s){note}")
        for warning in report.warnings:
            print(f"  warning: {warning}")

    result = export_csvs(
        files, parsed, Path(args.out),
        area_cm2=args.area, confirmed=args.area is not None,
        skip_cdl=args.no_cdl, reports=reports)

    print(f"\nPer_Cycle : {len(result.per_cycle)} file(s)")
    print(f"Per_File  : {len(result.per_file)} file(s)")
    print(f"Summary   : {len(result.summary)} file(s)")
    print(f"Cdl       : {len(result.cdl)} file(s)")
    if result.cdl_fit:
        fit = result.cdl_fit
        print(f"Cdl fit at E={fit['e_mid']:.4f} V over {fit['n_rates']} scan rate(s), "
              f"{fit['n_cycles']} cycle(s):")
        print(f"  Cdl = {fit['Cdl_F']:.4g} F  ({fit['Cdl_F'] * 1e6:.4g} uF), R2 = {fit['r2']:.4f}")
        if fit["Cdl_F_cm2"]:
            print(f"  Cdl = {fit['Cdl_F_cm2']:.4g} F/cm2  ({fit['Cdl_F_cm2'] * 1e6:.4g} uF/cm2)")
    for warning in result.warnings:
        print(f"  note: {warning}")
    print(f"\nwritten to {Path(args.out).resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
