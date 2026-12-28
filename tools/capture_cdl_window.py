"""截取 Cdl 拟合图窗口（v0.5.9：窗口内可调尺寸/比例/刻度/图例/坐标），用于交付说明。"""
import ctypes
import sys
from ctypes import wintypes
from pathlib import Path

PROJ = Path(r"F:\下载\IviumDataStudio_Windows_Project_v0.1.0\IviumDataStudio")
sys.path.insert(0, str(PROJ))

from PIL import Image  # noqa: E402

import app as appmod  # noqa: E402

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else r"C:\Users\李世民\AppData\Local\Temp\cdl_window_054.png")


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

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                    ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                    ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD)]

    bi = BITMAPINFOHEADER()
    bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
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
    ui.area_confirmed.set(True)          # 归一化出 mF·cm⁻²，截图更接近论文图
    ui.show_cdl_analysis()
    for _ in range(60):
        root.update()
        root.after(50)
    target = None
    for child in root.winfo_children():
        if child.winfo_class() == "Toplevel" and "Cdl" in child.title():
            target = int(child.wm_frame(), 16)
    if not target:
        raise SystemExit("没找到 Cdl 窗口")
    root.update()
    capture(target, OUT)
    root.destroy()


if __name__ == "__main__":
    main()
