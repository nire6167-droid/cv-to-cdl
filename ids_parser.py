"""Parser for Ivium .IDS files (v0.2).

Validated against the IviumSoft 4.1247 CV exports in ``sample_data/``.

Layout of one measurement block in an .IDS file (bytes):

    \x00Version=12  QR=QR,...                       (identity / label)
    \x00Version=12  starttime=... endtime=... software=...
    \x00Version=15  Method=... BCcontrol.Area=...   (method parameters)
    Mconfig=0  ...
        Data Objects    \r\0 0         \r\n
        primary_data    \r\0 <n_cols>  \r\n <n_points> \r\n
        <numeric rows, \r\n terminated>

v0.2 changes
------------
* single forward pass over the marker positions instead of re-scanning the
  whole prefix for every block (the old code was O(n^2) in file size);
* data rows are split on bytes ``\\r\\n`` only -- ``str.splitlines()`` also
  breaks on \\x0b \\x0c \\x1c \\x1d \\x85, which can silently cut a numeric
  row in half and invalidate an entire block;
* every block that is rejected is recorded with a reason instead of being
  dropped silently;
* electrode area / area unit code are extracted from the method block;
* ``cycle`` keeps the label-derived value but records where it came from and
  falls back to the block ordinal when the label is missing or duplicated.
"""
from __future__ import annotations

import bisect
import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

MCONFIG = b"Mconfig=0"
METHOD_MARK = b"\x00Version=15"
META_MARK = b"\x00Version=12"
QR_MARK = b"QR=QR,"

DATA_HEADER = re.compile(rb"primary_data[ \t]*\r\x00(\d+)[ \t]*\r\n(\d+)[ \t]*\r\n")

MAX_COLUMNS = 32
MAX_POINTS = 2_000_000
HEADER_SEARCH_WINDOW = 8192


@dataclass
class IDSBlock:
    source_file: str
    block_index: int
    method: Optional[str]
    technique: Optional[str]
    scan_rate_V_s: Optional[float]
    start_time: Optional[str]
    end_time: Optional[str]
    cycle: Optional[int]
    cycle_label: Optional[str]
    cycle_source: Optional[str]
    n_columns: int
    n_points: int
    e_start_V: Optional[float]
    vertex1_V: Optional[float]
    vertex2_V: Optional[float]
    e_step_V: Optional[float]
    n_scans_setting: Optional[int]
    current_range: Optional[str]
    area_value: Optional[float]
    area_unit_code: Optional[int]
    instrument_serial: Optional[str]
    software_version_raw: Optional[str]
    sha256: str
    data: list[list[float]] = field(repr=False)

    @property
    def area_unit(self) -> Optional[str]:
        """Human readable unit. Only code 1 is known to mean cm2; others stay raw."""
        if self.area_unit_code is None:
            return None
        return "cm2" if self.area_unit_code == 1 else f"unit_code_{self.area_unit_code}"


@dataclass
class SkippedBlock:
    offset: int
    reason: str
    n_columns: Optional[int] = None
    n_points: Optional[int] = None


@dataclass
class ParseReport:
    source_file: str
    sha256: str
    n_markers: int
    n_blocks: int
    skipped: list[SkippedBlock] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        if self.n_blocks and not self.skipped:
            return "ok"
        if self.n_blocks and self.skipped:
            return f"partial ({len(self.skipped)} block(s) skipped)"
        return "failed"


def _positions(raw: bytes, needle: bytes) -> list[int]:
    return [m.start() for m in re.finditer(re.escape(needle), raw)]


def _last_before(positions: list[int], point: int) -> Optional[int]:
    idx = bisect.bisect_left(positions, point) - 1
    return positions[idx] if idx >= 0 else None


def _field(text: str, name: str) -> Optional[str]:
    match = re.search(rf"^{re.escape(name)}=(.*)$", text, re.MULTILINE)
    return match.group(1).strip() if match else None


def _as_float(value: Optional[str]) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result == result and abs(result) != float("inf") else None


def _as_int(value: Optional[str]) -> Optional[int]:
    value_f = _as_float(value)
    return int(value_f) if value_f is not None else None


def _decode(chunk: bytes) -> str:
    return chunk.decode("latin-1", errors="replace")


def _split_rows(body: bytes) -> list[bytes]:
    rows = body.split(b"\r\n")
    if len(rows) < 2:  # tolerate LF-only exports
        rows = body.split(b"\n")
    return rows


def parse_ids(path: str | Path) -> list[IDSBlock]:
    """Parse all recognizable primary_data blocks of an .IDS file."""
    blocks, _report = parse_path(path)
    return blocks


def parse_path(path: str | Path) -> tuple[list[IDSBlock], ParseReport]:
    """Parse an .IDS file and return ``(blocks, report)`` with skip diagnostics."""
    path = Path(path)
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()

    mconfig_positions = _positions(raw, MCONFIG)
    method_positions = _positions(raw, METHOD_MARK)
    meta_positions = _positions(raw, META_MARK)
    qr_positions = _positions(raw, QR_MARK)

    blocks: list[IDSBlock] = []
    skipped: list[SkippedBlock] = []
    warnings: list[str] = []

    for block_index, pos in enumerate(mconfig_positions):
        header = DATA_HEADER.search(raw, pos, min(len(raw), pos + HEADER_SEARCH_WINDOW))
        if header is None:
            skipped.append(SkippedBlock(pos, "no primary_data header after Mconfig=0"))
            continue
        n_columns, n_points = (int(g) for g in header.groups())
        if not (1 <= n_columns <= MAX_COLUMNS):
            skipped.append(SkippedBlock(pos, f"implausible column count {n_columns}", n_columns, n_points))
            continue
        if not (1 <= n_points <= MAX_POINTS):
            skipped.append(SkippedBlock(pos, f"implausible point count {n_points}", n_columns, n_points))
            continue

        body = raw[header.end(): header.end() + n_points * 160 + 4096]
        lines = _split_rows(body)[:n_points]
        if len(lines) < n_points:
            skipped.append(SkippedBlock(pos, f"only {len(lines)} of {n_points} rows present", n_columns, n_points))
            continue

        rows: list[list[float]] = []
        bad_row: Optional[tuple[int, str]] = None
        for line_no, line in enumerate(lines, start=1):
            tokens = line.split()
            if len(tokens) != n_columns:
                bad_row = (line_no, f"expected {n_columns} columns, found {len(tokens)}")
                break
            try:
                values = [float(token) for token in tokens]
            except ValueError:
                bad_row = (line_no, "non-numeric token")
                break
            if any(v != v or abs(v) == float("inf") for v in values):
                bad_row = (line_no, "nan/inf token")
                break
            rows.append(values)
        if bad_row is not None:
            skipped.append(SkippedBlock(
                pos, f"row {bad_row[0]}: {bad_row[1]}", n_columns, n_points))
            continue

        method_at = _last_before(method_positions, pos)
        method_text = _decode(raw[method_at:pos]) if method_at is not None else ""

        meta_at = _last_before(meta_positions, pos)
        meta_text = _decode(raw[meta_at:pos]) if meta_at is not None else ""

        qr_at = _last_before(qr_positions, pos)
        cycle_label = None
        if qr_at is not None:
            end = raw.find(b"\r", qr_at)
            qr_line = _decode(raw[qr_at: end if end != -1 else qr_at + 512]).rstrip("\r")
            fields = qr_line.split(",")
            if len(fields) > 18:
                cycle_label = fields[18].strip() or None

        blocks.append(IDSBlock(
            source_file=path.name,
            block_index=block_index,
            method=_field(method_text, "Method"),
            technique=_field(method_text, "Technique"),
            scan_rate_V_s=_as_float(_field(method_text, "Scanrate")),
            start_time=_field(meta_text, "starttime"),
            end_time=_field(meta_text, "endtime"),
            cycle=None,
            cycle_label=cycle_label,
            cycle_source=None,
            n_columns=n_columns,
            n_points=n_points,
            e_start_V=_as_float(_field(method_text, "E start")),
            vertex1_V=_as_float(_field(method_text, "Vertex 1")),
            vertex2_V=_as_float(_field(method_text, "Vertex 2")),
            e_step_V=_as_float(_field(method_text, "E step")),
            n_scans_setting=_as_int(_field(method_text, "N scans")),
            current_range=_field(method_text, "Current Range"),
            area_value=_as_float(_field(method_text, "BCcontrol.Area")),
            area_unit_code=_as_int(_field(method_text, "BCcontrol.AreaUnit")),
            instrument_serial=_field(meta_text, "serialnumber"),
            software_version_raw=_field(meta_text, "software"),
            sha256=digest,
            data=rows,
        ))

    _resolve_cycles(blocks, warnings)
    _propagate_area(raw, blocks, method_positions, mconfig_positions)

    report = ParseReport(
        source_file=path.name,
        sha256=digest,
        n_markers=len(mconfig_positions),
        n_blocks=len(blocks),
        skipped=skipped,
        warnings=warnings,
    )
    return blocks, report


def _resolve_cycles(blocks: list[IDSBlock], warnings: list[str]) -> None:
    """Assign cycle numbers from the QR label, falling back to block ordinal."""
    by_method: dict[str, list[IDSBlock]] = {}
    for block in blocks:
        by_method.setdefault((block.method or "").strip().lower(), []).append(block)

    for method, group in by_method.items():
        labelled: list[int] = []
        for block in group:
            match = re.search(r"(?:cycle|scan)\s*(\d+)", block.cycle_label or "", re.IGNORECASE)
            if match:
                block.cycle = int(match.group(1))
                block.cycle_source = "qr_label"
                labelled.append(block.cycle)
        duplicated = len(labelled) != len(set(labelled))
        complete = len(labelled) == len(group)
        if duplicated or not complete:
            reason = "duplicated" if duplicated else "missing"
            if labelled:
                warnings.append(f"{method or 'unknown method'}: cycle label {reason}, using block order")
            for ordinal, block in enumerate(group, start=1):
                block.cycle = ordinal
                block.cycle_source = "block_order"

        setting = group[0].n_scans_setting
        has_signal = any(abs(value) > 0 for block in group for row in block.data for value in row)
        if setting is not None and len(group) != setting and has_signal:
            warnings.append(
                f"{method or 'unknown method'}: {len(group)} data blocks but method declares N scans={setting}"
            )


def _propagate_area(raw: bytes, blocks: list[IDSBlock],
                    method_positions: list[int], mconfig_positions: list[int]) -> None:
    """BCcontrol.Area is a device setting stored only in the leading method block.

    Every measurement block of the same file inherits it; blocks that carry
    their own value keep theirs.
    """
    area_value = next((b.area_value for b in blocks if b.area_value is not None), None)
    area_code = next((b.area_unit_code for b in blocks if b.area_unit_code is not None), None)

    if area_value is None and method_positions:
        end = mconfig_positions[0] if mconfig_positions else len(raw)
        fallback = _decode(raw[method_positions[0]:end])
        area_value = _as_float(_field(fallback, "BCcontrol.Area"))
        area_code = _as_int(_field(fallback, "BCcontrol.AreaUnit"))

    if area_value is None:
        return
    for block in blocks:
        if block.area_value is None:
            block.area_value = area_value
        if block.area_unit_code is None:
            block.area_unit_code = area_code


def cv_blocks(blocks: Iterable[IDSBlock]) -> list[IDSBlock]:
    """Keep only cyclic-voltammetry blocks.

    IDS files carry a leading LinearSweep placeholder block (three all-zero
    columns, rate 0.05 V/s). Left in, it steals cycle 1, adds a flat line to
    the overlay and pushes the Cdl mid-potential out of the CV window.
    """
    return [b for b in blocks if (b.method or "").strip().lower().startswith("cyclic")]


def blocks_by_method(blocks: Iterable[IDSBlock], method: str) -> list[IDSBlock]:
    target = method.strip().lower()
    return [b for b in blocks if (b.method or "").strip().lower() == target]
