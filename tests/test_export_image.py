"""出版图与剪贴板导出的回归测试（会短暂创建并隐藏 Tk 窗口）。

Run with:  python tests\test_export_image.py
"""
from pathlib import Path
import ctypes
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import matplotlib
from matplotlib import font_manager

import app as appmod  # noqa: E402

SAMPLES = sorted((ROOT / "sample_data").glob("*.ids"))


def test_font() -> None:
    path = font_manager.findfont("Times New Roman", fallback_to_default=False)
    assert "times" in path.lower(), path
    assert matplotlib.rcParams["font.serif"][0] == "Times New Roman"
    assert matplotlib.rcParams["xtick.direction"] == "out"
    assert matplotlib.rcParams["legend.frameon"] is False
    print(f"PASS 字体：{Path(path).name}；刻度朝外、图例无边框")


def test_figure_and_clipboard() -> None:
    root = appmod.TkinterDnD.Tk() if appmod.HAS_DND else appmod.Tk()
    root.withdraw()
    ui = appmod.IviumDataStudio(root)
    ui._add_paths([str(p) for p in SAMPLES])
    root.update()
    series = ui._cv_series()
    assert len(series) == 3, len(series)
    rates = [s[3].scan_rate_V_s * 1000 for s in series]
    assert rates == sorted(rates, reverse=True), rates
    print(f"PASS 预览曲线 {len(series)} 条，按扫速从高到低 {'/'.join(f'{r:g}' for r in rates)} mV/s")

    # 出版尺寸图 + 落盘
    for width_cm, name in ((8.5, "single"), (17.5, "double")):
        figure = ui._render_publication_figure(width_cm)
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / "cv.png"
            pdf = Path(tmp) / "cv.pdf"
            figure.savefig(png, dpi=600, facecolor="white")
            figure.savefig(pdf, format="pdf", facecolor="white")
            assert png.stat().st_size > 20000, png.stat().st_size
            assert pdf.read_bytes()[:4] == b"%PDF"
            # 不裁剪保存：8.5 cm @600 dpi 应正好 ≈ 2008 px 宽
            import struct
            with png.open("rb") as fh:
                head = fh.read(26)
            width_px = struct.unpack(">I", head[16:20])[0]
            height_px = struct.unpack(">I", head[20:24])[0]
            expect = width_cm / 2.54 * 600
            assert abs(width_px - expect) <= 2, (width_px, expect)
            print(f"PASS {name} 版：{width_cm:g} cm → {width_px}×{height_px} px @600 dpi，PDF 正常")

    # 剪贴板：图像（CF_DIB）与数据（文本）
    ui.copy_figure()
    assert ctypes.windll.user32.IsClipboardFormatAvailable(8), "剪贴板里没有 CF_DIB"
    print("PASS 复制图片：剪贴板已有 CF_DIB，可直接粘到 Word/PPT")

    ui.copy_data()
    text = root.clipboard_get()
    lines = text.splitlines()
    assert lines[0].startswith("file\tcycle\tscan_rate_mV_s"), lines[0]
    assert len(lines) == 1 + 3 * 40, len(lines)
    print(f"PASS 复制数据：{len(lines) - 1} 行 TSV（3 条曲线 × 40 点）")

    # 坐标自适应：CV 图横向必须贴合数据（不留白），单个坏圈也不能把纵轴拉平
    fig_cv = ui._render_publication_figure(8.5)
    ax_cv = fig_cv.axes[0]
    xs = [v for _, x, _, _ in series for v in x]
    x_lo, x_hi = ax_cv.get_xlim()
    data_span = max(xs) - min(xs)
    assert min(xs) - x_lo < 0.12 * data_span, (x_lo, min(xs))
    assert x_hi - max(xs) < 0.12 * data_span, (x_hi, max(xs))
    print(f"PASS CV 坐标自适应：x {x_lo:.4f}–{x_hi:.4f} V，数据 {min(xs):.4f}–{max(xs):.4f} V")

    lo_, hi_, cut = appmod._robust_range([0.006, 0.007, 0.008, 0.009, 0.010, 0.011, 1.83])
    assert cut == 1 and hi_ < 0.05, (lo_, hi_, cut)
    lo2, hi2, cut2 = appmod._robust_range([0.006, 0.007, 0.008, 0.009, 0.010, 0.011])
    assert cut2 == 0 and lo2 < 0.006 and hi2 > 0.011, (lo2, hi2, cut2)
    print("PASS 离群抑制：1.83 的单点被排除，正常离散不裁")

    # 右键分发：只有 button==3 才弹菜单
    opened = []
    original = ui._plot_context_menu
    ui._plot_context_menu = lambda event=None: opened.append(event)

    class FakeEvent:
        def __init__(self, button):
            self.button = button
            self.guiEvent = None

    ui._canvas_button_press(FakeEvent(1))
    assert not opened, "左键不应弹菜单"
    ui._canvas_button_press(FakeEvent(3))
    assert len(opened) == 1, "右键应弹菜单"
    ui._plot_context_menu = original
    print("PASS 右键分发：左键不弹、右键弹一次")

    # 导出时 Excel 里必须带图片
    from openpyxl import load_workbook
    ui.silent = True
    with tempfile.TemporaryDirectory() as tmp:
        ui.output_dir.set(tmp)
        ui.fig_stem.set("Fig_test")
        ui.export()
        book = load_workbook(Path(tmp) / "Summary" / "CVtoCdl_Analysis.xlsx")
        assert "Figures" in book.sheetnames, book.sheetnames
        images = book["Figures"]._images
        assert len(images) == 2, len(images)
        widths = [round(img.anchor.ext.cx / 9525) for img in images]
        assert all(w == 800 for w in widths), widths
        rows = sorted(img.anchor._from.row for img in images)
        assert rows[1] - rows[0] > 20, rows

        # 同尺寸同比例下，CV 图与 Cdl 图导出画布必须像素级一致（拼图才等宽等高）
        import struct
        dims = {}
        for png in sorted((Path(tmp) / "Figures").glob("*.png")):
            with png.open("rb") as fh:
                head = fh.read(26)
            dims[png.name] = struct.unpack(">II", head[16:24])
        cv_dims = dims["Fig_test.png"]
        cdl_dims = dims["Cdl_Fit.png"]
        assert cv_dims == cdl_dims, (cv_dims, cdl_dims)
        ratio = cv_dims[1] / cv_dims[0]
        assert abs(ratio - ui._current_ratio()) < 0.01, (ratio, ui._current_ratio())
        print(f"PASS 画布一致：CV 与 Cdl 均 {cv_dims[0]}×{cv_dims[1]} px，比例 {ratio:.3f}（设置 {ui.fig_ratio.get()}）")
    print("PASS Excel 内嵌图片：Figures 页 2 张（800 px 宽，互不重叠）")

    # 电位校正到 RHE：Hg/HgO(1 M KOH) + pH 14 → +0.098 + 0.0592×14 = +0.9268 V
    ui.ref_mode.set("Hg/HgO（1 M KOH，E°=0.098 V）")
    ui.ph_value.set("14")
    shift, desc = ui._rhe_shift()
    assert abs(shift - (0.098 + 0.0592 * 14)) < 1e-9, shift
    raw = ui._raw_x(series[0][3])
    corrected = ui._x_values(series[0][3])
    assert all(abs((c - r) - shift) < 1e-9 for c, r in zip(corrected, raw)), "横轴未按 shift 平移"
    xlabel, _ = ui._axis_labels()
    assert "RHE" in xlabel, xlabel
    print(f"PASS 电位校正：{desc}；横轴 {min(corrected):.3f}–{max(corrected):.3f} V vs RHE，标签 {xlabel}")

    # 导出带 E_RHE_V 列，原始 E_meas_V 不动
    with tempfile.TemporaryDirectory() as tmp:
        ui.output_dir.set(tmp)
        ui.fig_stem.set("Fig_rhe")
        ui.export()
        csv_path = sorted((Path(tmp) / "Per_Cycle").glob("*.csv"))[0]
        header = csv_path.read_text(encoding="utf-8").splitlines()[0].split(",")
        assert "E_RHE_V" in header and "E_meas_V" in header, header
        first = csv_path.read_text(encoding="utf-8").splitlines()[1].split(",")
        e_meas = float(first[header.index("E_meas_V")])
        e_rhe = float(first[header.index("E_RHE_V")])
        assert abs((e_rhe - e_meas) - shift) < 1e-6, (e_meas, e_rhe, shift)
        print(f"PASS CSV 附列：E_RHE_V = E_measV {e_meas:.4f} {shift:+.4f} = {e_rhe:.4f} V；原始列保留")

    ui.ref_mode.set("不校正（原始 Ivium 电位）")

    # 自定义图页「宽×高 cm」：照抄 Origin/期刊尺寸（8.6 × 6.7 为例）
    assert appmod.parse_page_size("8.6×6.7") == (8.6, 6.7)
    assert appmod.parse_page_size("8.6 x 6.7") == (8.6, 6.7)
    assert appmod.parse_page_size("8,6*6,7") == (8.6, 6.7)
    assert appmod.parse_page_size("8.6cm 6.7cm") == (8.6, 6.7)
    assert appmod.parse_page_size("") is None and appmod.parse_page_size("abc") is None
    ui.page_custom.set("8.6×6.7")
    w_cm, h_cm = ui._page_size_cm()
    assert (w_cm, h_cm) == (8.6, 6.7), (w_cm, h_cm)
    assert abs(ui._current_ratio() - 6.7 / 8.6) < 1e-9
    page_fig = ui._render_publication_figure(w_cm)
    fin = page_fig.get_size_inches()
    assert abs(fin[0] * 2.54 - 8.6) < 1e-6 and abs(fin[1] * 2.54 - 6.7) < 1e-6, fin
    ui.page_custom.set("")
    assert abs(ui._current_ratio() - appmod.PUB_RATIOS[ui.fig_ratio.get()]) < 1e-9
    print(f"PASS 自定义图页：8.6×6.7 cm（比例 {6.7 / 8.6:.4f}）出图画布一致；清空后回到下拉比例")

    # Cdl 拟合图与 CV 同版式：可调尺寸/比例/刻度/图例/坐标；预览只放大磅值不改版式
    from ids_export import compute_cdl
    from ids_export import cv_blocks as _cvb
    blocks = [b for p in ui.files for b in _cvb(ui.parsed.get(p, []))]
    pts, cdl_fit, mns = compute_cdl(blocks, area_cm2=2.0)
    kw = dict(title="Cdl fit", ticks=4, legend_loc="lower right", ylim=(0.005, 0.015),
              show_cycles=False, grid=True)
    pub = ui._render_cdl_figure(pts, mns, cdl_fit, 500.0, r"mA cm$^{-2}$", 8.5, **kw)
    win, hin = pub.get_size_inches()
    assert abs(win * 2.54 - 8.5) < 1e-6, win
    assert abs(hin / win - ui._current_ratio()) < 1e-6, (win, hin)
    ax = pub.axes[0]
    assert ax.get_ylim() == (0.005, 0.015), ax.get_ylim()
    assert ax.get_title() == "Cdl fit", ax.get_title()
    assert ax.get_legend()._loc == 4, ax.get_legend()._loc
    assert len(ax.get_lines()) == 2, len(ax.get_lines())   # 关掉逐圈点 → 中位数 + 拟合线
    assert any(g.get_visible() for g in ax.get_xgridlines()), "网格未生效"
    prev = ui._render_cdl_figure(pts, mns, cdl_fit, 500.0, r"mA cm$^{-2}$", 8.5,
                                 font_scale=2.5, **kw)
    pwin, phin = prev.get_size_inches()
    assert abs(pwin / win - 2.5) < 1e-6 and abs(phin / hin - 2.5) < 1e-6, (pwin, phin)
    assert abs(prev.axes[0].xaxis.label.get_fontsize() - 8.5 * 2.5) < 1e-6
    print(f"PASS Cdl 版式可调：8.5 cm×{ui._current_ratio():.2f} → {win * 2.54:.2f}×{hin * 2.54:.2f} cm，"
          f"手动纵轴/图题/图例/网格生效；预览缩放 2.5× 只放大磅值")

    root.destroy()


if __name__ == "__main__":
    test_font()
    test_figure_and_clipboard()
    print("All figure/clipboard tests passed.")




