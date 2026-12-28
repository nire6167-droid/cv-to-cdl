"""Three-tier CSV export + Cdl estimation for parsed Ivium .IDS blocks.

Output layout (``outdir``):

    Per_Cycle/    <file>_Cycle_01.csv ...      one numeric table per cycle
    Per_File/     <file>_All_Cycles.csv        all cycles stacked, Origin friendly
    Summary/      CV_Summary.csv               one row per cycle
                  File_Summary.csv             one row per source file
                  Cdl_Points.csv               per cycle dI at mid potential
                  Cdl_Fit.csv                  slope over scan rates (= Cdl)
    Figures/      written by the GUI, not here

Rules that follow the agreed design:

* raw current is never overwritten -- area normalisation only *adds* a
  ``j_mA_cm2`` column, and only when the electrode area is confirmed;
* Cdl is always reported in F; F/cm2 is only filled in once the area is
  confirmed (``bc_control.AreaUnit == 1`` still has to be verified by hand in
  IviumSoft before the GUI lets you confirm it).
"""
from __future__ import annotations

import csv
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional, Sequence

from ids_parser import IDSBlock, ParseReport, cv_blocks

PER_CYCLE_HEADER = ["point_index", "E_set_V", "E_meas_V", "I_A"]
PER_FILE_HEADER = ["file", "method", "scan_rate_mV_s", "cycle", "point_index", "E_set_V", "E_meas_V", "I_A"]

CYCLE_SUMMARY_HEADER = [
    "file", "sha256", "method", "technique", "scan_rate_mV_s", "cycle", "cycle_source",
    "n_points", "E_min_V", "E_max_V", "I_min_A", "I_max_A", "I_min_mA", "I_max_mA",
    "area_value", "area_unit", "area_confirmed", "start_time", "end_time", "parse_status",
]

FILE_SUMMARY_HEADER = [
    "file", "sha256", "software", "instrument_serial", "method", "technique",
    "scan_rate_mV_s", "n_blocks", "points_per_cycle", "E_start_V", "vertex1_V", "vertex2_V",
    "E_step_V", "current_range", "area_value", "area_unit", "area_confirmed",
    "start_time", "end_time", "n_skipped_blocks", "parse_status",
]

CDL_POINTS_HEADER = [
    "file", "scan_rate_mV_s", "cycle", "E_mid_V", "I_forward_A", "I_reverse_A", "delta_I_A",
]

CDL_FIT_HEADER = [
    "E_mid_V", "n_rates", "n_cycles", "slope_A_per_V_s", "intercept_A", "r_squared",
    "Cdl_F", "Cdl_uF", "Cdl_F_per_cm2", "Cdl_mF_per_cm2", "area_cm2", "area_confirmed",
]

CDL_RATES_HEADER = [
    "E_mid_V", "scan_rate_mV_s", "scan_rate_V_s", "n_cycles",
    "delta_I_mean_A", "delta_I_half_A", "Cdl_from_this_rate_F", "Cdl_from_this_rate_mF_per_cm2",
    "delta_I_median_A", "delta_I_half_median_A", "Cdl_from_median_F", "Cdl_from_median_mF_per_cm2",
    "max_deviation_pct", "n_outlier_cycles", "outlier_cycles",
]


@dataclass
class ExportResult:
    per_cycle: list[Path] = field(default_factory=list)
    per_file: list[Path] = field(default_factory=list)
    summary: list[Path] = field(default_factory=list)
    cdl: list[Path] = field(default_factory=list)
    cdl_fit: Optional[dict] = None
    warnings: list[str] = field(default_factory=list)


def fmt(value, digits: int = 10) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        if value != value or abs(value) == float("inf"):
            return ""
        return f"{value:.{digits}g}"
    return str(value)


def _write_csv(path: Path, header: Sequence[str], rows: Iterable[Sequence]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        for row in rows:
            writer.writerow([fmt(v) if not isinstance(v, str) else v for v in row])
    return path


def per_cycle_table(block: IDSBlock, area_cm2: Optional[float],
                    potential_shift: Optional[float] = None) -> tuple[list[str], list[list]]:
    header = list(PER_CYCLE_HEADER) + (["E_RHE_V"] if potential_shift else []) + (
        ["j_mA_cm2"] if area_cm2 else [])
    rows = []
    for index, values in enumerate(block.data, start=1):
        # raw layout is [E_setpoint, I, E_measured]; the tables are written
        # in physical order E_set, E_meas, I -- never silently reordered again.
        padded = list(values) + [None] * max(0, 3 - len(values))
        row = [index, padded[0], padded[2], padded[1]]
        if potential_shift:
            row.append(None if padded[2] is None else padded[2] + potential_shift)
        if area_cm2:
            row.append(padded[1] * 1000.0 / area_cm2)
        rows.append(row)
    return header, rows


def per_file_table(blocks: Sequence[IDSBlock], area_cm2: Optional[float],
                   potential_shift: Optional[float] = None) -> tuple[list[str], list[list]]:
    header = list(PER_FILE_HEADER) + (["E_RHE_V"] if potential_shift else []) + (
        ["j_mA_cm2"] if area_cm2 else [])
    rows = []
    for block in blocks:
        rate = block.scan_rate_V_s * 1000.0 if block.scan_rate_V_s is not None else None
        for index, values in enumerate(block.data, start=1):
            padded = list(values) + [None] * max(0, 3 - len(values))
            row = [block.source_file, block.method, rate, block.cycle, index,
                   padded[0], padded[2], padded[1]]
            if potential_shift:
                row.append(None if padded[2] is None else padded[2] + potential_shift)
            if area_cm2:
                row.append(padded[1] * 1000.0 / area_cm2)
            rows.append(row)
    return header, rows


def cycle_summary_table(blocks: Sequence[IDSBlock], reports: dict[str, ParseReport],
                        area_cm2: Optional[float], confirmed: bool) -> tuple[list[str], list[list]]:
    rows = []
    for block in blocks:
        report = reports.get(block.source_file)
        status = report.status if report else "ok"
        if block.cycle_source == "block_order":
            status = f"{status}; cycle from block order"
        potentials = [r[0] for r in block.data]
        currents = [r[1] for r in block.data if len(r) >= 2]
        rows.append([
            block.source_file, block.sha256[:12], block.method, block.technique,
            block.scan_rate_V_s * 1000.0 if block.scan_rate_V_s is not None else None,
            block.cycle, block.cycle_source, block.n_points,
            min(potentials) if potentials else None, max(potentials) if potentials else None,
            min(currents) if currents else None, max(currents) if currents else None,
            min(currents) * 1000 if currents else None, max(currents) * 1000 if currents else None,
            block.area_value, block.area_unit, "yes" if confirmed and area_cm2 else "no",
            block.start_time, block.end_time, status,
        ])
    return list(CYCLE_SUMMARY_HEADER), rows


def file_summary_table(blocks: Sequence[IDSBlock], reports: dict[str, ParseReport],
                       area_cm2: Optional[float], confirmed: bool) -> tuple[list[str], list[list]]:
    rows = []
    by_file: dict[str, list[IDSBlock]] = {}
    for block in blocks:
        by_file.setdefault(block.source_file, []).append(block)
    for filename, group in by_file.items():
        report = reports.get(filename)
        first = group[0]
        rows.append([
            filename, first.sha256, first.software_version_raw, first.instrument_serial,
            first.method, first.technique,
            first.scan_rate_V_s * 1000.0 if first.scan_rate_V_s is not None else None,
            len(group), ",".join(map(str, sorted({b.n_points for b in group}))),
            first.e_start_V, first.vertex1_V, first.vertex2_V, first.e_step_V, first.current_range,
            first.area_value, first.area_unit, "yes" if confirmed and area_cm2 else "no",
            group[0].start_time, group[-1].end_time,
            len(report.skipped) if report else 0,
            report.status if report else "ok",
        ])
    return list(FILE_SUMMARY_HEADER), rows


# ---------------------------------------------------------------- Cdl ------

def _median(values: Sequence[float]) -> Optional[float]:
    ordered = sorted(values)
    n = len(ordered)
    if not n:
        return None
    mid = n // 2
    return ordered[mid] if n % 2 else (ordered[mid - 1] + ordered[mid]) / 2.0


def _limbs(block: IDSBlock) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    """按电位回折点切开正扫/回扫两支。

    用实测电位（第 3 列）判断回折：设定电位是台阶，顶点处常有两三个点同值，
    ``argmax`` 只会取到第一个，回扫支就会少掉顶点、多算一点。实测电位有抖动
    反而能把真正的折返点点出来。回折点若落在首/末点，说明这一圈不是正常的
    三角波（例如从顶点起步），直接判为不可用，避免切出假的 ΔI。
    """
    n = len(block.data)
    if n < 5:
        return [], []
    setpoint = [r[0] for r in block.data]
    measured = [r[2] for r in block.data if len(r) > 2]
    series = setpoint
    if len(measured) == n:
        span_meas = max(measured) - min(measured)
        span_set = max(setpoint) - min(setpoint)
        if span_set <= 0 or span_meas > 0.5 * span_set:
            series = measured
    peak = max(range(n), key=lambda i: series[i])
    if peak <= 0 or peak >= n - 1:
        return [], []
    forward = [(series[i], block.data[i][1]) for i in range(peak + 1)]
    reverse = [(series[i], block.data[i][1]) for i in range(peak, n)]
    return forward, reverse


def _interp(points: Sequence[tuple[float, float]], target: float) -> Optional[float]:
    """在 target 处求电流：取最近的 4 个点做局部最小二乘，而不是只靠一段弦。"""
    ordered = sorted(points)
    if len(ordered) < 2:
        return None
    if target < ordered[0][0] - 1e-12 or target > ordered[-1][0] + 1e-12:
        return None
    nearest = sorted(sorted(ordered, key=lambda p: abs(p[0] - target))[:4])
    xs = [p[0] for p in nearest]
    ys = [p[1] for p in nearest]
    mx = sum(xs) / len(xs)
    my = sum(ys) / len(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return my
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    return my + slope * (target - mx)


def _linear_fit(xs: Sequence[float], ys: Sequence[float]) -> Optional[dict]:
    n = len(xs)
    if n < 2:
        return None
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    sxx = sum((x - mean_x) ** 2 for x in xs)
    if sxx == 0:
        return None
    sxy = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    slope = sxy / sxx
    intercept = mean_y - slope * mean_x
    ss_tot = sum((y - mean_y) ** 2 for y in ys)
    ss_res = sum((y - (slope * x + intercept)) ** 2 for x, y in zip(xs, ys))
    r2 = 1.0 - ss_res / ss_tot if ss_tot else 1.0
    return {"slope": slope, "intercept": intercept, "r2": r2, "n": n}


def compute_cdl(blocks: Sequence[IDSBlock], area_cm2: Optional[float] = None,
                e_mid: Optional[float] = None) -> tuple[list[list], Optional[dict], list[list]]:
    """Return (points rows, fit dict, per-rate mean rows).

    ``delta_I = I_forward - I_reverse`` at a common mid potential; the slope of
    ``delta_I / 2`` against scan rate (V/s) is Cdl in F.
    """
    usable = [b for b in cv_blocks(blocks) if b.scan_rate_V_s and len(b.data) > 3]
    if not usable:
        return [], None, []

    # 取所有循环电位窗口的交集中点：只要有一个块的窗口不同（占位块、异常曲线），
    # 全局 min/max 的中点就会落到窗口外，插值全失败、Cdl 静默为空。
    lows = [min(r[0] for r in b.data) for b in usable]
    highs = [max(r[0] for r in b.data) for b in usable]
    lo, hi = max(lows), min(highs)
    if lo < hi:
        target = e_mid if e_mid is not None else (lo + hi) / 2.0
    else:
        all_e = [r[0] for b in usable for r in b.data]
        target = e_mid if e_mid is not None else (min(all_e) + max(all_e)) / 2.0

    points: list[list] = []
    for block in usable:
        forward, reverse = _limbs(block)
        i_f = _interp(forward, target)
        i_r = _interp(reverse, target)
        if i_f is None or i_r is None:
            continue
        points.append([
            block.source_file, block.scan_rate_V_s * 1000.0, block.cycle,
            target, i_f, i_r, i_f - i_r,
        ])

    if not points:
        return [], None, []

    grouped: dict[float, list[list]] = {}
    for row in points:
        grouped.setdefault(round(row[1], 9), []).append(row)
    rates_mV = sorted(grouped)

    outlier_pct = 0.25
    mean_rows: list[list] = []
    medians: list[float] = []
    warnings: list[str] = []
    outliers_all: list[str] = []
    for rate_mV in rates_mV:
        rows = grouped[rate_mV]
        values = [r[6] for r in rows]
        rate_v = rate_mV / 1000.0
        mean_i = sum(values) / len(values)
        med_i = _median(values)
        cdl_mean = (mean_i / 2.0) / rate_v if rate_v else None
        cdl_med = (med_i / 2.0) / rate_v if rate_v else None
        worst = max(abs(v - med_i) for v in values) if med_i else 0.0
        spread_pct = (worst / abs(med_i) * 100.0) if med_i else float("inf")
        bad = [r for r in rows if med_i and abs(r[6] - med_i) > outlier_pct * abs(med_i)]
        bad_cycles = ";".join(
            f"{(r[0].split(chr(92))[-1])}:cycle {r[2]}" for r in sorted(bad, key=lambda r: -abs(r[6] - med_i))[:6]
        )
        medians.append(med_i)
        mean_rows.append([
            target, rate_mV, rate_v, len(rows), mean_i, mean_i / 2.0, cdl_mean,
            # 归一化统一用 mF/cm²：286 µF/cm² = 0.286 mF/cm²，写 µF 容易读错一个量级
            (cdl_mean / area_cm2 * 1000.0) if (cdl_mean is not None and area_cm2) else None,
            med_i, med_i / 2.0, cdl_med,
            (cdl_med / area_cm2 * 1000.0) if (cdl_med is not None and area_cm2) else None,
            round(spread_pct, 1), len(bad), bad_cycles,
        ])
        if spread_pct > 25.0:
            warnings.append(
                f"{rate_mV:g} mV/s：{len(rows)} 圈里 ΔI 最大偏离中位数 {spread_pct:.0f}%"
                f"（{len(bad)} 圈超 25%：{bad_cycles}）。该档已改用中位数，建议先看这些圈的原始 CV。")
            outliers_all.append(f"{rate_mV:g} mV/s")

    # ΔI/2 必须随扫速单调增；不单调说明某档抽取向有问题，不能直接当 Cdl 用
    for a, b in zip(rates_mV, rates_mV[1:]):
        ma = mean_rows[rates_mV.index(a)][9]
        mb = mean_rows[rates_mV.index(b)][9]
        if ma is not None and mb is not None and mb <= ma:
            warnings.append(
                f"非单调：{b:g} mV/s 的 ΔI/2（{mb * 1e3:.4f} mA）不大于 {a:g} mV/s"
                f"（{ma * 1e3:.4f} mA），这两档至少有一档的提取结果不可信。")

    fit = _linear_fit([r / 1000.0 for r in rates_mV], [m / 2.0 for m in medians])
    if fit is None:
        return points, None, mean_rows

    cdl_f = fit["slope"]
    fit.update({
        "e_mid": target,
        "n_cycles": len(points),
        "n_rates": len(rates_mV),
        "Cdl_F": cdl_f,
        "Cdl_F_cm2": cdl_f / area_cm2 if area_cm2 else None,
        "area_cm2": area_cm2,
        "fit_basis": "per-rate median",
        "warnings": warnings,
        "outlier_rates": outliers_all,
    })
    return points, fit, mean_rows


def cdl_tables(points: Sequence[Sequence], fit: Optional[dict], rates: Sequence[Sequence],
               area_cm2: Optional[float], confirmed: bool) -> list[tuple[Path, list[str], list]]:
    fit_row = []
    if fit:
        fit_row.append([
            fit["e_mid"], fit["n_rates"], fit["n_cycles"], fit["slope"], fit["intercept"],
            fit["r2"], fit["Cdl_F"], fit["Cdl_F"] * 1e6,
            fit["Cdl_F_cm2"] if confirmed else None,
            fit["Cdl_F_cm2"] * 1000.0 if confirmed and fit["Cdl_F_cm2"] else None,
            area_cm2 if confirmed else None, "yes" if confirmed and area_cm2 else "no",
        ])
    rate_rows = [
        [row[0], row[1], row[2], row[3], row[4], row[5], row[6],
         row[7] if confirmed else None,
         row[8], row[9], row[10], row[11] if confirmed else None,
         row[12], row[13], row[14]]
        for row in rates
    ]
    return [
        (Path("Cdl_Rates.csv"), list(CDL_RATES_HEADER), rate_rows),
        (Path("Cdl_Points.csv"), list(CDL_POINTS_HEADER), list(points)),
        (Path("Cdl_Fit.csv"), list(CDL_FIT_HEADER), fit_row),
    ]


# ------------------------------------------------------------- orchestrate --

def export_csvs(files: Sequence[Path], parsed: dict[Path, list[IDSBlock]],
                outdir: Path | str, *, area_cm2: Optional[float] = None,
                confirmed: bool = False, skip_cdl: bool = False, potential_shift: Optional[float] = None,
                reports: Optional[dict[str, ParseReport]] = None) -> ExportResult:
    outdir = Path(outdir)
    result = ExportResult()
    reports = reports or {}
    effective_area = area_cm2 if confirmed else None

    used_names: set[str] = set()
    skipped_non_cv = 0
    for path in files:
        raw_blocks = parsed.get(path, [])
        blocks = cv_blocks(raw_blocks)
        skipped_non_cv += len(raw_blocks) - len(blocks)
        if not blocks:
            continue
        stem = path.stem

        for ordinal, block in enumerate(blocks, start=1):
            index = block.cycle if block.cycle is not None else ordinal
            name = f"{stem}_Cycle_{index:02d}.csv"
            if name in used_names:
                name = f"{stem}_Cycle_{index:02d}_{ordinal:02d}.csv"
            used_names.add(name)
            header, rows = per_cycle_table(block, effective_area, potential_shift)
            result.per_cycle.append(_write_csv(outdir / "Per_Cycle" / name, header, rows))

        header, rows = per_file_table(blocks, effective_area, potential_shift)
        result.per_file.append(
            _write_csv(outdir / "Per_File" / f"{stem}_All_Cycles.csv", header, rows))

    all_blocks = [b for path in files for b in cv_blocks(parsed.get(path, []))]
    if skipped_non_cv:
        result.warnings.append(
            f"Skipped {skipped_non_cv} non-CV block(s) (e.g. all-zero LinearSweep placeholders) "
            "when writing CSVs, summaries and Cdl.")

    header, rows = cycle_summary_table(all_blocks, reports, effective_area, confirmed)
    result.summary.append(_write_csv(outdir / "Summary" / "CV_Summary.csv", header, rows))

    header, rows = file_summary_table(all_blocks, reports, effective_area, confirmed)
    result.summary.append(_write_csv(outdir / "Summary" / "File_Summary.csv", header, rows))

    points, fit, means = (None, None, None) if skip_cdl else compute_cdl(all_blocks, area_cm2=effective_area)
    if points:
        for relative, header, rows in cdl_tables(points, fit, means, effective_area, confirmed):
            result.cdl.append(_write_csv(outdir / "Summary" / relative, header, rows))
        if fit:
            result.warnings.extend(fit.get("warnings") or [])
    else:
        if not skip_cdl:
            result.warnings.append(
                "Cdl skipped: no block had usable forward/reverse limbs at a common potential.")

    if confirmed and area_cm2 is None:
        result.warnings.append("Area marked confirmed but no numeric area value was supplied; F/cm2 left empty.")
    if not confirmed:
        result.warnings.append("Area not confirmed: only raw I_A is written, j_mA_cm2 and F/cm2 are left empty.")

    result.cdl_fit = fit
    return result

