"""用真实样本重生成 demo 目录下的出版级 CV/Cdl 图（v0.5.4 自适应坐标）。"""
import sys
from pathlib import Path

PROJ = Path(r"F:\下载\IviumDataStudio_Windows_Project_v0.1.0\IviumDataStudio")
sys.path.insert(0, str(PROJ))

import app as appmod  # noqa: E402
from ids_parser import parse_path, cv_blocks  # noqa: E402
from ids_export import compute_cdl  # noqa: E402


def main(out_root: Path):
    sample = PROJ / "sample_data"
    blocks_all, series = [], []
    for p in sorted(sample.glob("*.ids")):
        cvb = cv_blocks(parse_path(p)[0])
        blocks_all.extend(cvb)
        last = cvb[-1]
        series.append((f"{last.scan_rate_V_s * 1000:g} mV s$^{{-1}}$",
                       [r[2] for r in last.data],
                       [r[1] * 1000 for r in last.data], last))
    series.sort(key=lambda item: -item[3].scan_rate_V_s)

    root = appmod.TkinterDnD.Tk() if appmod.HAS_DND else appmod.Tk()
    root.withdraw()
    ui = appmod.IviumDataStudio(root)
    ui.silent = True

    fig_dir = out_root / "Figures"
    fig_dir.mkdir(parents=True, exist_ok=True)

    cv_fig = appmod.Figure(figsize=(8.5 / 2.54, 8.5 * ui._current_ratio() / 2.54))
    ax = cv_fig.add_subplot(111)
    appmod.IviumDataStudio._draw_cv(ui, cv_fig, ax, series)
    for suffix, kw in ((".png", dict(dpi=600)), (".pdf", dict(format="pdf"))):
        cv_fig.savefig(fig_dir / f"Fig2_CV_20-30-40mVs{suffix}", 
                       facecolor="white", **kw)
    print("cv limits", [round(v, 4) for v in ax.get_xlim()], [round(v, 4) for v in ax.get_ylim()])

    points, fit, means = compute_cdl(blocks_all, area_cm2=2)
    cdl_fig = appmod.IviumDataStudio._render_cdl_figure(ui, points, means, fit, 1000.0,
                                                        "mA", 8.5)
    ax2 = cdl_fig.axes[0]
    for suffix, kw in ((".png", dict(dpi=600)), (".pdf", dict(format="pdf"))):
        cdl_fig.savefig(fig_dir / f"Cdl_Fit{suffix}", 
                        facecolor="white", **kw)
    print("cdl limits", [round(v, 2) for v in ax2.get_xlim()], [round(v, 4) for v in ax2.get_ylim()])
    root.destroy()


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1
         else Path(r"F:\下载\IviumDataStudio_Windows_Project_v0.1.0\Ivium_Analysis_demo"))


