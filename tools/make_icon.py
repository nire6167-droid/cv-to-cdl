"""生成 CV 循环图标的脚本：用样本 CV 曲线画一枚圆角方形图标，导出多尺寸 app.ico。

Run:  python tools\make_icon.py
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import rcParams  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from ids_parser import cv_blocks, parse_path  # noqa: E402

SIZE = 1024
ACCENT = "#1f5fbf"
ACCENT_2 = "#2a7ad6"
BG = "#ffffff"


def cv_curve(base: float = 0.42, peak: float = 0.62, sigma: float = 0.30):
    """标准蝴蝶形 CV（双电层基线 + 一对可逆峰）；两端近乎垂直收口，小尺寸也认得出。"""
    import numpy as np

    x = np.linspace(-1.0, 1.0, 220)
    forward = base + peak * np.exp(-((x + 0.32) / sigma) ** 2) - 0.10 * x
    reverse = -base - peak * np.exp(-((x - 0.32) / sigma) ** 2) - 0.10 * x
    xs = np.concatenate([x, x[::-1], [x[0]]])
    ys = np.concatenate([forward, reverse[::-1], [forward[0]]])
    return xs.tolist(), ys.tolist()


def render_curve(with_axes: bool, line_width: float, box: float, **curve_args) -> Image.Image:
    xs, ys = cv_curve(**curve_args)
    rcParams.update({"figure.dpi": 100, "savefig.transparent": True})
    fig = plt.figure(figsize=(SIZE / 100 / 2, SIZE / 100 / 2), dpi=200)
    ax = fig.add_axes([box / 2, box / 2, 1 - box, 1 - box])
    if with_axes:
        for side in ("left", "bottom"):
            ax.spines[side].set_visible(True)
            ax.spines[side].set_linewidth(6)
            ax.spines[side].set_color("#a8bdd6")
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
    else:
        ax.set_axis_off()
    ax.set_xticks([])
    ax.set_yticks([])
    ax.margins(x=0.06, y=0.10)
    ax.plot(xs, ys, color=ACCENT, linewidth=line_width, solid_capstyle="round", solid_joinstyle="round")
    out = ROOT / "tools" / "_curve.png"
    fig.savefig(out, transparent=True, dpi=200)
    plt.close(fig)
    return Image.open(out).convert("RGBA")


def _plate(curve: Image.Image) -> Image.Image:
    """把曲线放进白色圆角方形底板（透明外角）。"""
    canvas = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    inner = int(SIZE * 0.80)
    curve.thumbnail((inner, inner), Image.LANCZOS)
    canvas.alpha_composite(curve, ((SIZE - curve.width) // 2, (SIZE - curve.height) // 2))
    plate = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(plate)
    pad = int(SIZE * 0.04)
    draw.rounded_rectangle([pad, pad, SIZE - pad, SIZE - pad], radius=int(SIZE * 0.20),
                           fill=BG, outline="#c9d6e8", width=int(SIZE * 0.012))
    plate.alpha_composite(canvas)
    return plate


def write_ico(frames: list[Image.Image], target: Path) -> Path:
    """手写 ICO：每个尺寸用各自的图（PIL 的 save(sizes=...) 只会从单张图重采样）。"""
    import struct

    blobs = []
    for frame in frames:
        buffer = __import__("io").BytesIO()
        frame.save(buffer, format="PNG")
        blobs.append(buffer.getvalue())

    header = struct.pack("<HHH", 0, 1, len(frames))
    offset = len(header) + 16 * len(frames)
    entries = b""
    for frame, blob in zip(frames, blobs):
        size = frame.width
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(blob), offset)
        offset += len(blob)
    target.write_bytes(header + entries + b"".join(blobs))
    return target


def build_icon() -> Path:
    # 大尺寸带坐标轴（看得出是电化学曲线），小尺寸只留加粗曲线（16–32 px 仍认得出）
    sharp = dict(peak=1.05, sigma=0.22, base=0.30)
    full = _plate(render_curve(with_axes=True, line_width=10, box=0.22, **sharp))
    compact = _plate(render_curve(with_axes=False, line_width=15, box=0.10, **sharp))

    sizes = [16, 24, 32, 48, 64, 128, 256]
    frames = [compact.resize((s, s), Image.LANCZOS) if s <= 32 else full.resize((s, s), Image.LANCZOS)
              for s in sizes]
    out = write_ico(frames, ROOT / "app.ico")
    preview = ROOT / "tools" / "icon_preview.png"
    full.resize((512, 512), Image.LANCZOS).save(preview)
    (ROOT / "tools" / "_curve.png").unlink(missing_ok=True)
    return out


if __name__ == "__main__":
    path = build_icon()
    print(f"{path}  {path.stat().st_size} bytes")
