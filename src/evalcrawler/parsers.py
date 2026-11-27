from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from typing import Any, Iterable

from openpyxl import load_workbook
from parsel import Selector

_MISSING = object()
_DATE_LIKE = re.compile(r"^\d{4}[-/.]\d{1,2}[-/.]\d{1,2}")


def selector(html: str) -> Selector:
    return Selector(text=html)


def script_sources(html: str) -> list[str]:
    return [src for src in selector(html).css("script::attr(src)").getall() if src]


def link_urls(html: str) -> list[str]:
    return [href for href in selector(html).css("a::attr(href)").getall() if href]


def coerce(value: Any) -> Any:
    """Turn CSV/XLSX scalar strings into JSON-friendly numbers/booleans."""
    if not isinstance(value, str):
        return value
    text = value.strip()
    if text == "" or text.lower() in {"none", "null", "n/a", "na"}:
        return None
    if _DATE_LIKE.match(text):
        return text
    if text.lower() == "true":
        return True
    if text.lower() == "false":
        return False
    try:
        if re.fullmatch(r"[-+]?\d+", text):
            return int(text)
        if re.fullmatch(r"[-+]?\d*\.\d+(?:[eE][-+]?\d+)?", text):
            return float(text)
    except ValueError:
        pass
    return text


def csv_rows(content: bytes) -> list[dict[str, Any]]:
    text = content.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    return [{key: coerce(value) for key, value in row.items()} for row in reader]


def json_dict(content: bytes) -> dict[str, Any]:
    value = json.loads(content.decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("expected a JSON object")
    return value


def json_list(content: bytes) -> list[Any]:
    value = json.loads(content.decode("utf-8"))
    if not isinstance(value, list):
        raise ValueError("expected a JSON array")
    return value


def _header_key(value: Any, index: int, used: set[str]) -> str:
    name = str(value).strip() if value is not None else ""
    if not name:
        name = f"column_{index + 1}"
    if name in used:
        suffix = 2
        while f"{name}_{suffix}" in used:
            suffix += 1
        name = f"{name}_{suffix}"
    used.add(name)
    return name


def xlsx_rows(content: bytes, sheet: str | None = None) -> list[dict[str, Any]]:
    workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    try:
        worksheet = workbook[sheet] if sheet else workbook.worksheets[0]
        rows = worksheet.iter_rows(values_only=True)
        try:
            header_row = next(rows)
        except StopIteration:
            return []
        used: set[str] = set()
        headers = [_header_key(value, index, used) for index, value in enumerate(header_row)]
        records: list[dict[str, Any]] = []
        for row in rows:
            record = {
                header: coerce(value)
                for header, value in zip(headers, row, strict=False)
                if value is not None
            }
            if any(value not in (None, "") for value in record.values()):
                records.append(record)
        return records
    finally:
        workbook.close()


def dig(value: Any, path: str) -> Any:
    current = value
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            return _MISSING
        current = current[part]
    return current


def record_key(record: dict[str, Any], fields: Iterable[str]) -> str:
    parts = []
    for path in fields:
        value = dig(record, path)
        if value is not _MISSING and value not in (None, ""):
            parts.append(str(value))
    if not parts:
        for fallback in ("key", "slug", "id", "model", "name", "Model"):
            value = record.get(fallback)
            if value not in (None, ""):
                parts.append(str(value))
                break
    return (
        "/".join(parts)
        or hashlib.sha1(
            json.dumps(record, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest()[:16]
    )
