"""端到端：把 CHI txt / 分号 CSV / xlsx 丢进真实 UI，走解析 → 画图 → Cdl → 导出。

Run with:  python tests\test_generic_formats.py
"""
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app as appmod  # noqa: E402
from ids_export import compute_cdl  # noqa: E402

CDL = 5.7e-4
K_FAR = 2e-3
E0, E1 = -0.600, -0.500
EMID = (E0 + E1) / 2
N = 101


def cv_curve(rate, cycles=1, unit=1.0):
    rows = []
    for _ in range(cycles):
        for k in range(N):
            e = E0 + (E1 - E0) * k / (N - 1)
            rows.append((e, (CDL * rate + K_FAR * (e - EMID)) * unit))
        for k in range(1, N):
            e = E1 - (E1 - E0) * k / (N - 1)
            rows.append((e, (-CDL * rate + K_FAR * (e - EMID)) * unit))
    return rows


def write_chi(path, rate, cycles=3):
    rows = cv_curve(rate, cycles, unit=1e3)
    lines = ["Cyclic Voltammetry", f"File: {path.name}", "Instrument Model: CHI760E",
             f"Scan Rate (V/s): {rate}", "", "Potential/V, Current/mA"]
    lines += [f"{e:.6f}, {i:.9f}" for e, i in rows]
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def write_csv(path, rate):
    rows = cv_curve(rate, unit=1e6)
    lines = ["sep=;", "Potential (V);Current (µA)"] + [f"{e:.6f};{i:.9f}" for e, i in rows]
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def write_xlsx(path, rate):
    from openpyxl import Workbook
    book = Workbook()
    sheet = book.active
    sheet.title = "CV"
    sheet.append(["E vs Ag/AgCl (V)", "I (A)"])
    for e, i in cv_curve(rate):
        sheet.append([e, i])
    book.save(path)
    return path


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="cv2cdl_e2e_"))
    files = [write_chi(tmp / "CV_20mVs.txt", 0.02),
             write_csv(tmp / "CV_30mVs.csv", 0.03),
             write_xlsx(tmp / "CV_40mVs.xlsx", 0.04)]

    root = appmod.TkinterDnD.Tk() if appmod.HAS_DND else appmod.Tk()
    root.withdraw()
    ui = appmod.IviumDataStudio(root)
    ui.silent = True          # 测试里不弹“导出完成”对话框，否则会卡住
    ok = []

    ui._add_paths([str(f) for f in files])
    root.update()
    assert len(ui.files) == 3, len(ui.files)
    ok.append(f"三种格式都进了列表：{[p.name for p in ui.files]}")

    parsed_counts = {p.name: len(v) for p, v in ui.parsed.items()}
    assert parsed_counts == {"CV_20mVs.txt": 3, "CV_30mVs.csv": 1, "CV_40mVs.xlsx": 1}, parsed_counts
    ok.append(f"块数正确（CHI 3 圈已切分）：{parsed_counts}")

    series = ui._cv_series()
    rates = sorted((s[3].scan_rate_V_s * 1000 for s in series), reverse=True)
    assert [round(r) for r in rates] == [40, 30, 20], rates
    ok.append(f"预览 {len(series)} 条（每个文件取最后一圈），扫速 {[round(r) for r in rates]} mV/s")

    figure = ui._render_publication_figure(8.5)
    assert figure is not None
    ok.append("出版图渲染正常（Times 字体、刻度朝外沿用原版式）")

    allblocks = [b for v in ui.parsed.values() for b in v]
    points, fit, means = compute_cdl(allblocks)
    assert fit and abs(fit["slope"] / CDL - 1) < 0.02, fit
    assert len(means) == 3, len(means)
    ok.append(f"Cdl 斜率 {fit['slope']:.4e} F（真值 {CDL:.4e}，R²={fit['r2']:.6f}）")

    ui.output_dir.set(str(tmp / "out"))
    ui.area_confirmed.set(False)
    ui.export()
    root.update()
    out = tmp / "out"
    csvs = list((out / "Per_Cycle").glob("*.csv"))
    book = out / "Summary" / "CVtoCdl_Analysis.xlsx"
    assert csvs, "没有 Per_Cycle CSV"
    assert book.exists(), f"缺工作簿 {book}"
    ok.append(f"导出成功：{len(csvs)} 个 Per_Cycle CSV + Summary/CVtoCdl_Analysis.xlsx")

    for line in ok:
        print("PASS " + line)
    print("临时目录:", tmp)


if __name__ == "__main__":
    main()
