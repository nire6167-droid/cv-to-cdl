"""渲染检查：用真实样本生成 CV 叠图与 Cdl 图，检查自适应坐标是否贴合数据。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ids_parser import parse_path, cv_blocks
from ids_export import compute_cdl
import app as appmod


def main(out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    sample = Path(r"F:\下载\IviumDataStudio_Windows_Project_v0.1.0\IviumDataStudio\sample_data")
    paths = sorted(sample.glob("*.ids"))
    all_blocks, series = [], []
    for p in paths:
        blocks, _ = parse_path(p)
        cvb = cv_blocks(blocks)
        all_blocks.extend(cvb)
        last = cvb[-1]
        xs = [row[2] for row in last.data]
        ys = [row[1] * 1000 for row in last.data]
        series.append((f"{last.scan_rate_V_s * 1000:g} mV s$^{{-1}}$", xs, ys, last))

    series.sort(key=lambda item: -item[3].scan_rate_V_s)
    print("series:", [(s[0], round(min(s[1]), 4), round(max(s[1]), 4),
                       round(min(s[2]), 4), round(max(s[2]), 4)) for s in series])

    ui = appmod.IviumDataStudio.__new__(appmod.IviumDataStudio)
    from tkinter import Tk
    ui.root = Tk()
    ui.root.withdraw()
    ui.fig_title = appmod.StringVar(value="")
    ui.x_axis = appmod.StringVar(value="实测电位（第3列）")
    ui.y_mode = appmod.StringVar(value="mA")
    ui.current_unit = appmod.StringVar(value="mA")
    ui.cycles_mode = appmod.StringVar(value="last")
    fig = appmod.Figure(figsize=(8.5 / 2.54, 8.5 * 0.72 / 2.54))
    ax = fig.add_subplot(111)
    appmod.IviumDataStudio._draw_cv(ui, fig, ax, series)
    print("cv xlim:", [round(v, 4) for v in ax.get_xlim()],
          "ylim:", [round(v, 4) for v in ax.get_ylim()])
    fig.savefig(out_dir / "check_cv.png", dpi=600)
    fig.savefig(out_dir / "check_cv_preview.png", dpi=150)

    points, fit, means = appmod.compute_cdl(all_blocks, area_cm2=2)
    cdl = appmod.IviumDataStudio._render_cdl_figure(ui, points, means, fit, 1000.0 / 2, "mA·cm$^{-2}$", 8.5)
    ax2 = cdl.axes[0]
    print("cdl xlim:", [round(v, 2) for v in ax2.get_xlim()],
          "ylim:", [round(v, 4) for v in ax2.get_ylim()])
    cdl.savefig(out_dir / "check_cdl.png", dpi=600)
    cdl.savefig(out_dir / "check_cdl_preview.png", dpi=150)
    ui.root.destroy()


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else r"C:\Users\李世民\AppData\Local\Temp\ivium_check"))
