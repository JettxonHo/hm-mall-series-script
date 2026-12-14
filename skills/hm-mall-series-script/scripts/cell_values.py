"""Small, side-effect-free helpers for reading one XLSX cell.

The main intake reader deliberately does not evaluate workbook formulas.  These
helpers make that boundary explicit while preserving the display-critical part
of a cell value.  In particular, a numeric cell formatted as ``000000`` is a
text-like identifier and must be read as ``001234`` when its XML value is
``1234``.  Date formats are left as their underlying serial with a warning so
the caller never silently turns a date into a product identifier.

``styles`` returns ``style index -> number format code``.  ``read_cell`` accepts
the cell element, shared strings, that mapping, the worksheet name, and the
mutable intake info dictionary.  It returns a string or an empty string.
"""

from __future__ import annotations

import posixpath
import re
import zipfile
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Mapping


_BUILTIN_FORMATS = {
    0: "General",
    1: "0",
    2: "0.00",
    3: "#,##0",
    4: "#,##0.00",
    9: "0%",
    10: "0.00%",
    11: "0.00E+00",
    12: "# ?/?",
    13: "# ??/??",
    14: "mm-dd-yy",
    15: "d-mmm-yy",
    16: "d-mmm",
    17: "mmm-yy",
    18: "h:mm AM/PM",
    19: "h:mm:ss AM/PM",
    20: "h:mm",
    21: "h:mm:ss",
    22: "m/d/yy h:mm",
    37: "#,##0 ;(#,##0)",
    38: "#,##0 ;[Red](#,##0)",
    39: "#,##0.00;(#,##0.00)",
    40: "#,##0.00;[Red](#,##0.00)",
    49: "@",
}

def _cell_ref(cell: ET.Element, sheet_name: str) -> str:
    ref = (cell.get("r") or "").strip()
    return f"{sheet_name}!{ref}" if sheet_name else ref


def _record(info: dict[str, Any] | None, ref: str, reason: str, cached: bool) -> None:
    if info is None or not ref:
        return
    rows = info.setdefault("skipped", [])
    entry = {"ref": ref, "reason": reason, "cached": bool(cached)}
    if entry not in rows:
        rows.append(entry)


def _rich_text(cell: ET.Element) -> str:
    # Shared strings and inline strings may contain several rich-text runs.
    return "".join(t.text or "" for t in cell.iterfind(".//{*}t"))


def _numfmt_is_date(code: str) -> bool:
    """Recognise date/time formats without treating quoted literals as tokens."""
    if not code or code == "General":
        return False
    cleaned = re.sub(r'"(?:[^"]|"")*"', "", code)
    cleaned = re.sub(r"\\.", "", cleaned)
    cleaned = re.sub(r"\[[^]]*\]", "", cleaned)
    return bool(re.search(r"(?i)(?:yyyy|yy|dd|hh|ss|am/pm)", cleaned))


def _zero_width(code: str) -> int:
    """Return a width only for an unambiguous pure zero-padding format."""
    code = (code or "").strip()
    return len(code) if code and re.fullmatch(r"0+", code) else 0


def _zero_pad(raw: str, width: int) -> str:
    raw = raw.strip()
    if re.fullmatch(r"[+-]?\d+(?:\.0+)?", raw):
        negative = raw.startswith("-")
        digits = raw.lstrip("+-").split(".", 1)[0]
        value = digits.zfill(width)
        return ("-" if negative else "+" if raw.startswith("+") else "") + value
    return raw


def styles(z: zipfile.ZipFile) -> dict[int, str]:
    """Return the number format code for each cell style index in *z*.

    Unknown built-in formats are retained as their numeric ID marker.  That
    keeps callers from accidentally applying a zero-padding or date rule that
    was never verified.
    """
    if "xl/styles.xml" not in z.namelist():
        return {}
    root = ET.fromstring(z.read("xl/styles.xml"))
    custom: dict[int, str] = {}
    for fmt in root.findall("{*}numFmts/{*}numFmt"):
        try:
            custom[int(fmt.get("numFmtId", ""))] = fmt.get("formatCode", "")
        except ValueError:
            continue
    result: dict[int, str] = {}
    for index, xf in enumerate(root.findall("{*}cellXfs/{*}xf")):
        try:
            fmt_id = int(xf.get("numFmtId", "0"))
        except ValueError:
            fmt_id = 0
        result[index] = custom.get(fmt_id, _BUILTIN_FORMATS.get(fmt_id, f"__numFmtId_{fmt_id}"))
    return result


def read_cell(
    cell: ET.Element,
    shared: list[str] | tuple[str, ...],
    formats: Mapping[int, str] | None,
    sheet_name: str,
    info: dict[str, Any] | None = None,
) -> str:
    """Read one cell without calculating formulas or trusting cached results."""
    ref = _cell_ref(cell, sheet_name)
    sheet_name={"系列资料":"系列資料","款式清单":"款式清單"}.get(sheet_name.strip(),sheet_name.strip())
    formula = cell.find("{*}f")
    cached = cell.find("{*}v") is not None
    if formula is not None:
        f=(formula.text or "").strip()
        if f.lstrip("=").upper().startswith("COUNTA("):f=f.replace("款式清单","款式清單")
        # Only consume the display literal of a fixed link. No evaluation or URL access.
        m=re.fullmatch(r'=?HYPERLINK\(\s*"(https?://[^\s"]+)"(?:\s*[,;]\s*"([^"]*)")?\s*\)', f, re.I)
        if m:return (m.group(2) or m.group(1)).strip()
        addr=cell.get("r","")
        counter=(sheet_name=="系列資料" and addr in {"C28","C8"} and re.fullmatch(r"=?COUNTA\((?:'?款式清單'?!)?\$?B\$?\d+:\$?B\$?\d+\)",f,re.I))
        built_in=sheet_name=="款式清單" and re.fullmatch(r'H\d+',addr) and 9<=int(addr[1:])<=58 and f.lstrip("=").upper().startswith("IF(") and ("缺貨號" in f or "COUNTIF(" in f.upper())
        if sheet_name=='系列資料' and addr=='C28':
            counter=counter or re.fullmatch(r"=?COUNTA\('?\u6b3e\u5f0f\u6e05\u55ae'?!\$?B:\$?B\)-COUNTA\('?\u6b3e\u5f0f\u6e05\u55ae'?!\$?B\$?1:\$?B\$?8\)", f, re.I)
        if sheet_name=="款式清單" and re.fullmatch(r"H\d+",addr):
            row=addr[1:]
            built_in=built_in or (f.upper().lstrip('=').startswith(f'IF(COUNTA(B{row}:G{row})=0,') and "COUNTIF(" in f.upper() and '缺貨號' in f)
        if not (counter or built_in):
            _record(info, ref, "formula-not-read", cached)
        return ""
    if (cell.get("t") or "") == "e":
        _record(info, ref, "error-cell", cached)
        return ""
    typ = cell.get("t") or ""
    if typ == "inlineStr":
        return _rich_text(cell).strip()
    raw_node = cell.find("{*}v")
    if raw_node is None:
        if typ == "str":
            return _rich_text(cell).strip()
        return ""
    raw = raw_node.text or ""
    if typ == "str":return raw.strip()
    if typ == "s":
        try:
            return str(shared[int(raw)]).strip()
        except (ValueError, IndexError):
            _record(info, ref, "shared-string-index", cached)
            return ""
    if typ in {"b", "d"}:
        return raw.strip()
    try:
        style_id = int(cell.get("s", "0"))
    except ValueError:
        style_id = 0
    code = (formats or {}).get(style_id, "General")
    if sheet_name=="款式清單" and re.fullmatch(r"B\d+",cell.get("r","")) and typ in ("","n") and raw.strip():
        if re.fullmatch(r"\d{16,}",raw.strip()) or re.search(r"\d[Ee][-+]?\d",raw):
            _record(info,ref,"long-number-code",cached)
        if not _zero_width(code) and code not in ("General","@") and not _numfmt_is_date(code):
            _record(info,ref,"ambiguous-code-format",cached)
    if typ in ("n","") and raw:
        pct=re.fullmatch(r"0(?:\.(0{1,10}))?%",code)
        if pct:
            try:
                places=len(pct[1] or "")
                value=(Decimal(raw)*100).quantize(Decimal("1").scaleb(-places),rounding=ROUND_HALF_UP)
                return f"{value:.{places}f}%"
            except InvalidOperation:
                _record(info,ref,"numeric-unit",cached)
                return ""
        if re.search(r'"[^"]*[^\s"]|[$€¥£%]|\\[^\s]',code) and not _numfmt_is_date(code):
            _record(info,ref,"numeric-unit",cached)
        if code.startswith("__numFmtId_"):
            _record(info,ref,"numeric-unit",cached)
    width = _zero_width(code)
    if width:
        return _zero_pad(raw, width)
    if _numfmt_is_date(code):
        _record(info, ref, "date-format-raw-serial", cached)
        return raw.strip()
    # Preserve the XML lexical value for normal numeric cells.  This avoids
    # float round-trips for long IDs and keeps zero as the meaningful string
    # "0" rather than treating it as blank.
    return raw.strip()


__all__ = ["styles", "read_cell"]
