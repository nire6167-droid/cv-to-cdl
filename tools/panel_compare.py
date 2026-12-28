"""拼版对照：同一出版尺寸 + 同一比例下，CV 图与 Cdl 图的画布是否完全一致。"""
import sys
from pathlib import Path

PROJ = Path(r"F:\下载\IviumDataStudio_Windows_Project_v0.1.0\IviumDataStudio")
sys.path.insert(0, str(PROJ))

from PIL import Image  # noqa: E402

import app as appmod  # noqa: E402
from ids_export import compute_cdl  # noqa: E402
from ids_parser import cv_blocks, parse_path  # noqa: E402

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else r"C:\Users\李世民\AppData\Local\Temp\ivium_panels")
RATIO_KEY = sys.argv[2] if len(sys.argv) > 2 else "4 : 3"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    sample = PROJ / "sample_data"
    blocks_all, series = [], []
    for p in sorted(sample.glob("*.ids")):
        cvb = cv_blocks(parse_path(p)[0])
        blocks_all.extend(cvb)
        last = cvb[-1]
        series.append((f"{last.scan_rate_V_s * 1000:g} mV s$^{{-1}}$",
                       [r[2] for r in last.data], [r[1] * 1000 for r in last.data], last))
    series.sort(key=lambda item: -item[3].scan_rate_V_s)

    root = appmod.TkinterDnD.Tk() if appmod.HAS_DND else appmod.Tk()
    root.withdraw()
    ui = appmod.IviumDataStudio(root)
    ui.silent = True
    ui._add_paths([str(p) for p in sorted(sample.glob("*.ids"))])
    root.update()
    ui.fig_ratio.set(RATIO_KEY)
    ratio = ui._current_ratio()
    width_cm = 8.5

    cv_fig = ui._render_publication_figure(width_cm)
    points, fit, means = compute_cdl(blocks_all, area_cm2=2)
    cdl_fig = ui._render_cdl_figure(points, means, fit, 1000.0 / 2, r"mA cm$^{-2}$", width_cm)

    paths = []
    for fig, name in ((cv_fig, "cv"), (cdl_fig, "cdl")):
        p = OUT / f"{name}_{RATIO_KEY.replace(' ', '')}.png"
        fig.savefig(p, dpi=600, facecolor="white")
        paths.append(p)
    root.destroy()

    imgs = [Image.open(p) for p in paths]
    print("ratio", ratio, "canvas px", [im.size for im in imgs])
    # 缩到同高并排，模拟拼图版面
    target_h = 700
    scaled = [im.resize((round(im.width * target_h / im.height), target_h), Image.LANCZOS) for im in imgs]
    sheet = Image.new("RGB", (sum(i.width for i in scaled) + 30, target_h), "white")
    x = 0
    for im in scaled:
        sheet.paste(im, (x, 0))
        x += im.width + 30
    Out = OUT / f"panels_{RATIO_KEY.replace(' ', '')}.png"
    sheet.save(Out)
    print("sheet", Out, sheet.size)


if __name__ == "__main__":
    main()

