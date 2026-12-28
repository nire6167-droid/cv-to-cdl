"""通用数据读取层：Ivium .ids 之外，再接住辰华 CHI、普林斯顿/输力强导出的
TXT/CSV，以及 Excel（.xlsx/.xls）表格里的 CV 数据。

设计原则
--------
1. 不改动 Ivium 的解析路径：`.ids` 仍然走 ids_parser.parse_path()，本模块只在
   其它扩展名时接管，产出的仍是 IDSBlock，所以画图、导出、Cdl 计算全部复用。
2. 统一内部物理量纲：电位 V、电流 A、扫速 V/s。原文单位写在哪都先归一，
   归一动作记进 ParseReport.warnings，界面上能看见。
3. 认不出扫速就留 None：Cdl 只统计有扫速的块，宁可少算也不瞎猜。

支持的输入
----------
- 辰华 CHI：CV 导出的 .txt（表头 “Potential/V, Current/A”）
- 通用文本：逗号 / 分号 / 制表符 / 空格分隔的两列或多列数值表
- Excel：.xlsx / .xls，取第一个工作表里第一段数值表

不支持（会给出明确提示）
------------------------
- 辰华 .cor、其它厂商的二进制原始文件：请先在原厂软件里导出 TXT/CSV。
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional, Sequence

from ids_parser import IDSBlock, ParseReport

TEXT_SUFFIXES = {".txt", ".csv", ".tsv", ".dat", ".prn"}
EXCEL_SUFFIXES = {".xlsx", ".xlsm", ".xls"}
BINARY_HINTS = {".cor": "辰华 .cor 是二进制文件", ".bin": "厂商二进制原始文件",
                ".mpr": "Autolab .mpr 是二进制文件", ".dta": "EC-Lab .dta 为二进制/专用格式"}

MAX_ROWS = 2_000_000

# 表头关键词 → 单位换算到 V / A 的系数
_POTENTIAL_WORDS = ("potential", "volt", "voltage", "e/v", "e (v)", "电位", "电压", "eref", "ewe")
_CURRENT_WORDS = ("current", "curr", "i/a", "i (a)", "电流", "amps", "amp")
_UNIT_SCALE = {
    "v": 1.0, "mv": 1e-3, "uv": 1e-6, "µv": 1e-6,
    "a": 1.0, "ma": 1e-3, "ua": 1e-6, "µa": 1e-6, "na": 1e-9, "pa": 1e-12,
}


@dataclass
class _Number:
    value: float
    decimals_used: bool = False


def _read_text(path: Path) -> str:
    """按常见编码依次尝试；电化学工作站导出的 txt 常是 GBK。"""
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gbk", "cp936", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _split_cells(line: str) -> list[str]:
    """按分隔符拆一行：制表符 > 分号 > 逗号 > 连续空格。"""
    if "\t" in line:
        return [c.strip() for c in line.split("\t")]
    if line.count(";") >= max(1, line.count(",")):
        return [c.strip() for c in line.split(";")]
    if "," in line:
        return [c.strip() for c in next(csv.reader([line]))]
    return line.split()


def _to_float(token: str) -> Optional[float]:
    """把一个单元格转成 float：去掉单位、符号、百分号；逗号当小数点。"""
    if token is None:
        return None
    text = str(token).strip().replace("\u2212", "-").replace("−", "-").replace("+", "")
    if not text:
        return None
    text = text.replace("E", "e").replace("D", "e")
    # 只保留数字、符号、小数点、指数
    cleaned = re.sub(r"[^0-9eE\.\-\+]", "", text)
    if cleaned.count("e") > 1 or cleaned in {"-", ".", "-."}:
        return None
    # "1,23" 这类欧洲写法：逗号在小数位
    if re.fullmatch(r"[-\+]?\d+,\d+", text):
        cleaned = text.replace(",", ".")
    try:
        return float(cleaned)
    except ValueError:
        return None


def _numeric_cols(cells: Sequence[str]) -> list[tuple[int, float]]:
    out = []
    for idx, cell in enumerate(cells):
        value = _to_float(cell)
        if value is not None:
            out.append((idx, value))
    return out


def _unit_scale_from_text(text: str, kind: str) -> tuple[Optional[float], Optional[str]]:
    """从表头文本里推断单位。返回 (换算系数, 单位原文)。"""
    low = text.lower()
    words = _POTENTIAL_WORDS if kind == "e" else _CURRENT_WORDS
    if not any(w in low for w in words):
        return None, None
    # 先找显式单位记号，长的先匹配（µA 不要被 A 抢先）
    pattern = r"(µ|u|m|n|p)?(v|a)\b" if kind == "e" else r"(µ|u|m|n|p)?(a)\b"
    for match in re.finditer(pattern, low):
        prefix, base = match.group(1) or "", match.group(2)
        if kind == "e" and base != "v":
            continue
        if kind == "i" and base != "a":
            continue
        key = (prefix + base).replace("µ", "u")
        if key in _UNIT_SCALE:
            return _UNIT_SCALE[key], match.group(0)
    return None, None


def _scan_rate_from_text(text: str) -> Optional[float]:
    """从表头/文件名里找扫速，统一成 V/s。"""
    patterns = [
        r"scan\s*rate[^0-9\-]{0,20}([-\d.]+)\s*(mv|v)\s*[\/·_\s]*\s*(?:s|sec)",
        # "Scan Rate (V/s): 0.02" 这类单位在前、数字在后的写法
        r"scan\s*rate[^0-9\-]{0,20}(mv|v)\s*[\/·_\s]*\s*s(?:ec)?[^0-9\-]{0,10}([-\d.]+)",
        r"扫速[^0-9\-]{0,10}([-\d.]+)\s*(mv|v)",
        r"([-\d.]+)\s*(mv|v)\s*[\/·_\s]*\s*s(?:ec)?(?:-1|\^-1|⁻¹)?",
    ]
    for pattern in patterns:
        for match in re.finditer(pattern, text, flags=re.IGNORECASE):
            first, second = match.group(1), match.group(2)
            # 有的写法是「数字+单位」，有的是「单位 : 数字」，按内容判断谁是谁
            if re.fullmatch(r"[A-Za-zµ]+", first or ""):
                unit, number = first, second
            else:
                number, unit = first, second
            try:
                value = float(number)
            except (TypeError, ValueError):
                continue
            if value <= 0:
                continue
            scale = 1e-3 if unit.lower().startswith("m") else 1.0
            return value * scale
    return None


def _scan_rate_from_name(path: Path) -> Optional[float]:
    """文件名里的 20mV / 20 mVs-1 / 0.02V/s 之类。"""
    name = path.stem
    if rate := _scan_rate_from_text(name):
        return rate
    match = re.search(r"(?:^|[^0-9])([-\d.]+)\s*m\s*v\s*[\/·_\s]*\s*s", name, flags=re.IGNORECASE)
    if match:
        try:
            value = float(match.group(1))
        except ValueError:
            return None
        return value * 1e-3 if value > 0 else None
    return None


def _turning_points(values: Sequence[float], min_amp: float) -> list[int]:
    """找出电位真正的折返点（三角形波的顶点）。

    ``min_amp`` 是「反向走了足够远」的门槛：实测电位有噪声，不设门槛会在顶点
    附近抖出一串假折返；取窗口跨度的 30%，抖动就淹不掉真正的顶点。
    """
    n = len(values)
    if n < 3:
        return []
    direction = 1 if values[1] >= values[0] else -1
    extreme = 0
    turns: list[int] = []
    for i in range(1, n):
        v = values[i]
        if direction >= 0:
            if v > values[extreme]:
                extreme = i
            elif values[extreme] - v > min_amp:
                turns.append(extreme)
                direction, extreme = -1, i
        else:
            if v < values[extreme]:
                extreme = i
            elif v - values[extreme] > min_amp:
                turns.append(extreme)
                direction, extreme = 1, i
    return turns


def _split_cycles(potential: Sequence[float], current: Sequence[float],
                  tol_frac: float = 0.05, min_points: int = 40) -> list[tuple[int, int]]:
    """按「折返点回到起点电位」切循环，返回各圈的 [起, 止] 下标。

    CV 文件常常把多圈连在一起导出；不切的话 `最后一个循环` 只会拿到整串数据，
    回折点判断也会落在第一圈的顶点。切不开就整串当一圈。
    """
    n = len(potential)
    if n < min_points + 1:
        return [(0, n)] if n else []
    span = max(potential) - min(potential)
    if span <= 0:
        return [(0, n)]
    tol = max(span * tol_frac, 1e-9)
    start = potential[0]
    cuts = [0]
    for idx in _turning_points(potential, 0.3 * span):
        if abs(potential[idx] - start) <= tol and idx - cuts[-1] >= min_points:
            cuts.append(idx)
    cuts.append(n - 1)
    # 折返点是两圈共用的那个点，后一圈从它之后开始，避免每圈多一个重复起点
    segments = [(0 if k == 0 else cuts[k] + 1, cuts[k + 1]) for k in range(len(cuts) - 1)]
    cycles = [(lo, hi) for lo, hi in segments if hi - lo + 1 >= min_points]
    return cycles or [(0, n - 1)]


def _make_block(path: Path, rows: list[list[float]], rate_v_s: Optional[float], cycle: int,
                tech: str, sha: str, warnings: list[str], area_value: Optional[float] = None):
    """把 [E, I, E] 行包成 IDSBlock，字段对齐 Ivium 的那套语义。"""
    e_vals = [r[0] for r in rows]
    return IDSBlock(
        source_file=str(path),
        block_index=cycle - 1,
        method="Cyclic Voltammetry",
        technique=tech,
        scan_rate_V_s=rate_v_s,
        start_time=None,
        end_time=None,
        cycle=cycle,
        cycle_label=f"cycle {cycle}",
        cycle_source="text-order",
        n_columns=3,
        n_points=len(rows),
        e_start_V=e_vals[0] if e_vals else None,
        vertex1_V=max(e_vals) if e_vals else None,
        vertex2_V=min(e_vals) if e_vals else None,
        e_step_V=None,
        n_scans_setting=None,
        current_range=None,
        area_value=area_value,
        area_unit_code=1 if area_value else None,
        instrument_serial=None,
        software_version_raw=tech,
        sha256=sha,
        data=rows,
    )


def _blocks_from_table(path: Path, table: list[list[float]], header_text: str,
                       tech: str, sha: str) -> tuple[list[IDSBlock], list[str]]:
    """把「两列以上数值」整理成若干 CV 块，并给出单位/扫速的说明。"""
    warnings: list[str] = []
    if len(table) < 5:
        return [], [f"{path.name}：有效数值只有 {len(table)} 行，太少"]

    scale_e, unit_e = _unit_scale_from_text(header_text, "e")
    scale_i, unit_i = _unit_scale_from_text(header_text, "i")
    if scale_e is None:
        scale_e = 1.0
        peak_e = max(abs(v) for v in (row[0] for row in table))
        if peak_e > 20:               # 电位超过 20 还当 V 就不合常理
            scale_e = 1e-3
            warnings.append(f"{path.name}：表头没写电位单位，按 mV 处理")
        else:
            warnings.append(f"{path.name}：表头没写电位单位，按 V 处理")
    if scale_i is None:
        scale_i = 1.0
        warnings.append(f"{path.name}：表头没写电流单位，按 A 处理（若电流看着小 1000 倍，"
                        f"请确认原文件单位）")

    rows: list[list[float]] = []
    for row in table:
        e = row[0] * scale_e
        i = row[1] * scale_i
        rows.append([e, i, e])

    rate = _scan_rate_from_text(header_text)
    if rate is None:
        rate = _scan_rate_from_name(path)
    if rate is None:
        warnings.append(f"{path.name}：没识别到扫速（文件头与文件名都没有），"
                        f"该文件不参与 Cdl 拟合，但能正常画 CV 与导出")

    blocks: list[IDSBlock] = []
    e_all = [r[0] for r in rows]
    cycles = _split_cycles(e_all, [r[1] for r in rows])
    if len(cycles) > 1:
        warnings.append(f"{path.name}：文件里识别到 {len(cycles)} 个完整循环，已按圈切开")
    for idx, (lo, hi) in enumerate(cycles, start=1):
        part = rows[lo:hi + 1]
        if len(part) < 5:
            continue
        blocks.append(_make_block(path, part, rate, idx, tech, sha, warnings))
    return blocks, warnings


def _load_text(path: Path) -> tuple[list[IDSBlock], ParseReport]:
    text = _read_text(path)
    lines = text.splitlines()
    header_chunks: list[str] = []
    table: list[list[float]] = []
    started = False
    for line in lines[:4000]:
        if not line.strip():
            if started and len(table) > 5:
                break
            continue
        cells = _split_cells(line)
        numbers = _numeric_cols(cells)
        if len(numbers) >= 2:
            started = True
            table.append([numbers[0][1], numbers[1][1]])
            if len(table) >= MAX_ROWS:
                break
        elif started and table:
            break                       # 数值段结束（遇到下一段表头或说明）
        else:
            header_chunks.append(line)
    header_text = "\n".join(header_chunks[:40])
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    tech = "CHI text" if "chi" in header_text.lower() or "辰华" in header_text else "text table"
    blocks, warnings = _blocks_from_table(path, table, header_text, tech, sha)
    report = ParseReport(source_file=str(path), sha256=sha, n_markers=0,
                         n_blocks=len(blocks), warnings=warnings)
    return blocks, report


def _load_excel(path: Path) -> tuple[list[IDSBlock], ParseReport]:
    from openpyxl import load_workbook

    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    book = load_workbook(path, read_only=True, data_only=True)
    title = book.sheetnames[0]
    try:
        sheet = book[title]
        header_chunks: list[str] = []
        table: list[list[float]] = []
        started = False
        for row in sheet.iter_rows(values_only=True):
            cells = ["" if c is None else str(c) for c in row]
            numbers = _numeric_cols(cells)
            if len(numbers) >= 2:
                started = True
                table.append([numbers[0][1], numbers[1][1]])
                if len(table) >= MAX_ROWS:
                    break
            elif started and table:
                break
            else:
                header_chunks.append(" ".join(c for c in cells if c))
    finally:
        book.close()
    header_text = "\n".join(header_chunks[:40])
    blocks, warnings = _blocks_from_table(path, table, header_text, "Excel sheet", sha)
    warnings.insert(0, f"{path.name}：取第一个工作表 {title!r} 的第一段数值表")
    report = ParseReport(source_file=str(path), sha256=sha, n_markers=0,
                         n_blocks=len(blocks), warnings=warnings)
    return blocks, report


def load_generic(path: str | Path) -> tuple[list[IDSBlock], ParseReport]:
    """读取非 .ids 的数据文件（TXT / CSV / Excel）；不支持的格式给出明确原因。"""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in EXCEL_SUFFIXES:
        return _load_excel(path)
    if suffix in TEXT_SUFFIXES:
        return _load_text(path)
    hint = BINARY_HINTS.get(suffix, "未知格式")
    sha = hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else ""
    return [], ParseReport(source_file=str(path), sha256=sha, n_markers=0, n_blocks=0,
                           skipped=[], warnings=[
                               f"{path.name}：{hint}，本软件暂不解析；请在原厂软件里导出 TXT/CSV 后再导入"])


def looks_binary(path: Path) -> bool:
    """扩展名不靠谱时再看内容：前 4KB 里有 NUL 就当二进制。"""
    try:
        head = path.open("rb").read(4096)
    except OSError:
        return False
    return b"\x00" in head
