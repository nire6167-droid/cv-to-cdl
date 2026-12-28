"""拖拽导入的回归测试（会短暂创建并隐藏一个 Tk 窗口）。

Run with:  python tests\test_dnd.py
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app as appmod  # noqa: E402

SAMPLES = sorted((ROOT / "sample_data").glob("*.ids"))


class FakeDropEvent:
    def __init__(self, data: str):
        self.data = data
        self.action = "copy"


def main() -> int:
    if not appmod.HAS_DND:
        print("SKIP tkinterdnd2 未安装，拖拽不可用（软件本身仍可运行）")
        return 0
    if not SAMPLES:
        print("SKIP 缺少 sample_data")
        return 0

    root = appmod.TkinterDnD.Tk()
    root.withdraw()
    ui = appmod.IviumDataStudio(root)
    root.update()

    # 1) 文件夹展开 + 扩展名过滤
    files, dropped = ui._collect_ids([str(ROOT / "sample_data"), str(ROOT / "README_zh.md")])
    assert len(files) == 3, files
    assert dropped == 1, dropped
    print(f"PASS _collect_ids: 文件夹展开 {len(files)} 个 .ids，忽略 {dropped} 个非 ids")

    # 2) 走真实拖拽回调
    ui._on_drop(FakeDropEvent(" ".join("{%s}" % p for p in SAMPLES)))
    root.update()
    assert len(ui.files) == 3, ui.files
    assert len(ui.parsed) == 3
    assert all(len(v) == 30 for v in ui.parsed.values()), [len(v) for v in ui.parsed.values()]
    print("PASS 拖拽导入：3 个文件、各 30 圈 CV 全部解析")

    # 3) 重复拖入不重复添加
    ui._on_drop(FakeDropEvent(" ".join("{%s}" % p for p in SAMPLES)))
    root.update()
    assert len(ui.files) == 3, ui.files
    print("PASS 重复拖入同一批文件不会重复计数")

    # 4) 拖入无关文件不会崩
    ui._on_drop(FakeDropEvent("{%s}" % (ROOT / "README_zh.md")))
    root.update()
    assert len(ui.files) == 3
    print("PASS 拖入 .md 被忽略且不报错")

    root.destroy()
    print("All drag-and-drop tests passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
