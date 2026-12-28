"""生成几份“其它工作站格式”的示例数据，放在 sample_data\other_formats 里，
方便用户拿自己的 CHI 文件对照、也方便自测。

Run:  python tools\make_generic_samples.py
"""
from pathlib import Path

import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

CDL = 5.7e-4
K_FAR = 2e-3
E0, E1 = -0.600, -0.500
EMID = (E0 + E1) / 2
N = 101
OUT = ROOT / "sample_data" / "other_formats"


def curve(rate, cycles=3, unit=1.0):
    rows = []
    for _ in range(cycles):
        for k in range(N):
            e = E0 + (E1 - E0) * k / (N - 1)
            rows.append((e, (CDL * rate + K_FAR * (e - EMID)) * unit))
        for k in range(1, N):
            e = E1 - (E1 - E0) * k / (N - 1)
            rows.append((e, (-CDL * rate + K_FAR * (e - EMID)) * unit))
    return rows


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for rate_mv, name in ((20, "CHI_CV_20mVs.txt"), (30, "CHI_CV_30mVs.txt"), (40, "CHI_CV_40mVs.txt")):
        rate = rate_mv / 1000.0
        lines = ["Cyclic Voltammetry", f"File: {name}", "Instrument Model: CHI760E",
                 "Date: 2026/12/27", f"Scan Rate (V/s): {rate}", "",
                 "Potential/V, Current/mA"]
        lines += [f"{e:.6f}, {i:.9f}" for e, i in curve(rate, cycles=3, unit=1e3)]
        (OUT / name).write_text("\n".join(lines), encoding="utf-8")

    # 通用 Excel：一档 20 mV/s，电流用 A
    from openpyxl import Workbook
    book = Workbook()
    sheet = book.active
    sheet.title = "CV"
    sheet.append(["E vs Ag/AgCl (V)", "I (A)"])
    for e, i in curve(0.020):
        sheet.append([round(e, 6), i])
    book.save(OUT / "generic_CV_20mVs.xlsx")

    # 通用 CSV（分号 + µA 单位，文件名带扫速）
    rows = curve(0.020, cycles=1, unit=1e6)
    text = "Potential (V);Current (µA)\n" + "\n".join(f"{e:.6f};{i:.9f}" for e, i in rows)
    (OUT / "generic_20mV_s.csv").write_text(text, encoding="utf-8")
    print("已写入:", OUT)


if __name__ == "__main__":
    main()
