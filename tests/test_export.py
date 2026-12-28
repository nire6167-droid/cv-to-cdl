"""Regression tests for the three-tier export and Cdl estimation.

Run with:  python tests\test_export.py
"""
from pathlib import Path
import csv
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ids_export import export_csvs  # noqa: E402
from ids_parser import cv_blocks, parse_path  # noqa: E402

SAMPLES = sorted((ROOT / "sample_data").glob("*.ids"))


def _load() -> tuple[list[Path], dict, dict]:
    parsed, reports = {}, {}
    for path in SAMPLES:
        blocks, report = parse_path(path)
        parsed[path] = cv_blocks(blocks)
        reports[path.name] = report
    return SAMPLES, parsed, reports


def _rows(path: Path) -> list[list[str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.reader(handle))


def test_export_without_area() -> None:
    files, parsed, reports = _load()
    with tempfile.TemporaryDirectory() as tmp:
        result = export_csvs(files, parsed, tmp, reports=reports, confirmed=False)
        assert len(result.per_cycle) == 90, len(result.per_cycle)
        assert len(result.per_file) == 3, len(result.per_file)
        assert len(result.summary) == 2
        assert len(result.cdl) == 3, "Cdl rates / points / fit CSVs must all be written"
        # Cdl in F never needs the area; only F/cm2 does
        assert result.cdl_fit is not None and result.cdl_fit["Cdl_F_cm2"] is None

        header = _rows(result.per_cycle[0])[0]
        assert header == ["point_index", "E_set_V", "E_meas_V", "I_A"], header

        rows = _rows(result.per_cycle[0])[1:]
        # column order must be E_set, E_meas, I -- not the raw file order
        assert abs(float(rows[0][1]) - (-0.625)) < 1e-12
        assert abs(float(rows[0][2]) - (-0.624829)) < 1e-9
        assert abs(float(rows[0][3]) - (-7.58311e-05)) < 1e-11

        summary_rows = _rows(Path(tmp) / "Summary" / "File_Summary.csv")[1:]
        assert all(row[16] == "no" for row in summary_rows), "area must not be used unconfirmed"
        print("PASS export without area: 90 per-cycle / 3 per-file CSVs, no j column")


def test_export_with_area_and_cdl() -> None:
    files, parsed, reports = _load()
    with tempfile.TemporaryDirectory() as tmp:
        result = export_csvs(files, parsed, tmp, area_cm2=2.0, confirmed=True, reports=reports)
        assert result.cdl_fit is not None

        fit = result.cdl_fit
        assert 4e-4 < fit["Cdl_F"] < 8e-4, fit["Cdl_F"]
        assert fit["r2"] > 0.98, fit["r2"]
        assert abs(fit["Cdl_F_cm2"] * 2.0 - fit["Cdl_F"]) < 1e-12
        assert abs(fit["e_mid"] + 0.575) < 1e-9

        header = _rows(result.per_cycle[0])[0]
        assert header[-1] == "j_mA_cm2"
        row = _rows(result.per_cycle[0])[1]
        assert abs(float(row[4]) - float(row[3]) * 1000.0 / 2.0) < 1e-9
        # raw current must survive untouched alongside the density column
        assert abs(float(row[3]) - (-7.58311e-05)) < 1e-11

        fit_rows = _rows(Path(tmp) / "Summary" / "Cdl_Fit.csv")
        assert len(fit_rows) == 2 and fit_rows[1][11] == "yes"

        rate_rows = _rows(Path(tmp) / "Summary" / "Cdl_Rates.csv")
        assert rate_rows[0][:3] == ["E_mid_V", "scan_rate_mV_s", "scan_rate_V_s"]
        assert [row[1] for row in rate_rows[1:]] == ["20", "30", "40"]
        per_rate = [float(row[6]) for row in rate_rows[1:]]
        assert all(abs(value - fit["Cdl_F"]) / fit["Cdl_F"] < 0.2 for value in per_rate), per_rate
        print(f"PASS export with area: Cdl={fit['Cdl_F'] * 1e6:.1f} uF "
              f"({fit['Cdl_F_cm2'] * 1e6:.1f} uF/cm2), R2={fit['r2']:.4f}")


def test_skip_cdl_flag() -> None:
    files, parsed, reports = _load()
    with tempfile.TemporaryDirectory() as tmp:
        result = export_csvs(files, parsed, tmp, reports=reports, skip_cdl=True)
        assert result.cdl == []
        print("PASS skip_cdl: no Cdl files written")


def test_placeholder_block_ignored() -> None:
    """Raw parse output (incl. the all-zero LinearSweep block) must still export 90 CV cycles."""
    parsed, reports = {}, {}
    for path in SAMPLES:
        blocks, report = parse_path(path)  # deliberately NOT filtered
        parsed[path] = blocks
        reports[path.name] = report
    assert any(len(b.data) == 30 and all(v == 0.0 for row in b.data for v in row)
               for b in parsed[SAMPLES[0]]), "sample should contain the zero placeholder"
    with tempfile.TemporaryDirectory() as tmp:
        result = export_csvs(SAMPLES, parsed, tmp, reports=reports, area_cm2=2.0, confirmed=True)
        assert len(result.per_cycle) == 90, len(result.per_cycle)
        names = [p.name for p in result.per_cycle]
        assert not any("_01_02" in n for n in names), names[:5]
        assert result.cdl_fit and result.cdl_fit["Cdl_F"] > 0, "Cdl must survive the placeholder block"
        assert any("non-CV" in w for w in result.warnings), result.warnings
        print(f"PASS placeholder block ignored: 90 cycles, "
              f"Cdl={result.cdl_fit['Cdl_F'] * 1e6:.1f} uF")


def _synthetic(rate: float, cdl: float, cycle: int, scale: float = 1.0, e_lo=-0.625, e_hi=-0.525,
               n_fwd=21, n_rev=19):
    """理想三角波 CV：正扫 +Cdl·v，回扫 −Cdl·v。scale≠1 用来伪造坏圈。"""
    from ids_parser import IDSBlock
    step = (e_hi - e_lo) / (n_fwd - 1)
    rows = []
    for i in range(n_fwd):
        e = e_lo + i * step
        rows.append([e, scale * cdl * rate, e + 0.0002])
    for i in range(n_rev):
        e = e_hi - (i + 1) * step
        rows.append([e, -scale * cdl * rate, e + 0.0002])
    return IDSBlock("syn.ids", cycle, "CyclicVoltammetry", "cv", rate, None, None, cycle,
                    str(cycle), "qr", 3, len(rows), e_lo, e_hi, e_lo, step, 1, "100mA",
                    2.0, 1, "V1", "4.1247", "x", rows)


def test_cdl_scan_rate_pairing_and_outliers() -> None:
    """扫速与 ΔI 必须一一对应；个别坏圈不能让整档 Cdl 跑偏，且要报出来。"""
    from ids_export import compute_cdl
    truth = 0.65e-3
    blocks = []
    for rate in (0.01, 0.02, 0.03, 0.04, 0.05):
        for c in range(1, 31):
            # 10 mV/s 这一档前 5 圈电流被放大 5 倍（模拟坏圈 / 首圈瞬态）
            scale = 5.0 if (rate == 0.01 and c <= 5) else 1.0
            blocks.append(_synthetic(rate, truth, c, scale))

    _, fit, means = compute_cdl(blocks, area_cm2=2.0)
    rates = [row[1] for row in means]
    halves = [row[9] * 1e3 for row in means]
    assert rates == [10.0, 20.0, 30.0, 40.0, 50.0], rates
    # x 与 y 必须来自同一档：ΔI/2 应等于 Cdl·v
    for row in means:
        assert abs(row[9] * 1e3 - truth * row[2] * 1e3) / (truth * row[2] * 1e3) < 0.02, row[:3]
    assert halves == sorted(halves), halves

    # 均值被坏圈拉走，中位数不动
    first = means[0]
    assert first[5] > 1.5 * first[9], (first[5], first[9])
    assert first[13] == 5, first[13]
    assert abs(fit["Cdl_F"] - truth) / truth < 0.02, fit["Cdl_F"]
    assert fit["fit_basis"] == "per-rate median"
    assert any("10 mV/s" in w for w in fit["warnings"]), fit["warnings"]
    print(f"PASS Cdl 配对与坏圈鲁棒：5 档 ΔI/2 单调，10 mV/s 有 {first[13]} 圈被标记，"
          f"拟合 Cdl={fit['Cdl_F'] * 1e6:.1f} uF（真值 {truth * 1e6:.0f}）")


if __name__ == "__main__":
    test_export_without_area()
    test_export_with_area_and_cdl()
    test_skip_cdl_flag()
    test_placeholder_block_ignored()
    test_cdl_scan_rate_pairing_and_outliers()
    print("All export regression tests passed.")
