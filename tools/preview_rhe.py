"""演示：把电位校正到 RHE 后的界面与出版图（不落盘到项目，仅用于交付截图）。"""
import ctypes
import sys
from ctypes import wintypes
from pathlib import Path

PROJ = Path(r"F:\下载\IviumDataStudio_Windows_Project_v0.1.0\IviumDataStudio")
sys.path.insert(0, str(PROJ))

from PIL import Image  # noqa: E402

import app as appmod  # noqa: E402

OUT = Path(r"C:\Users\李世民\AppData\Local\Temp")


def capture(hwnd, path: Path):
    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    w, h = rect.right - rect.left, rect.bottom - rect.top
    hdc = user32.GetWindowDC(hwnd)
    mdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    gdi32.SelectObject(mdc, bmp)
    user32.PrintWindow(hwnd, mdc, 3)

    class BH(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                    ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                    ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD)]

    bi = BH()
    bi.biSize = ctypes.sizeof(BH)
    bi.biWidth, bi.biHeight = w, -h
    bi.biPlanes, bi.biBitCount, bi.biCompression = 1, 32, 0
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
    Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB").save(path)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mdc)
    user32.ReleaseDC(hwnd, hdc)
    print("saved", path, w, h)


def main():
    root = appmod.TkinterDnD.Tk() if appmod.HAS_DND else appmod.Tk()
    ui = appmod.IviumDataStudio(root)
    ui.silent = True
    ui._add_paths([str(p) for p in sorted((PROJ / "sample_data").glob("*.ids"))])
    root.update()
    ui.ref_mode.set("Hg/HgO（1 M KOH，E°=0.098 V）")
    ui.ph_value.set("14")
    ui._apply_potential_correction()
    for _ in range(20):
        root.update()
        root.after(40)
    fig = ui._render_publication_figure(8.5)
    fig.savefig(OUT / "cv_rhe_panel.png", dpi=600, facecolor="white")
    print("figure: x", [round(v, 3) for v in fig.axes[0].get_xlim()],
          "xlabel", fig.axes[0].get_xlabel())
    capture(int(root.wm_frame(), 16), OUT / "ui_rhe.png")
    root.destroy()


if __name__ == "__main__":
    main()
