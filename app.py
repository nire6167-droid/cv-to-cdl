from __future__ import annotations

import csv
import io
import math
import os
import statistics
import sys
import time
import traceback
from pathlib import Path
from tkinter import (BooleanVar, IntVar, Label, Menu, StringVar, Tk, Toplevel, filedialog,
                     messagebox, ttk)
from tkinter.scrolledtext import ScrolledText

import matplotlib
matplotlib.use("TkAgg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.ticker import MaxNLocator
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
# 下面三个 backend 只在 savefig(format=...) 时按需导入，PyInstaller 静态分析看不到，
# 必须在模块顶层显式导入，否则打包后存 PDF/SVG 会报 No module named backend_pdf。
import matplotlib.backends.backend_agg  # noqa: F401
import matplotlib.backends.backend_pdf  # noqa: F401
import matplotlib.backends.backend_svg  # noqa: F401
from matplotlib.figure import Figure
from openpyxl import Workbook
from openpyxl.chart import Reference, ScatterChart, Series
from openpyxl.chart.trendline import Trendline
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from openpyxl.drawing.image import Image as XLImage

from ids_export import (compute_cdl, cycle_summary_table, export_csvs, file_summary_table,
                        fmt, per_file_table)
from ids_parser import IDSBlock, ParseReport, cv_blocks, parse_path
from generic_io import EXCEL_SUFFIXES, TEXT_SUFFIXES, load_generic

try:  # 拖拽依赖 tkdnd；缺包时软件照常可用，只是没有拖拽
    from tkinterdnd2 import DND_FILES, TkinterDnD
    HAS_DND = True
except Exception:  # pragma: no cover - 环境相关
    DND_FILES = None
    TkinterDnD = None
    HAS_DND = False

APP_NAME = "CV to Cdl"
APP_VERSION = "0.7.0"

# 能导入的扩展名：Ivium 原始 .ids，以及辰华 CHI / 其它工作站导出的文本与表格
DATA_SUFFIXES = {".ids"} | TEXT_SUFFIXES | EXCEL_SUFFIXES

# 出版图规格：期刊单栏 8.5 cm、双栏 17.5 cm；字体统一 Times New Roman，磅值固定，
# 所以缩到 8.5 cm 后 9–10 pt 的字号正好是正文级大小。
PUB_WIDTHS_CM = {"单栏 8.5 cm": 8.5, "双栏 17.5 cm": 17.5, "预览 16 cm": 16.0}

# 图幅比例（高 = 宽 × 比例）。同一套 PPT/拼图里 LSV、CV、Tafel 常要等宽等高，
# 这里选一次，CV 图、Cdl 图与导出的 Excel 内嵌图都按同一比例出。
PUB_RATIOS = {
    "1 : 1 正方": 1.0,
    "4 : 3": 0.75,
    "0.78（8.6 × 6.7 cm）": 0.776,
    "3 : 2": 0.667,
    "1.38 : 1（默认 0.72）": 0.72,
    "16 : 9": 0.5625,
}

# 电位校正到 RHE：E(RHE) = E(实测) + E°(参比 vs SHE) + 0.0592 × pH（25 °C）
NERNST_SLOPE = 0.0592
REF_ELECTRODES = {
    "不校正（原始测量电位）": None,
    "Hg/HgO（1 M KOH，E°=0.098 V）": (0.098, True),
    "Hg/HgO（0.1 M KOH，E°=0.140 V）": (0.140, True),
    "Ag/AgCl（3 M KCl，E°=0.210 V）": (0.210, True),
    "Ag/AgCl（饱和 KCl，E°=0.197 V）": (0.197, True),
    "SCE（饱和 KCl，E°=0.241 V）": (0.241, True),
    "Hg/Hg₂SO₄（饱和 K₂SO₄，E°=0.640 V）": (0.640, True),
    "RHE（仪器已对 RHE 标定）": (0.0, False),
    "自定义 E°（vs SHE，见右侧数值）": ("custom", True),
}


def resource_path(name: str) -> Path:
    """打包后资源在 sys._MEIPASS 下，源码运行时在本文件同目录。"""
    base = getattr(sys, "_MEIPASS", None)
    return Path(base) / name if base else Path(__file__).resolve().parent / name


def apply_publication_style() -> None:
    from matplotlib import rcParams
    rcParams.update({
        "font.family": "serif",
        "font.serif": ["Times New Roman", "Nimbus Roman", "DejaVu Serif"],
        # 数学字体也用 Times：custom + Times New Roman:italic，避免 STIX 与正文 Times 混排
        "mathtext.fontset": "custom",
        "mathtext.rm": "Times New Roman",
        "mathtext.it": "Times New Roman:italic",
        "mathtext.bf": "Times New Roman:bold",
        "mathtext.sf": "Times New Roman",
        "mathtext.tt": "DejaVu Sans Mono",
        "mathtext.cal": "Times New Roman:italic",
        "mathtext.fallback": "stix",
        "axes.unicode_minus": False,
        "font.size": 7.5,
        "axes.labelsize": 8.5,
        "axes.titlesize": 8.5,
        "xtick.labelsize": 7.5,
        "ytick.labelsize": 7.5,
        "legend.fontsize": 7,
        "legend.frameon": False,
        "axes.linewidth": 0.8,
        "axes.spines.top": True,
        "axes.spines.right": True,
        "xtick.direction": "out",
        "ytick.direction": "out",
        "xtick.top": False,
        "ytick.right": False,
        "xtick.major.size": 3.5,
        "ytick.major.size": 3.5,
        "xtick.major.width": 0.8,
        "ytick.major.width": 0.8,
        "xtick.minor.size": 2.0,
        "ytick.minor.size": 2.0,
        "lines.linewidth": 0.9,
        "lines.markersize": 2.2,
        "savefig.dpi": 600,
        "savefig.bbox": "standard",  # 不裁剪：画布严格等于 宽×比例，同册多图才能等宽等高
        "figure.dpi": 110,
    })


def _copy_png_to_clipboard(png_bytes: bytes) -> None:
    """把 PNG 放进 Windows 剪贴板（CF_DIB），可直接粘到 Word / PPT / Origin 图层。"""
    from PIL import Image
    import ctypes
    from ctypes import wintypes

    image = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    dib = io.BytesIO()
    image.save(dib, "BMP")
    data = dib.getvalue()[14:]  # 去掉 14 字节 BMP 文件头，剩下的就是 CF_DIB 结构

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    user32.SetClipboardData.restype = wintypes.HANDLE
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HGLOBAL]
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.CloseClipboard.restype = wintypes.BOOL
    if not user32.OpenClipboard(None):
        raise RuntimeError("剪贴板被其他程序占用，稍后再试。")
    try:
        user32.EmptyClipboard()
        handle = kernel32.GlobalAlloc(0x0042, len(data))  # GMEM_MOVEABLE | GMEM_ZEROINIT
        if not handle:
            raise RuntimeError("无法分配剪贴板内存。")
        pointer = kernel32.GlobalLock(handle)
        if not pointer:
            raise RuntimeError("无法锁定剪贴板内存。")
        ctypes.memmove(pointer, data, len(data))
        kernel32.GlobalUnlock(handle)
        if not user32.SetClipboardData(8, handle):  # CF_DIB = 8
            raise RuntimeError("写入剪贴板失败。")
    finally:
        user32.CloseClipboard()


apply_publication_style()


def _quantile(sorted_vals, q: float):
    if not sorted_vals:
        return 0.0
    pos = (len(sorted_vals) - 1) * q
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = pos - lo
    return sorted_vals[lo] * (1 - frac) + sorted_vals[hi] * frac


def _robust_range(values, pad_frac: float = 0.04, fence: float = 3.0):
    """数据自适应坐标范围：(下限, 上限, 被裁掉的点数)。

    少量坏圈（气泡、接触不良）会把纵轴拉成一条平线。这里用 Tukey 远外点栅栏
    （Q1−3·IQR / Q3+3·IQR）定内圈，只有内圈明显窄于全长时才裁；
    否则原样返回全范围，正常数据的离散绝不会被动到。
    """
    vals = sorted(float(v) for v in values if v is not None and math.isfinite(v))
    if not vals:
        return None, None, 0
    lo, hi = vals[0], vals[-1]
    if len(vals) >= 6 and hi > lo:
        q1, q3 = _quantile(vals, 0.25), _quantile(vals, 0.75)
        iqr = q3 - q1
        if iqr > 0:
            inner_lo = max(lo, q1 - fence * iqr)
            inner_hi = min(hi, q3 + fence * iqr)
            if 0 < (inner_hi - inner_lo) < 0.4 * (hi - lo):
                pad = (inner_hi - inner_lo) * pad_frac
                clipped = sum(1 for v in vals if v < inner_lo or v > inner_hi)
                return inner_lo - pad, inner_hi + pad, clipped
    pad = (hi - lo) * pad_frac if hi > lo else (abs(hi) * 0.05 or 1.0)
    return lo - pad, hi + pad, 0


def parse_page_size(text: str):
    """把 "8.6×6.7" / "8.6x6.7" / "8.6*6.7" / "8.6,6.7" 解析成 (宽 cm, 高 cm)；不合法返回 None。

    用来让用户直接照抄期刊/Origin 里的图页尺寸（例：Origin 默认 8.59 × 6.67 cm）。
    """
    raw = (text or "").strip().lower().replace("，", ",").replace(",", ".")  # 逗号当小数点
    for sep in ("×", "x", "*", " ", "cm"):
        raw = raw.replace(sep, "x")
    parts = [p for p in raw.split("x") if p]
    if len(parts) != 2:
        return None
    try:
        width, height = float(parts[0]), float(parts[1])
    except ValueError:
        return None
    if not (3.0 <= width <= 40.0 and 3.0 <= height <= 40.0):
        return None
    return width, height


class IviumDataStudio:
    def __init__(self, root: Tk):
        self.root = root
        self.root.title(f"{APP_NAME}  v{APP_VERSION}")
        self.root.geometry("1240x880")
        self.root.minsize(980, 680)
        icon = resource_path("app.ico")
        if icon.exists():
            try:  # 任务栏/标题栏图标用 CV 循环图；default= 让后续 Toplevel 也继承
                self.root.iconbitmap(default=str(icon))
            except Exception:
                pass
        self.files: list[Path] = []
        self.parsed: dict[Path, list[IDSBlock]] = {}
        self.reports: dict[str, ParseReport] = {}
        self.output_dir = StringVar(value=str(Path.home() / "Documents" / "CVtoCdl_Analysis"))
        self.x_axis = StringVar(value="实测电位（第3列）")
        self.cycle_mode = StringVar(value="最后一个循环")
        self.cycle_number = StringVar(value="30")
        self.current_unit = StringVar(value="mA")
        self.area_value = StringVar(value="")
        self.area_confirmed = BooleanVar(value=False)
        self.fig_stem = StringVar(value="CV_Overlay")
        self.fig_title = StringVar(value="")
        self.fig_size = StringVar(value="单栏 8.5 cm")
        self.fig_ratio = StringVar(value="3 : 2")
        self.page_custom = StringVar(value="")   # 也可直接填「宽×高 cm」，如 8.6×6.7（覆盖上面两项）
        self.ref_mode = StringVar(value="不校正（原始测量电位）")
        self.ph_value = StringVar(value="14")
        self.ref_custom = StringVar(value="0.000")
        self.status = StringVar(value="请导入 .ids / TXT / CSV / Excel 数据文件。")
        self.silent = False  # 自动化/自检时置 True，跳过模态提示框
        self._build_ui()
        self._apply_potential_correction(announce=False)
        self._setup_dnd()
        # 点 X 时只退出事件循环：TkAgg 画布在 destroy() 里会卡住，导致进程残留
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    def close(self):
        """关闭窗口：先结束 mainloop，再由 main() 收尾强制退出进程。"""
        try:
            self.root.quit()
        except Exception:
            pass

    def _build_ui(self):
        style = ttk.Style()
        try:
            style.theme_use("vista")
        except Exception:
            pass
        style.configure("Title.TLabel", font=("Microsoft YaHei UI", 15, "bold"))
        style.configure("Hint.TLabel", foreground="#555555")

        header = ttk.Frame(self.root, padding=(12, 10))
        header.pack(fill="x")
        ttk.Label(header, text=APP_NAME, style="Title.TLabel").pack(side="left")
        ttk.Label(header, text=f"v{APP_VERSION} · IDS / TXT / CSV / Excel · 三层 CSV",
                  style="Hint.TLabel").pack(side="left", padx=14)

        toolbar = ttk.Frame(self.root, padding=(12, 0, 12, 8))
        toolbar.pack(fill="x")
        ttk.Button(toolbar, text="添加数据文件", command=self.add_files).pack(side="left", padx=(0, 6))
        ttk.Button(toolbar, text="添加文件夹", command=self.add_folder).pack(side="left", padx=6)
        ttk.Button(toolbar, text="移除选中", command=self.remove_selected).pack(side="left", padx=6)
        ttk.Button(toolbar, text="清空", command=self.clear_files).pack(side="left", padx=6)
        ttk.Button(toolbar, text="重新解析", command=self.parse_all).pack(side="left", padx=6)

        main = ttk.Panedwindow(self.root, orient="horizontal")
        main.pack(fill="both", expand=True, padx=12, pady=(0, 8))
        left = ttk.Frame(main, padding=6)
        right = ttk.Frame(main, padding=6)
        main.add(left, weight=3)
        main.add(right, weight=5)

        ttk.Label(left, text="导入文件与识别结果", font=("Microsoft YaHei UI", 10, "bold")).pack(anchor="w", pady=(0, 6))
        self.drop_zone = Label(left,
                               text="把 .ids / TXT / CSV / Excel 文件或文件夹拖到这里",
                               fg="#666666", bg="#f4f6f8", relief="groove", bd=1,
                               height=3, font=("Microsoft YaHei UI", 9))
        self.drop_zone.pack(fill="x", pady=(0, 8))
        cols = ("filename", "rate", "cycles", "points", "software")
        self.tree = ttk.Treeview(left, columns=cols, show="headings", height=14, selectmode="extended")
        headings = {"filename": "文件", "rate": "扫速(mV/s)", "cycles": "CV循环", "points": "每循环点数", "software": "软件版本"}
        widths = {"filename": 220, "rate": 90, "cycles": 65, "points": 90, "software": 85}
        for c in cols:
            self.tree.heading(c, text=headings[c])
            self.tree.column(c, width=widths[c], anchor="center" if c != "filename" else "w")
        self.tree.pack(fill="both", expand=True)
        ttk.Label(left, text="输出目录", font=("Microsoft YaHei UI", 9, "bold")).pack(anchor="w", pady=(12, 4))
        outrow = ttk.Frame(left)
        outrow.pack(fill="x")
        ttk.Entry(outrow, textvariable=self.output_dir).pack(side="left", fill="x", expand=True)
        ttk.Button(outrow, text="浏览", command=self.choose_output).pack(side="left", padx=(5, 0))

        ttk.Label(right, text="CV 叠加设置", font=("Microsoft YaHei UI", 10, "bold")).pack(anchor="w", pady=(0, 6))
        settings = ttk.Frame(right)
        settings.pack(fill="x", pady=(0, 8))
        ttk.Label(settings, text="X 轴电位列").grid(row=0, column=0, sticky="w", padx=(0, 6), pady=4)
        xbox = ttk.Combobox(settings, textvariable=self.x_axis, state="readonly", width=30,
                            values=("设定电位（第1列）", "实测电位（第3列）"))
        xbox.grid(row=0, column=1, sticky="w", pady=4)
        xbox.bind("<<ComboboxSelected>>", lambda _e: self.plot_preview())
        ttk.Label(settings, text="第1列=设定电位（精确阶梯）；第3列=实测电位（含 0.2 mV 级偏移）", style="Hint.TLabel").grid(row=0, column=2, sticky="w", padx=8)

        ttk.Label(settings, text="循环选择").grid(row=1, column=0, sticky="w", padx=(0, 6), pady=4)
        cm = ttk.Combobox(settings, textvariable=self.cycle_mode, state="readonly", width=17,
                          values=("最后一个循环", "指定循环"))
        cm.grid(row=1, column=1, sticky="w", pady=4)
        cm.bind("<<ComboboxSelected>>", lambda _e: self.plot_preview())
        ttk.Label(settings, text="last = 每个文件最后一个循环；specific = 指定循环号").grid(row=1, column=2, sticky="w", padx=8)

        ttk.Label(settings, text="指定循环号").grid(row=2, column=0, sticky="w", padx=(0, 6), pady=4)
        ttk.Spinbox(settings, from_=1, to=999999, textvariable=self.cycle_number, width=8,
                    command=self.plot_preview).grid(row=2, column=1, sticky="w", pady=4)
        ttk.Label(settings, text="电流显示单位").grid(row=3, column=0, sticky="w", padx=(0, 6), pady=4)
        unitbox = ttk.Combobox(settings, textvariable=self.current_unit, state="readonly", width=8, values=("mA", "A"))
        unitbox.grid(row=3, column=1, sticky="w", pady=4)
        unitbox.bind("<<ComboboxSelected>>", lambda _e: self.plot_preview())

        ttk.Label(settings, text="电极面积 (cm²)").grid(row=4, column=0, sticky="w", padx=(0, 6), pady=4)
        ttk.Entry(settings, textvariable=self.area_value, width=10).grid(row=4, column=1, sticky="w", pady=4)
        ttk.Checkbutton(settings, text="面积与单位已确认（输出 j 与 F/cm²）",
                        variable=self.area_confirmed).grid(row=4, column=2, sticky="w", padx=8)
        ttk.Label(settings, text=".ids 会自动读方法块面积（AreaUnit=1 的 cm² 语义仍需核对）；TXT/Excel 请手工填",
                  style="Hint.TLabel").grid(row=5, column=1, columnspan=2, sticky="w")

        # 电位校正到 RHE（CV 不做 iR 补偿）
        ttk.Label(settings, text="电位校正").grid(row=13, column=0, sticky="w", padx=(0, 6), pady=4)
        refframe = ttk.Frame(settings)
        refframe.grid(row=13, column=1, columnspan=2, sticky="w", pady=4)
        refbox = ttk.Combobox(refframe, textvariable=self.ref_mode, state="readonly", width=30,
                              values=tuple(REF_ELECTRODES))
        refbox.pack(side="left")
        ttk.Label(refframe, text=" pH").pack(side="left")
        ph_entry = ttk.Entry(refframe, textvariable=self.ph_value, width=6)
        ph_entry.pack(side="left")
        ttk.Label(refframe, text=" E°(vs SHE)").pack(side="left")
        ttk.Entry(refframe, textvariable=self.ref_custom, width=8).pack(side="left")
        self.ref_hint = StringVar(value="E(RHE) = E(实测) + E°(参比 vs SHE) + 0.0592 × pH；CV 不做 iR 补偿")
        ttk.Label(settings, textvariable=self.ref_hint, style="Hint.TLabel").grid(
            row=14, column=1, columnspan=2, sticky="w")
        for widget in (refbox, ph_entry):
            widget.bind("<<ComboboxSelected>>", lambda _e: self._apply_potential_correction())
            widget.bind("<FocusOut>", lambda _e: self._apply_potential_correction())
            widget.bind("<Return>", lambda _e: self._apply_potential_correction())

        ttk.Button(settings, text="刷新曲线预览", command=self.plot_preview).grid(row=9, column=1, sticky="w", pady=6)
        ttk.Button(settings, text="导出 CSV + Excel (+PNG)", command=self.export).grid(row=9, column=2, sticky="w", padx=8, pady=6)
        ttk.Button(settings, text="Cdl 分析…", command=self.show_cdl_analysis).grid(row=10, column=1, sticky="w")

        ttk.Label(settings, text="图片文件名").grid(row=6, column=0, sticky="w", padx=(0, 6), pady=4)
        ttk.Entry(settings, textvariable=self.fig_stem, width=20).grid(row=6, column=1, sticky="w", pady=4)
        ttk.Label(settings, text="另存为时还可再改；扩展名随格式自动补", style="Hint.TLabel").grid(row=6, column=2, sticky="w", padx=8)
        ttk.Label(settings, text="图题（可留空）").grid(row=7, column=0, sticky="w", padx=(0, 6), pady=4)
        ttk.Entry(settings, textvariable=self.fig_title, width=30).grid(row=7, column=1, columnspan=1, sticky="w", pady=4)
        ttk.Label(settings, text="出版尺寸").grid(row=8, column=0, sticky="w", padx=(0, 6), pady=4)
        sizeframe = ttk.Frame(settings)
        sizeframe.grid(row=8, column=1, sticky="w", pady=4)
        ttk.Combobox(sizeframe, textvariable=self.fig_size, state="readonly", width=13,
                     values=tuple(PUB_WIDTHS_CM)).pack(side="left")
        ttk.Label(sizeframe, text=" 比例").pack(side="left")
        ttk.Combobox(sizeframe, textvariable=self.fig_ratio, state="readonly", width=16,
                     values=tuple(PUB_RATIOS)).pack(side="left")
        ttk.Label(sizeframe, text="  或 宽×高").pack(side="left")
        page_entry = ttk.Entry(sizeframe, textvariable=self.page_custom, width=10)
        page_entry.pack(side="left")
        ttk.Label(sizeframe, text="cm").pack(side="left")
        for event in ("<Return>", "<FocusOut>"):
            page_entry.bind(event, lambda _e: self.plot_preview())
        ttk.Label(settings, text="填了就按它出图，留空用左侧两项",
                  style="Hint.TLabel").grid(row=8, column=2, sticky="w", padx=8)
        btnbar = ttk.Frame(settings)
        btnbar.grid(row=11, column=1, columnspan=2, sticky="w", pady=(6, 0))
        for text, command in (("复制图片", self.copy_figure), ("复制数据", self.copy_data),
                              ("另存为…（PNG/PDF/SVG/TIFF）", self.save_figure)):
            ttk.Button(btnbar, text=text, command=command).pack(side="left", padx=(0, 6))
        ttk.Label(settings, text="图像按当前出版尺寸重绘（Times New Roman，600 dpi）；右键图区同样可复制/另存",
                  style="Hint.TLabel").grid(row=12, column=1, columnspan=2, sticky="w")

        self.fig, self.ax = plt.subplots(figsize=(6.3, 4.3), dpi=110)
        self.fig.tight_layout()
        self.canvas = FigureCanvasTkAgg(self.fig, master=right)
        widget = self.canvas.get_tk_widget()
        widget.pack(fill="both", expand=True)
        self.canvas.mpl_connect("button_press_event", self._canvas_button_press)
        nav = NavigationToolbar2Tk(self.canvas, right, pack_toolbar=False)
        nav.update()
        nav.pack(fill="x")

        lower = ttk.Frame(self.root, padding=(12, 0, 12, 8))
        lower.pack(fill="x")
        ttk.Label(lower, textvariable=self.status, anchor="w").pack(fill="x")
        self.log = ScrolledText(self.root, height=5, wrap="word", font=("Consolas", 9))
        self.log.pack(fill="x", padx=12, pady=(0, 10))
        self._log("提示：电位列已按物理证据定序（第1列=设定、第2列=电流A、第3列=实测），"
                  "导出前请核对一次电极面积（.ids 读自方法块，其它格式需手填）。")

    def _log(self, message: str):
        self.log.insert("end", message.rstrip() + "\n")
        self.log.see("end")

    def add_files(self):
        filetypes = [
            ("支持的数据文件", "*.ids *.txt *.csv *.tsv *.dat *.xlsx *.xls"),
            ("Ivium 原始数据", "*.ids"),
            ("文本 / CSV（辰华等）", "*.txt *.csv *.tsv *.dat"),
            ("Excel 表格", "*.xlsx *.xls"),
            ("所有文件", "*.*"),
        ]
        selected = filedialog.askopenfilenames(title="选择数据文件", filetypes=filetypes)
        self._add_paths([Path(p) for p in selected])

    def add_folder(self):
        folder = filedialog.askdirectory(title="选择包含数据文件的文件夹")
        if folder:
            self._add_paths([Path(folder)])

    def _add_paths(self, paths):
        new, dropped = self._collect_ids(paths)
        for p in new:
            if p not in self.files:
                self.files.append(p)
        self._refresh_tree()
        if dropped:
            self._log(f"已忽略 {dropped} 个不支持的文件（当前支持 .ids / txt / csv / tsv / dat / xlsx / xls）。")
        if new:
            self.parse_all()
        else:
            self.status.set("没有可导入的数据文件。")

    @staticmethod
    def _collect_ids(paths):
        """把文件/文件夹混合的拖拽列表展开成数据文件，返回 (文件, 被忽略数量)。"""
        found: list[Path] = []
        dropped = 0
        for raw in paths:
            p = Path(raw)
            if p.is_dir():
                for child in sorted(p.rglob("*")):
                    if child.is_file() and child.suffix.lower() in DATA_SUFFIXES:
                        found.append(child)
            elif p.is_file() and p.suffix.lower() in DATA_SUFFIXES:
                found.append(p)
            else:
                dropped += 1
        # 去重但保序：拖文件夹和拖单个文件常常重叠
        seen: set[Path] = set()
        unique = [x for x in found if not (x in seen or seen.add(x))]
        return unique, dropped

    @staticmethod
    def _load_path(path: Path):
        """按扩展名分发：.ids 走 Ivium 解析，TXT/CSV/Excel 走通用层。

        两条路径产出的都是 IDSBlock，画图、导出、Cdl 共用同一套下游逻辑。
        """
        if path.suffix.lower() == ".ids":
            return parse_path(path)
        return load_generic(path)

    def _setup_dnd(self):
        if not HAS_DND:
            self._log("未启用拖拽：缺少 tkinterdnd2，请用“添加数据文件”按钮导入。")
            return
        targets = [w for w in (self.root, self.tree, self.drop_zone) if w is not None]
        try:
            for widget in targets:
                widget.drop_target_register(DND_FILES)
                widget.dnd_bind("<<Drop>>", self._on_drop)
                widget.dnd_bind("<<DropEnter>>", self._on_drag_enter)
                widget.dnd_bind("<<DropLeave>>", self._on_drag_leave)
        except Exception as exc:
            self._log(f"拖拽注册失败（{exc}），请改用按钮导入。")
            return
        self._log("拖拽已启用：.ids / TXT / CSV / Excel 文件或整个文件夹拖进来即可导入。")

    def _on_drag_enter(self, event=None):
        self.drop_zone.configure(text="松开鼠标即可导入数据文件 / 文件夹", fg="#0a7a3d")
        self.status.set("检测到拖拽：松开即导入数据文件。")
        return getattr(event, "action", None)

    def _on_drag_leave(self, event=None):
        self._reset_drop_hint()
        return getattr(event, "action", None)

    def _reset_drop_hint(self):
        self.drop_zone.configure(text="把 .ids / TXT / CSV / Excel 文件或文件夹拖到这里", fg="#666666")

    def _on_drop(self, event):
        paths = list(self.root.tk.splitlist(event.data))
        if not any(Path(p.strip("{}")).exists() for p in paths):
            # 少数环境不给路径加花括号，反斜杠会被 Tcl 当转义吃掉；退化为按行切
            alt = [s.strip().strip("{}") for s in str(event.data).replace("\r", "\n").split("\n")]
            if any(Path(p).exists() for p in alt):
                paths = alt
            else:
                self._log(f"拖拽路径解析失败，请改用“添加数据文件”：{paths}")
                self._reset_drop_hint()
                return getattr(event, "action", None)
        self._reset_drop_hint()
        new, dropped = self._collect_ids(paths)
        self._add_paths(paths)
        names = ", ".join(p.name for p in new[:3])
        more = f" 等 {len(new)} 个" if len(new) > 3 else ""
        self._log(f"拖入 {len(paths)} 项 → 导入 {len(new)} 个数据文件{('：' + names + more) if names else ''}")
        return getattr(event, "action", None)

    def remove_selected(self):
        selected = self.tree.selection()
        to_remove = {Path(i) for i in selected}
        self.files = [p for p in self.files if p not in to_remove]
        for p in to_remove:
            self.parsed.pop(p, None)
        self._refresh_tree()
        self.plot_preview()

    def clear_files(self):
        self.files.clear()
        self.parsed.clear()
        self.tree.delete(*self.tree.get_children())
        self.ax.clear()
        self.ax.set_xlabel("Potential / V")
        self.ax.set_ylabel(f"Current / {self.current_unit.get()}")
        self.ax.grid(alpha=0.25)
        self.canvas.draw_idle()
        self.status.set("已清空文件列表。")

    def choose_output(self):
        folder = filedialog.askdirectory(title="选择分析结果输出目录")
        if folder:
            self.output_dir.set(folder)

    def parse_all(self):
        if not self.files:
            self.status.set("请先添加数据文件。")
            return
        self.parsed.clear()
        self.reports.clear()
        errors = []
        seen_names: dict[str, Path] = {}
        for path in self.files:
            prev = seen_names.get(path.name)
            if prev is not None and prev != path:
                self._log(
                    f"警告：发现同名文件 {path.name}（{prev} 与 {path}），"
                    "汇总表与报告当前按文件名索引，可能互相覆盖，建议先重命名区分。")
            else:
                seen_names[path.name] = path
        for path in self.files:
            try:
                blocks, report = self._load_path(path)
                self.reports[path.name] = report
                self.parsed[path] = cv_blocks(blocks)
                if not self.parsed[path]:
                    errors.append(f"{path.name}: 未识别到 CV 数据块（{len(report.skipped)} 块被跳过）" + ("；" + report.warnings[0] if report.warnings else ""))
                for warning in report.warnings:
                    self._log(f"警告 {path.name}: {warning}")
                for skipped in report.skipped:
                    self._log(f"跳过 {path.name} 偏移 {skipped.offset}: {skipped.reason}")
            except Exception as exc:
                errors.append(f"{path.name}: {exc}")
        self._refresh_tree()
        self.plot_preview()
        self._autofill_area()
        good = sum(1 for v in self.parsed.values() if v)
        self.status.set(f"解析完成：{good}/{len(self.files)} 个文件识别到 CV 数据。")
        self._log(self.status.get())
        for err in errors:
            self._log("警告：" + err)
        if errors and good == 0:
            messagebox.showerror("解析失败", "\n".join(errors))

    def _autofill_area(self):
        if self.area_value.get().strip():
            return
        for blocks in self.parsed.values():
            for block in blocks:
                if block.area_value:
                    self.area_value.set(f"{block.area_value:g}")
                    self._log(
                        f"从方法块读到 BCcontrol.Area={block.area_value:g}，"
                        f"单位为 {block.area_unit or '未知'}；确认后请勾选“面积与单位已确认”。")
                    return

    def _area_cm2(self):
        """Return (area, confirmed). Normalisation is gated behind the checkbox."""
        if not self.area_confirmed.get():
            return None, False
        text = self.area_value.get().strip()
        try:
            area = float(text)
        except ValueError:
            raise ValueError("电极面积必须是数字（cm²），或取消勾选“面积与单位已确认”。")
        if area <= 0:
            raise ValueError("电极面积必须大于 0。")
        return area, True

    def _refresh_tree(self):
        self.tree.delete(*self.tree.get_children())
        for p in self.files:
            blocks = cv_blocks(self.parsed.get(p, []))
            if blocks:
                b = blocks[0]
                rate = f"{b.scan_rate_V_s * 1000:g}" if b.scan_rate_V_s is not None else "未知"
                cycles = len(blocks)
                points = ",".join(map(str, sorted({x.n_points for x in blocks})))
                software = b.software_version_raw or "未知"
            else:
                rate, cycles, points, software = "未解析", "-", "-", "-"
            # Store full path as the stable item id; show only the basename.
            self.tree.insert("", "end", iid=str(p), values=(p.name, rate, cycles, points, software))

    def _selected_blocks(self, path: Path) -> list[IDSBlock]:
        blocks = cv_blocks(self.parsed.get(path, []))
        if not blocks:
            return []
        if self.cycle_mode.get() == "最后一个循环":
            max_cycle = max((b.cycle for b in blocks if b.cycle is not None), default=None)
            return [b for b in blocks if b.cycle == max_cycle] if max_cycle is not None else [blocks[-1]]
        try:
            cycle_no = int(self.cycle_number.get())
        except ValueError:
            raise ValueError("指定循环号必须是整数。")
        return [b for b in blocks if b.cycle == cycle_no]

    def _rhe_shift(self):
        """返回 (ΔV, 说明) 或 (None, "")：E_RHE = E_meas + E°(参比 vs SHE) + 0.0592×pH。

        RHE 直读模式不加 pH 项；自定义模式把输入值当作 E°(vs SHE)。
        """
        mode = self.ref_mode.get()
        if mode.startswith("不校正"):
            return None, ""
        spec = REF_ELECTRODES.get(mode)
        if spec is None:
            return None, ""
        e0, needs_ph = spec
        if e0 == "custom":
            try:
                e0 = float(self.ref_custom.get())
            except ValueError:
                raise ValueError("自定义参比电位必须是数字（V vs SHE）。")
        if not needs_ph:
            return 0.0, "已按 RHE 直读（不叠加 pH 项）"
        try:
            ph = float(self.ph_value.get())
        except ValueError:
            raise ValueError("pH 必须是数字。")
        shift = float(e0) + NERNST_SLOPE * ph
        desc = (f"E(RHE) = E_meas {shift:+.3f} V"
                f"（E°={float(e0):+.3f} V vs SHE，pH={ph:g}，0.0592×pH={NERNST_SLOPE * ph:.3f} V）")
        return shift, desc

    def _raw_x(self, block: IDSBlock):
        """未校正的原始电位列（复制数据时保留原值）。"""
        col_index = 0 if self.x_axis.get().startswith("设定电位") else 2
        return [row[col_index] for row in block.data]

    def _x_values(self, block: IDSBlock):
        col_index = 0 if self.x_axis.get().startswith("设定电位") else 2
        if any(len(row) <= col_index for row in block.data):
            raise ValueError(f"{block.source_file}: 数据没有第 {col_index + 1} 列。")
        values = [row[col_index] for row in block.data]
        shift, _ = self._rhe_shift()
        return [v + shift for v in values] if shift else values

    def _y_values(self, block: IDSBlock):
        scale = 1000.0 if self.current_unit.get() == "mA" else 1.0
        return [row[1] * scale for row in block.data]

    def _axis_labels(self):
        shift, _ = self._rhe_shift()
        if shift is None:
            x = r"$E_{\mathrm{set}}$ (V)" if self.x_axis.get().startswith("设定电位") else r"$E_{\mathrm{meas}}$ (V)"
        else:
            base = r"$E_{\mathrm{set}}$" if self.x_axis.get().startswith("设定电位") else r"$E$"
            x = rf"{base} (V vs. RHE)"
        unit = self.current_unit.get()
        y = r"$I$ (mA)" if unit == "mA" else r"$I$ (A)"
        return x, y

    def _apply_potential_correction(self, announce: bool = True):
        """下拉/输入变化后立刻更新提示并重绘，让用户看到校正后的横轴。"""
        try:
            shift, desc = self._rhe_shift()
        except ValueError as exc:
            self.ref_hint.set(str(exc))
            return
        if shift is None:
            self.ref_hint.set("E(RHE) = E(实测) + E°(参比 vs SHE) + 0.0592 × pH；CV 不做 iR 补偿")
        elif shift == 0.0:
            self.ref_hint.set(f"{desc}；CV 不做 iR 补偿")
        else:
            self.ref_hint.set(f"{desc}；CV 不做 iR 补偿")
        self.plot_preview()
        if announce and shift:
            self._log(f"电位已校正到 RHE：{desc}")

    def _cv_series(self):
        """当前选择下要画的每条曲线：(label, x, y, block)，按扫速从高到低排列（图例顺序）。"""
        series = []
        for path in self.files:
            try:
                for block in self._selected_blocks(path):
                    rate = block.scan_rate_V_s * 1000 if block.scan_rate_V_s is not None else float("nan")
                    series.append((f"{rate:g} mV s$^{{-1}}$", self._x_values(block), self._y_values(block), block))
            except Exception as exc:
                self._log(f"预览警告 {path.name}: {exc}")

        def sort_key(item):
            block = item[3]
            rate = block.scan_rate_V_s * 1000 if block.scan_rate_V_s is not None else float("-inf")
            cycle = block.cycle if block.cycle is not None else 0
            return (-rate, cycle)

        series.sort(key=sort_key)  # 高扫速在前：50 → 40 → 30 → 20
        return series

    def plot_preview(self):
        series = self._cv_series()
        self._draw_cv(self.fig, self.ax, series)
        self.canvas.draw_idle()

    def _draw_cv(self, figure, axis, series):
        axis.clear()
        xlabel, ylabel = self._axis_labels()
        axis.set_xlabel(xlabel)
        axis.set_ylabel(ylabel)
        cycles = {b.cycle for _l, _x, _y, b in series}
        for label, x, y, block in series:
            if len(cycles) > 1 and block.cycle is not None:
                label = f"{label} (cyc {block.cycle})"
            axis.plot(x, y, marker="o", markersize=2.2, linewidth=0.9, label=label)
        if series:
            xs = [v for _, x, _, _ in series for v in x]
            ys = [v for _, _, y, _ in series for v in y]
            x_lo, x_hi, _ = _robust_range(xs, pad_frac=0.03)
            y_lo, y_hi, _ = _robust_range(ys, pad_frac=0.05)
            if x_lo is not None:
                axis.set_xlim(x_lo, x_hi)
            if y_lo is not None:
                axis.set_ylim(y_lo, y_hi)
            axis.xaxis.set_major_locator(MaxNLocator(nbins=5, steps=[1, 2, 2.5, 5, 10]))
            axis.yaxis.set_major_locator(MaxNLocator(nbins=5, steps=[1, 2, 2.5, 5, 10]))
            axis.legend(frameon=False, fontsize=7, loc="best", handlelength=2.0, borderaxespad=0.3)
        title = self.fig_title.get().strip()
        if title:
            axis.set_title(title, fontsize=8.5)
        figure.tight_layout()

    def _page_size_cm(self) -> tuple[float, float]:
        """当前出图的图页尺寸 (宽 cm, 高 cm)。

        优先用「宽×高 cm」输入框（照抄 Origin/期刊的图页尺寸）；留空则用 尺寸下拉 × 比例下拉。
        """
        custom = parse_page_size(self.page_custom.get())
        if custom:
            return custom
        width_cm = PUB_WIDTHS_CM.get(self.fig_size.get(), 8.5)
        return width_cm, width_cm * PUB_RATIOS.get(self.fig_ratio.get(), 0.72)

    def _current_ratio(self) -> float:
        """当前图幅比例（高 / 宽）。"""
        width_cm, height_cm = self._page_size_cm()
        return height_cm / width_cm

    def _render_cdl_figure(self, points, means, fit, scale: float, unit: str, width_cm: float,
                           ratio: float | None = None, title: str | None = None,
                           ticks: int = 5, legend_loc: str = "best",
                           xlim=None, ylim=None, show_cycles: bool = True,
                           grid: bool = False, fence: float = 3.0,
                           offscale_note: bool = False, font_scale: float = 1.0):
        """出版尺寸的 Cdl 图：逐圈灰点 + 该档中位数 + 拟合线。

        版式与 CV 图完全同一套：Times 字体、刻度朝外只保留下/左、画布严格等于 宽×比例。
        font_scale 只整体放大画布与全部磅值（版式比例不变），用于窗口内 1:1 预览。
        """
        def fs(value: float) -> float:
            return value * font_scale

        ratio = self._current_ratio() if ratio is None else ratio
        figure = Figure(figsize=(width_cm * font_scale / 2.54,
                                 width_cm * ratio * font_scale / 2.54))
        axis = figure.add_subplot(111)
        if show_cycles:
            axis.plot([row[1] for row in points], [row[6] / 2.0 * scale for row in points],
                      "o", ms=fs(2.6), alpha=0.35, color="#8899aa", label="each cycle")
        axis.plot([row[1] for row in means], [row[9] * scale for row in means],
                  "o", ms=fs(5.0), color="#c0392b", label="median per rate")
        if fit:
            slope = fit["slope"] * scale
            rates = [row[2] for row in means]
            axis.plot([v * 1000 for v in rates],
                      [slope * v + fit["intercept"] * scale for v in rates],
                      "-", lw=fs(1.1), color="#1f4e79", label="linear fit")
        axis.set_xlabel(r"scan rate (mV s$^{-1}$)", fontsize=fs(8.5))
        axis.set_ylabel(rf"$\Delta I/2$ ({unit})", fontsize=fs(8.5))
        self._cdl_axis_limits(axis, points, means, fit, scale, fence=fence, ticks=ticks,
                              xlim=xlim, ylim=ylim, font_scale=font_scale,
                              offscale_note=offscale_note)
        axis.tick_params(labelsize=fs(7.5))
        for spine in axis.spines.values():
            spine.set_linewidth(fs(0.8))
        if grid:
            axis.grid(alpha=0.18, linewidth=fs(0.5), linestyle=":")
        if title:
            axis.set_title(title, fontsize=fs(8.5))
        axis.legend(frameon=False, fontsize=fs(7), loc=legend_loc,
                    handlelength=2.0, borderaxespad=0.3)
        figure.tight_layout()
        return figure

    @staticmethod
    def _cdl_axis_limits(axis, points, means, fit, scale: float, fence: float = 3.0,
                         ticks: int = 5, xlim=None, ylim=None, font_scale: float = 1.0,
                         offscale_note: bool = False):
        """Cdl 图自适应坐标：横轴贴合实测扫速档，纵轴用 Tukey 远外点栅栏抑制坏圈。

        fence=3.0 为默认（Q1−3·IQR / Q3+3·IQR）；传 `float("inf")` 即不裁点、显示全部。
        xlim / ylim 给定时用手动范围（论文里想固定坐标就填这里）；offscale_note 只在预览里标注裁点数。
        """
        x_rates = [row[1] for row in means]          # 画图用的横坐标（mV/s）
        y_all = [row[6] / 2.0 * scale for row in points] + [row[9] * scale for row in means]
        if fit:
            slope = fit["slope"] * scale
            y_all += [slope * row[2] + fit["intercept"] * scale for row in means]  # row[2] 为 V/s
        lo, hi, clipped = _robust_range(y_all, pad_frac=0.10, fence=fence)
        x_lo, x_hi, _ = _robust_range(x_rates, pad_frac=0.10)
        if xlim:
            axis.set_xlim(*xlim)
        elif x_lo is not None:
            axis.set_xlim(x_lo, x_hi)
        if ylim:
            axis.set_ylim(*ylim)
        elif lo is not None:
            axis.set_ylim(lo, hi)
        axis.xaxis.set_major_locator(MaxNLocator(nbins=ticks, steps=[1, 2, 2.5, 5, 10]))
        axis.yaxis.set_major_locator(MaxNLocator(nbins=ticks, steps=[1, 2, 2.5, 5, 10]))
        if clipped and offscale_note:
            axis.text(0.98, 0.03, f"{clipped} point{'s' if clipped > 1 else ''} off-scale",
                      transform=axis.transAxes, ha="right", va="bottom",
                      fontsize=6.5 * font_scale, color="#888")

    def _render_publication_figure(self, width_cm: float):
        """按出版尺寸新建一张图（字体固定磅值，缩到 8.5 cm 时字号才符合期刊要求）。"""
        height_cm = width_cm * self._current_ratio()
        figure = Figure(figsize=(width_cm / 2.54, height_cm / 2.54))
        axis = figure.add_subplot(111)
        self._draw_cv(figure, axis, self._cv_series())
        return figure

    # ---------------------------------------------------------- 图像/数据导出 --
    def _default_figure_path(self, suffix: str = ".png") -> Path:
        stem = self.fig_stem.get().strip() or "CV_Overlay"
        out_root = Path(self.output_dir.get()).expanduser()
        fig_dir = out_root / "Figures"
        if fig_dir.exists():
            base = fig_dir
        elif out_root.exists():
            base = out_root
        else:
            base = Path.home()
        return base / f"{stem}{suffix}"

    def save_figure(self, event=None):
        if not self._cv_series():
            messagebox.showwarning("没有曲线", "先导入 IDS 并选择循环。")
            return
        width_cm = self._page_size_cm()[0]
        self._copy_figure_obj(self._render_publication_figure(width_cm), width_cm)

    def _save_figure_dialog(self, figure, width_cm: float, stem: str | None = None):
        types = [("PNG 位图（600 dpi）", "*.png"), ("PDF 矢量", "*.pdf"), ("SVG 矢量", "*.svg"),
                 ("TIFF 位图（600 dpi）", "*.tif"), ("所有文件", "*.*")]
        initial = self._default_figure_path()
        if stem:
            initial = initial.with_name(f"{stem}.png")
        path = filedialog.asksaveasfilename(title="另存图片（文件名可改）", initialdir=str(initial.parent),
                                            initialfile=initial.name, defaultextension=".png", filetypes=types)
        if not path:
            return
        try:
            figure.savefig(path, dpi=600, facecolor="white")
            self._log(f"图像已保存：{path}（{width_cm:g} cm 宽，Times New Roman，600 dpi）")
            self.status.set(f"图像已保存：{Path(path).name}")
        except Exception as exc:
            messagebox.showerror("保存失败", str(exc))

    def copy_figure(self, event=None):
        if not self._cv_series():
            messagebox.showwarning("没有曲线", "先导入 IDS 并选择循环。")
            return
        width_cm = self._page_size_cm()[0]
        self._copy_figure_obj(self._render_publication_figure(width_cm), width_cm)

    def _copy_figure_obj(self, figure, width_cm: float):
        try:
            buf = io.BytesIO()
            figure.savefig(buf, format="png", dpi=600, facecolor="white")
            _copy_png_to_clipboard(buf.getvalue())
            self._log(f"图像已复制到剪贴板（约 {width_cm:g} cm 宽，600 dpi），可直接粘到 Word/PPT。")
            self.status.set("图像已复制到剪贴板。")
        except Exception as exc:
            messagebox.showerror("复制失败", f"{exc}\n\n可改用“另存为…”导出图片。")

    def copy_data(self, event=None):
        series = self._cv_series()
        if not series:
            messagebox.showwarning("没有数据", "先导入 IDS 并选择循环。")
            return
        shift, _ = self._rhe_shift()
        lines = ["file\tcycle\tscan_rate_mV_s\tE_V\tcurrent" + ("\tE_RHE_V" if shift else "")]
        for _label, x, y, block in series:
            rate = block.scan_rate_V_s * 1000 if block.scan_rate_V_s is not None else ""
            name = Path(block.source_file).name
            raw_x = self._raw_x(block)
            for xv, yv, xr in zip(x, y, raw_x):
                row = f"{name}\t{block.cycle}\t{rate}\t{xr:.6f}\t{yv:.9g}"
                if shift:
                    row += f"\t{xv:.6f}"
                lines.append(row)
        self.root.clipboard_clear()
        self.root.clipboard_append("\n".join(lines))
        self.root.update()
        rows = len(lines) - 1
        self._log(f"已复制 {len(series)} 条曲线、{rows} 行数据到剪贴板（TSV，可直接粘进 Excel/Origin）。")
        self.status.set(f"已复制 {rows} 行数据到剪贴板。")

    def export_current_csv(self, event=None):
        series = self._cv_series()
        if not series:
            messagebox.showwarning("没有数据", "先导入 IDS 并选择循环。")
            return
        initial = self._default_figure_path(".csv")
        path = filedialog.asksaveasfilename(title="导出当前曲线数据", initialdir=str(initial.parent),
                                            initialfile=initial.name, defaultextension=".csv",
                                            filetypes=[("CSV", "*.csv"), ("所有文件", "*.*")])
        if not path:
            return
        try:
            shift, _ = self._rhe_shift()
            with open(path, "w", newline="", encoding="utf-8-sig") as handle:
                writer = csv.writer(handle)
                header = ["file", "cycle", "scan_rate_mV_s", "E_V", "current"]
                if shift:
                    header.append("E_RHE_V")
                writer.writerow(header)
                for _label, x, y, block in series:
                    rate = block.scan_rate_V_s * 1000 if block.scan_rate_V_s is not None else None
                    name = Path(block.source_file).name
                    raw_x = self._raw_x(block)
                    for xv, yv, xr in zip(x, y, raw_x):
                        row = [name, block.cycle, fmt(rate, 6), fmt(xr), fmt(yv)]
                        if shift:
                            row.append(fmt(xv))
                        writer.writerow(row)
            self._log(f"曲线数据已导出：{path}")
            self.status.set(f"已导出 {Path(path).name}")
        except Exception as exc:
            messagebox.showerror("导出失败", str(exc))

    def _canvas_button_press(self, event):
        if getattr(event, "button", None) != 3:
            return
        gui = getattr(event, "guiEvent", None)
        self._plot_context_menu(gui)

    def _plot_context_menu(self, event=None):
        menu = Menu(self.root, tearoff=0)
        menu.add_command(label="复制图像到剪贴板（论文格式）", command=self.copy_figure)
        menu.add_command(label="复制曲线数据（TSV → Excel/Origin）", command=self.copy_data)
        menu.add_separator()
        menu.add_command(label="另存为图片…（PNG/PDF/SVG/TIFF）", command=self.save_figure)
        menu.add_command(label="导出当前曲线 CSV…", command=self.export_current_csv)
        x = getattr(event, "x_root", None) or self.root.winfo_pointerx()
        y = getattr(event, "y_root", None) or self.root.winfo_pointery()
        try:
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()

    def show_cdl_analysis(self):
        """ΔI/2 对扫速 + 拟合线：窗口内就能按论文规格调版式，导出即出版图。"""
        all_blocks = [b for path in self.files for b in cv_blocks(self.parsed.get(path, []))]
        if not all_blocks:
            messagebox.showwarning("没有数据", "请先添加并解析数据文件。")
            return
        try:
            area, confirmed = self._area_cm2()
        except ValueError as exc:
            messagebox.showerror("面积设置错误", str(exc))
            return

        points, fit, means = compute_cdl(all_blocks, area_cm2=area if confirmed else None)
        if not points or not means:
            messagebox.showwarning("无法计算 Cdl", "没有可用的前扫/回扫数据对。")
            return

        window = Toplevel(self.root)
        window.title(f"Cdl 拟合图 · {APP_NAME}")
        window.geometry("1060x900")
        window.minsize(900, 720)

        normalized = bool(confirmed and area)
        scale = (1000.0 / area) if normalized else 1000.0
        unit = "mA·cm⁻²" if normalized else "mA"

        # ------- 版式控制：与主窗口 CV 图完全同一套（尺寸/比例/字号/刻度） -------
        cdl_size = StringVar(master=window, value=self.fig_size.get())
        cdl_ratio = StringVar(master=window, value=self.fig_ratio.get())
        cdl_page_size = StringVar(master=window, value=self.page_custom.get())
        cdl_title = StringVar(master=window, value="")
        cdl_leg = StringVar(master=window, value="best")
        cdl_ticks = IntVar(master=window, value=5)
        coord_mode = StringVar(master=window, value="自动")
        xmin_v = StringVar(master=window, value="")
        xmax_v = StringVar(master=window, value="")
        ymin_v = StringVar(master=window, value="")
        ymax_v = StringVar(master=window, value="")
        robust_y = BooleanVar(master=window, value=True)
        show_cycles = BooleanVar(master=window, value=True)
        show_grid = BooleanVar(master=window, value=False)

        ctl = ttk.Frame(window, padding=(10, 8, 10, 0))
        ctl.pack(fill="x", side="top")
        ttk.Label(ctl, text="出版尺寸").grid(row=0, column=0, sticky="w")
        ttk.Combobox(ctl, textvariable=cdl_size, state="readonly", width=13,
                     values=tuple(PUB_WIDTHS_CM)).grid(row=0, column=1, sticky="w", padx=(4, 14))
        ttk.Label(ctl, text="比例").grid(row=0, column=2, sticky="w")
        ttk.Combobox(ctl, textvariable=cdl_ratio, state="readonly", width=16,
                     values=tuple(PUB_RATIOS)).grid(row=0, column=3, sticky="w", padx=(4, 6))
        ttk.Label(ctl, text="或 宽×高").grid(row=0, column=8, sticky="w")
        cdl_page = ttk.Entry(ctl, textvariable=cdl_page_size, width=10)
        cdl_page.grid(row=0, column=9, sticky="w", padx=(4, 14))
        ttk.Label(ctl, text="cm").grid(row=0, column=10, sticky="w")
        ttk.Label(ctl, text="刻度数").grid(row=0, column=4, sticky="w")
        ttk.Spinbox(ctl, from_=3, to=8, textvariable=cdl_ticks, width=5).grid(
            row=0, column=5, sticky="w", padx=(4, 14))
        ttk.Label(ctl, text="图例位置").grid(row=0, column=6, sticky="w")
        ttk.Combobox(ctl, textvariable=cdl_leg, state="readonly", width=12,
                     values=("best", "upper left", "upper right", "lower right", "lower left")).grid(
            row=0, column=7, sticky="w", padx=4)

        ttk.Label(ctl, text="图题（可留空）").grid(row=1, column=0, sticky="w", pady=(6, 0))
        ttk.Entry(ctl, textvariable=cdl_title, width=26).grid(
            row=1, column=1, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Label(ctl, text="坐标范围").grid(row=1, column=3, sticky="w", pady=(6, 0))
        coordframe = ttk.Frame(ctl)
        coordframe.grid(row=1, column=4, columnspan=4, sticky="w", pady=(6, 0))
        ttk.Combobox(coordframe, textvariable=coord_mode, state="readonly", width=5,
                     values=("自动", "手动")).pack(side="left")
        for text, var in ((" x", xmin_v), ("~", xmax_v), ("  y", ymin_v), ("~", ymax_v)):
            ttk.Label(coordframe, text=text).pack(side="left")
            ttk.Entry(coordframe, textvariable=var, width=7).pack(side="left")

        checks = ttk.Frame(ctl)
        checks.grid(row=2, column=0, columnspan=8, sticky="w", pady=(6, 2))
        ttk.Checkbutton(checks, text="显示逐圈点", variable=show_cycles).pack(side="left")
        ttk.Checkbutton(checks, text="纵轴忽略极端坏圈", variable=robust_y).pack(side="left", padx=10)
        ttk.Checkbutton(checks, text="显示网格", variable=show_grid).pack(side="left")
        ttk.Label(checks, text="预览版式 = 出图版式（同比例同字号）；复制/另存按 600 dpi 重绘出版图",
                  style="Hint.TLabel").pack(side="left", padx=12)

        preview_host = ttk.Frame(window, padding=(10, 4, 10, 0))

        def _num(var: StringVar):
            raw = str(var.get()).strip().replace(",", ".")
            try:
                return float(raw) if raw else None
            except ValueError:
                return None

        def manual_lim(lo_var, hi_var):
            if coord_mode.get() != "手动":
                return None
            lo, hi = _num(lo_var), _num(hi_var)
            if lo is None or hi is None or lo == hi:
                return None
            return (lo, hi) if lo < hi else (hi, lo)

        def page_cm():
            """(宽, 高) cm：优先用「宽×高」输入框，留空则 尺寸下拉 × 比例下拉。"""
            custom = parse_page_size(cdl_page_size.get())
            if custom:
                return custom
            width_cm = PUB_WIDTHS_CM.get(cdl_size.get(), 8.5)
            return width_cm, width_cm * PUB_RATIOS.get(cdl_ratio.get(), 0.72)

        def current_spec():
            """把窗口里的设置收成一份出图参数，预览与导出共用（保证所见即所得）。"""
            width_cm, height_cm = page_cm()
            return dict(width_cm=width_cm, ratio=height_cm / width_cm,
                        title=cdl_title.get().strip() or None,
                        ticks=max(2, int(cdl_ticks.get() or 5)),
                        legend_loc=cdl_leg.get() or "best",
                        xlim=manual_lim(xmin_v, xmax_v), ylim=manual_lim(ymin_v, ymax_v),
                        show_cycles=show_cycles.get(), grid=show_grid.get(),
                        fence=3.0 if robust_y.get() else float("inf"))

        state = {"fig": None, "canvas": None, "nav": None}

        def export_figure():
            """真正用于论文的出版图：画布严格等于 宽×高，字号为印刷磅值。"""
            spec = current_spec()
            width_cm = spec.pop("width_cm")
            figure = self._render_cdl_figure(points, means, fit, scale, unit, width_cm,
                                             font_scale=1.0, offscale_note=False, **spec)
            return width_cm, figure

        def do_copy():
            width_cm, figure = export_figure()
            self._copy_figure_obj(figure, width_cm)

        def do_save():
            width_cm, figure = export_figure()
            self._save_figure_dialog(figure, width_cm, "Cdl_Fit")

        def cdl_menu(event):
            if getattr(event, "button", None) != 3:
                return
            menu = Menu(window, tearoff=0)
            menu.add_command(label="复制图像到剪贴板（论文格式）", command=do_copy)
            menu.add_command(label="另存为图片…（PNG/PDF/SVG/TIFF）", command=do_save)
            gui = getattr(event, "guiEvent", None)
            try:
                menu.tk_popup(getattr(gui, "x_root", 0) or window.winfo_pointerx(),
                              getattr(gui, "y_root", 0) or window.winfo_pointery())
            finally:
                menu.grab_release()

        def build():
            """按当前设置重画预览：只放大画布与磅值，版式比例与出图完全一致。"""
            width_cm, height_cm = page_cm()
            font_scale = min(3.0, max(1.0, 7.6 * 2.54 / width_cm))   # 预览约 7.6 in 宽
            figure = self._render_cdl_figure(
                points, means, fit, scale, unit, width_cm,
                ratio=height_cm / width_cm,
                title=cdl_title.get().strip() or None,
                ticks=max(2, int(cdl_ticks.get() or 5)),
                legend_loc=cdl_leg.get() or "best",
                xlim=manual_lim(xmin_v, xmax_v), ylim=manual_lim(ymin_v, ymax_v),
                show_cycles=show_cycles.get(), grid=show_grid.get(),
                fence=3.0 if robust_y.get() else float("inf"),
                offscale_note=True, font_scale=font_scale)
            for key in ("nav", "canvas"):
                if state[key] is not None:
                    state[key].destroy()
                    state[key] = None
            canvas = FigureCanvasTkAgg(figure, master=preview_host)
            canvas.get_tk_widget().pack(expand=True)      # 不拉伸：像素比例保持 宽×比例
            canvas.draw()
            canvas.mpl_connect("button_press_event", cdl_menu)
            nav = NavigationToolbar2Tk(canvas, preview_host, pack_toolbar=False)
            nav.update()
            nav.pack(fill="x")
            state.update(fig=figure, canvas=canvas, nav=nav)

        for widget in (ctl.winfo_children() + coordframe.winfo_children() + checks.winfo_children()):
            if isinstance(widget, ttk.Combobox):
                widget.bind("<<ComboboxSelected>>", lambda _e: build())
            elif isinstance(widget, ttk.Entry):
                widget.bind("<Return>", lambda _e: build())
                widget.bind("<FocusOut>", lambda _e: build())
        for widget in ctl.winfo_children():
            if isinstance(widget, ttk.Spinbox):
                widget.configure(command=build)
                widget.bind("<Return>", lambda _e: build())
                widget.bind("<FocusOut>", lambda _e: build())
            if isinstance(widget, ttk.Checkbutton):
                widget.configure(command=build)

        if fit:
            lines = [f"E_mid = {fit['e_mid']:.4f} V   拟合依据：{fit.get('fit_basis', 'mean')}",
                     f"Cdl = {fit['Cdl_F'] * 1e6:.1f} µF   (R² = {fit['r2']:.4f})"]
            if normalized:
                lines.append(f"Cdl = {fit['Cdl_F_cm2'] * 1000:.3f} mF·cm⁻²   (A = {area:g} cm²)")
            else:
                lines.append("面积未确认：只输出 F，不输出 mF·cm⁻²")
            lines.append("单档校核：" + "、".join(
                f"{row[1]:g} mV/s → {row[11]:.3f} mF·cm⁻²" if normalized
                else f"{row[1]:g} mV/s → {row[10] * 1e6:.0f} µF" for row in means))
            for warning in (fit.get("warnings") or []):
                lines.append("⚠ " + warning)
                self._log("Cdl 警告：" + warning)
        else:
            lines = ["扫速不足两档，无法拟合斜率，只能给单档值。"]

        bar = ttk.Frame(window, padding=(10, 6, 10, 8))
        bar.pack(fill="x", side="bottom")
        ttk.Button(bar, text="复制图片到剪贴板", width=16, command=do_copy).pack(side="left")
        ttk.Button(bar, text="另存为图片…", width=12, command=do_save).pack(side="left", padx=6)
        ttk.Label(bar, text="画布右键同样可复制/另存；导出与预览同版式（Times New Roman，600 dpi）",
                  foreground="#666").pack(side="left", padx=8)

        ttk.Label(window, text="\n".join(lines), justify="left", padding=(12, 4),
                  wraplength=1000).pack(fill="x", side="bottom")

        preview_host.pack(fill="both", expand=True)
        build()
        self._log(lines[0] + "；" + lines[1])

    def export(self):
        if not self.files:
            messagebox.showwarning("没有数据", "请先添加数据文件。")
            return
        if not self.parsed or any(p not in self.parsed for p in self.files):
            self.parse_all()
        outdir = Path(self.output_dir.get()).expanduser()
        try:
            outdir.mkdir(parents=True, exist_ok=True)
            area, confirmed = self._area_cm2()
            if not any(self.parsed.values()):
                raise ValueError("没有可导出的 CV 数据。")

            shift, shift_desc = self._rhe_shift()
            result = export_csvs(self.files, self.parsed, outdir, area_cm2=area,
                                 confirmed=confirmed, reports=self.reports,
                                 potential_shift=shift)
            if shift:
                self._log(f"CSV 已附 E_RHE_V 列：{shift_desc}")

            stem = self.fig_stem.get().strip() or "CV_Overlay"
            width_cm = self._page_size_cm()[0]
            fig_dir = outdir / "Figures"
            fig_dir.mkdir(parents=True, exist_ok=True)
            self.plot_preview()
            pub_fig = self._render_publication_figure(width_cm)
            png_path = fig_dir / f"{stem}.png"
            pub_fig.savefig(png_path, dpi=600, facecolor="white")
            pdf_path = fig_dir / f"{stem}.pdf"
            pub_fig.savefig(pdf_path, format="pdf", facecolor="white")

            cdl_paths = []
            if result.cdl_fit:
                from ids_export import compute_cdl
                all_blocks = [b for path in self.files for b in cv_blocks(self.parsed.get(path, []))]
                points, fit_cdl, means = compute_cdl(all_blocks, area_cm2=area if confirmed else None)
                if fit_cdl and points and means:
                    norm = bool(confirmed and area)
                    cdl_fig = self._render_cdl_figure(
                        points, means, fit_cdl,
                        (1000.0 / area) if norm else 1000.0,
                        r"mA cm$^{-2}$" if norm else "mA", width_cm)
                    for suffix in (".png", ".pdf"):
                        target = fig_dir / f"Cdl_Fit{suffix}"
                        cdl_fig.savefig(target, dpi=600, facecolor="white")
                        cdl_paths.append(target)

            xlsx_path = outdir / "Summary" / "CVtoCdl_Analysis.xlsx"
            figures = [(png_path, "CV 叠图")]
            for path in cdl_paths:
                if path.suffix == ".png":
                    figures.append((path, "Cdl 拟合（ΔI/2 对扫速，含逐圈点与中位数）"))
            self._write_workbook(xlsx_path, area, confirmed, figures=figures, potential_note=shift_desc if shift else None)

            summary = (f"导出完成：单循环 {len(result.per_cycle)} 个 CSV，"
                       f"单文件 {len(result.per_file)} 个，总表 2 个，"
                       f"出版图 {stem}.png/.pdf（{width_cm:g} cm，600 dpi），Excel 内嵌 {len(figures)} 张图。")
            self.status.set(summary)
            self._log(summary)
            if result.cdl_fit:
                fit = result.cdl_fit
                self._log(f"Cdl @ {fit['e_mid']:.4f} V：{fit['Cdl_F'] * 1e6:.4g} µF "
                          f"({fit['Cdl_F'] * 1e6 / area:.4g} µF/cm²)，R²={fit['r2']:.4f}"
                          if confirmed and area else
                          f"Cdl @ {fit['e_mid']:.4f} V：{fit['Cdl_F'] * 1e6:.4g} µF，R²={fit['r2']:.4f}")
            for warning in result.warnings:
                self._log("说明：" + warning)
            if not self.silent:
                messagebox.showinfo("导出完成", f"{summary}\n\n{xlsx_path}\n{png_path}")

        except Exception as exc:
            self._log("导出失败：" + str(exc))
            self._log(traceback.format_exc())
            messagebox.showerror("导出失败", str(exc))

    def _write_workbook(self, target: Path, area, confirmed, figures=None, potential_note=None):
        all_blocks = [b for path in self.files for b in cv_blocks(self.parsed.get(path, []))]
        if not all_blocks:
            raise ValueError("没有可导出的 CV 数据。")

        wb = Workbook()
        readme = wb.active
        readme.title = "Readme"
        notes = [
            ("Software", f"{APP_NAME} {APP_VERSION}"),
            ("Scope", "IDS parser validated against the three supplied IviumSoft 4.1247 CV samples."),
            ("Data layout", "Per_Cycle/ one CSV per cycle; Per_File/ all cycles stacked; Summary/ CV and file tables."),
            ("Column order", "E_set_V = raw column 1 (exact staircase setpoint), "
                             "E_meas_V = raw column 3 (measured), I_A = raw column 2 (ampere)."),
            ("Column evidence", "setpoint is exact multiples of E step; measured carries ~0.2 mV offset and "
                                "last-digit noise; 0.25 s per point x 5 mV step = 20 mV/s matches Scanrate."),
            ("Raw values", "Current is never overwritten. j_mA_cm2 is an added column and only exists when "
                           "the electrode area is confirmed."),
            ("Cdl", "Cdl = slope of (I_forward - I_reverse)/2 against scan rate (V/s). "
                    "F/cm2 only when area is confirmed."),
            ("Processing", "No smoothing, baseline subtraction, interpolation beyond the Cdl midpoint, "
                           "outlier rejection or normalisation of raw columns."),
            ("Reproducibility", "SHA256, cycle source, start/end time, scan rate and raw numeric columns are kept."),
            ("Figures", "CV overlay and Cdl fit are embedded on the Figures sheet (800 px wide preview); "
                        "the original 600 dpi PNG/PDF files are in the Figures folder."),
            ("Potential", potential_note or "E is the raw Ivium potential; no reference conversion applied."),
        ]
        for row in notes:
            readme.append(row)

        header, rows = cycle_summary_table(all_blocks, self.reports, area, confirmed)
        ws = wb.create_sheet("CV_Summary")
        ws.append(header)
        for row in rows:
            ws.append(row)

        header, rows = file_summary_table(all_blocks, self.reports, area, confirmed)
        ws = wb.create_sheet("File_Summary")
        ws.append(header)
        for row in rows:
            ws.append(row)

        header, rows = per_file_table(all_blocks, area)
        ws = wb.create_sheet("CV_Raw_Data")
        ws.append(header)
        for row in rows:
            ws.append(row)

        points, fit, means = compute_cdl(all_blocks, area_cm2=area if confirmed else None)
        ws = wb.create_sheet("Cdl")
        ws.append(["Cdl 分析：由 CV 中点电流差对扫速线性拟合"])
        ws.append(["计算式", "ΔI = I_forward − I_reverse（同一 E_mid 上插值）；"
                            "Cdl = slope(ΔI/2, v) / A，v 单位 V/s，A 为几何电极面积"])
        ws.append(["E_mid / V", fit["e_mid"] if fit else None,
                   "扫速范围 / mV·s⁻¹", " / ".join(fmt(m[1], 6) for m in means) if means else None])
        ws.append(["电极面积 / cm²", area if confirmed and area else "未确认（不归一化）",
                   "面积来源", "方法块 BCcontrol.Area（AreaUnit=1）"])
        ws.append([])

        table_header = ["scan_rate_mV_s", "scan_rate_V_s", "n_cycles", "delta_I_median_A",
                        "delta_I_half_median_mA", "delta_j_half_median_mA_cm2",
                        "Cdl_from_this_rate_F", "Cdl_from_this_rate_mF_cm2",
                        "max_deviation_pct", "n_outlier_cycles"]
        ws.append(table_header)
        first_data_row = ws.max_row + 1
        for row in means:
            ws.append([row[1], row[2], row[3], row[8], row[9] * 1000.0,
                       (row[9] * 1000.0 / area) if (confirmed and area) else None,
                       row[10], row[11] if confirmed else None, row[12], row[13]])
        last_data_row = ws.max_row
        ws.append([])
        ws.append(["拟合结果（各档 ΔI/2 中位数对 v 最小二乘；均值已列在 CSV 里备查）"])
        if fit:
            ws.append(["Cdl / F", fit["Cdl_F"]])
            ws.append(["Cdl / µF", fit["Cdl_F"] * 1e6])
            if confirmed and fit["Cdl_F_cm2"]:
                ws.append(["Cdl / F·cm⁻²", fit["Cdl_F_cm2"]])
                ws.append(["Cdl / mF·cm⁻²", fit["Cdl_F_cm2"] * 1000.0])
            else:
                ws.append(["Cdl / F·cm⁻²", "未确认面积，未归一化"])
                ws.append(["Cdl / mF·cm⁻²", "未确认面积，未归一化"])
            ws.append(["截距 / A", fit["intercept"]])
            ws.append(["R²", fit["r2"]])
            ws.append(["拟合自由度", f"{fit['n_rates']} 档扫速 × 每档 ΔI 中位数，{fit['n_cycles']} 圈参与"])
            ws.append(["单档校核 / mF·cm⁻²", "各扫速单独算出的 Cdl（见上表第 8 列），应与拟合值接近"])
            for warning in (fit.get("warnings") or []):
                ws.append(["⚠ 数据提示", warning])

        if fit:
            chart = ScatterChart()
            chart.title = "Cdl：Δj/2 对扫速" if (confirmed and area) else "Cdl：ΔI/2 对扫速"
            chart.x_axis.title = "scan rate / mV·s⁻¹"
            chart.y_axis.title = "Δj/2 / mA·cm⁻²" if (confirmed and area) else "ΔI/2 / mA"
            chart.height = 8.5
            chart.width = 15
            value_col = 6 if (confirmed and area) else 5
            xs = Reference(ws, min_col=1, min_row=first_data_row, max_row=last_data_row)
            ys = Reference(ws, min_col=value_col, min_row=first_data_row - 1, max_row=last_data_row)
            series = Series(ys, xs, title="Δj/2" if (confirmed and area) else "ΔI/2")
            chart.x_axis.axPos = "b"
            chart.y_axis.axPos = "l"
            chart.x_axis.delete = False
            chart.y_axis.delete = False
            series.marker.symbol = "circle"
            series.trendline = Trendline(trendlineType="linear")
            chart.series.append(series)
            ws.add_chart(chart, f"L{first_data_row}")

        ws.column_dimensions["A"].width = 22
        for column in "BCDEFGHIJ":
            ws.column_dimensions[column].width = 20
        for cell in ws[1]:
            cell.font = Font(bold=True, size=12)
        for cell in ws[6]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="244062")
            cell.alignment = Alignment(horizontal="center")

        for ws in wb.worksheets:
            if ws.title in {"Readme", "Cdl", "Figures"}:
                if ws.title == "Readme":
                    ws.column_dimensions["A"].width = 20
                    ws.column_dimensions["B"].width = 96
                    for cell in ws["A"]:
                        cell.font = Font(bold=True)
                continue
            ws.freeze_panes = "A2"
            ws.auto_filter.ref = ws.dimensions
            for cell in ws[1]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="244062")
                cell.alignment = Alignment(horizontal="center")
            for column_cells in ws.columns:
                longest = max((len(str(c.value)) if c.value is not None else 0
                               for c in list(column_cells)[:250]), default=10)
                ws.column_dimensions[get_column_letter(column_cells[0].column)].width = min(max(longest + 2, 12), 42)

        if figures:
            ws = wb.create_sheet("Figures")
            ws["A1"] = f"出版图（Times New Roman，600 dpi，{self.fig_size.get()}）"
            ws["A1"].font = Font(bold=True, size=12)
            ws["A2"] = "双击/右键图片可另存为原始 PNG 投稿用；本页为预览与存档，图片同时保存在 Figures/ 目录。"
            ws.column_dimensions["A"].width = 3
            anchor = 4
            for path, caption in figures:
                path = Path(path)
                if not path.exists():
                    continue
                ws.cell(row=anchor, column=1, value=caption).font = Font(bold=True)
                image = XLImage(str(path))
                try:  # 600 dpi 原图宽近 2000 px，按显示宽度 800 px 等比缩放
                    from PIL import Image as PILImage
                    with PILImage.open(path) as raw:
                        width0, height0 = raw.size
                    ratio = 800.0 / width0
                    image.width = int(width0 * ratio)
                    image.height = int(height0 * ratio)
                except Exception:
                    pass
                ws.add_image(image, f"A{anchor + 1}")
                anchor += int(getattr(image, "height", 600) / 16) + 3

        wb.save(target)


def _frozen_selftest(target: Path) -> int:
    """打包后自检：出版图渲染 + 剪贴板写入（结果写文件，供无控制台的 exe 核对）。"""
    lines = []
    try:
        icon = resource_path("app.ico")
        lines.append(f"icon={icon.exists()} ({icon})")
        lines.append(f"font={font_manager.findfont('Times New Roman', fallback_to_default=False)}")
        figure = Figure(figsize=(8.5 / 2.54, 8.5 * 0.72 / 2.54))
        axis = figure.add_subplot(111)
        axis.plot([0, 1, 2], [0, 1, 0], "o-", ms=3)
        axis.set_xlabel("E / V")
        axis.set_ylabel("I / mA")
        png = target.with_suffix(".png")
        figure.savefig(png, dpi=600, facecolor="white")
        lines.append(f"png={png.stat().st_size}")
        for suffix, fmt in ((".pdf", "pdf"), (".svg", "svg"), (".tif", "tiff")):
            out = target.with_suffix(suffix)
            figure.savefig(out, format=fmt, dpi=600, facecolor="white")
            lines.append(f"{suffix}={out.stat().st_size}")
            out.unlink(missing_ok=True)
        buf = io.BytesIO()
        figure.savefig(buf, format="png", dpi=600)
        _copy_png_to_clipboard(buf.getvalue())
        import ctypes
        lines.append(f"clipboard_cf_dib={ctypes.windll.user32.IsClipboardFormatAvailable(8)}")
        lines.append("OK")
    except Exception:
        lines.append("FAIL " + traceback.format_exc())
    target.write_text("\n".join(lines), encoding="utf-8")
    return 0 if lines[-1] == "OK" else 1


def crash_log_path() -> Path:
    """异常日志落地位置（打包后没有控制台，出错时靠它定位）。"""
    base = Path(os.environ.get("TEMP") or Path.home())
    return base / "CVtoCdl_error.log"


def _install_crash_log() -> None:
    """把未捕获异常写进日志；打包成 windowed exe 后只看得到一行“Unhandled exception”。"""

    def hook(exc_type, exc, tb):
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        try:
            with open(crash_log_path(), "a", encoding="utf-8") as fh:
                fh.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} =====\n{text}")
        except Exception:
            pass
        if not os.environ.get("IVIUM_CRASH_SILENT"):
            try:
                messagebox.showerror("程序出错", f"{exc}\n\n详细信息已写入：\n{crash_log_path()}")
            except Exception:
                pass

    sys.excepthook = hook


def main():
    _install_crash_log()
    if "--selftest" in sys.argv:
        args = [a for a in sys.argv[1:] if a != "--selftest"]
        target = Path(args[0]) if args else Path.home() / "cv_to_cdl_selftest.txt"
        raise SystemExit(_frozen_selftest(target))
    root = TkinterDnD.Tk() if HAS_DND else Tk()
    app = IviumDataStudio(root)
    if len(sys.argv) > 1:
        app._add_paths([Path(p) for p in sys.argv[1:]])
    root.mainloop()
    # 收尾：mainloop 已由 close() 结束，这里只把窗口藏起来就强制退出进程。
    # 不能调用 root.destroy()：TkAgg 画布销毁时会卡住，窗口没了但进程留在后台。
    try:
        root.withdraw()
    except Exception:
        pass
    # windowed 打包后 sys.stdout / stderr 是 None，flush 前必须判空
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None:
                stream.flush()
        except Exception:
            pass
    os._exit(0)

if __name__ == "__main__":
    main()


















