"""Regression tests for the IDS parser (v0.2).

Run with:  python tests\test_parser.py
"""
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ids_parser import cv_blocks, parse_path  # noqa: E402

EXPECTED = {
    "0928_261215CV_V82753.ids": 20.0,
    "0959_261215CV_V82753.ids": 30.0,
    "0990_261215CV_V82753.ids": 40.0,
}


def test_samples() -> None:
    for filename, rate_mV_s in EXPECTED.items():
        blocks, report = parse_path(ROOT / "sample_data" / filename)

        assert report.n_markers == 31, (filename, report.n_markers)
        assert report.n_blocks == 31, (filename, report.n_blocks)
        assert not report.skipped, (filename, report.skipped)
        assert report.status == "ok"

        cv = cv_blocks(blocks)
        assert len(cv) == 30, (filename, len(cv))
        assert {b.cycle for b in cv} == set(range(1, 31))
        assert all(b.cycle_source == "qr_label" for b in cv)
        assert all(b.n_points == 40 and b.n_columns == 3 for b in cv)
        assert abs(cv[0].scan_rate_V_s * 1000 - rate_mV_s) < 1e-9

        # electrode area is stored once, in the leading method block
        assert all(b.area_value == 2.0 for b in cv), filename
        assert all(b.area_unit_code == 1 for b in cv), filename
        assert all(b.area_unit == "cm2" for b in cv), filename

        # the leading LinearSweep block is a zero placeholder and must be dropped
        placeholder = blocks[0]
        assert placeholder.method == "LinearSweep"
        assert all(v == 0 for row in placeholder.data for v in row)

        # column semantics: col1 exact staircase, col3 measured, col2 current
        first = cv[0].data
        steps = [round(row[0], 12) for row in first]
        assert steps[0] == -0.625 and abs((steps[1] - steps[0]) - 0.005) < 1e-12
        assert all(abs(row[2] - row[0]) < 5e-3 for row in first)
        assert any(row[2] != row[0] for row in first)
        assert all(abs(row[1]) < 1 for row in first)

        print(f"PASS {filename}: {rate_mV_s:g} mV/s, 30 cycles x 40 points, area 2 cm2")


def test_truncated_file_reports_skip() -> None:
    source = ROOT / "sample_data" / "0928_261215CV_V82753.ids"
    raw = source.read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        cut = Path(tmp) / "truncated.ids"
        cut.write_bytes(raw[: len(raw) // 3])
        blocks, report = parse_path(cut)
        assert report.skipped, "a truncated file must report skipped blocks instead of failing silently"
        assert report.n_blocks + len(report.skipped) == report.n_markers
        print(f"PASS truncated file: {report.n_blocks} parsed / {len(report.skipped)} skipped")


if __name__ == "__main__":
    test_samples()
    test_truncated_file_reports_skip()
    print("All parser regression tests passed.")
