"""Read data embedded in a Next.js App Router flight payload.

Artificial Analysis server-renders leaderboard rows into inline
``self.__next_f.push([1, "..."])`` chunks.  Parsel selects the scripts and the
array property is decoded directly from the reassembled payload.
"""

from __future__ import annotations

import json
from typing import Any

from parsel import Selector

PUSH = "self.__next_f.push("


def _balanced(text: str, start: int, opener: str, closer: str) -> str | None:
    depth = 0
    escaped = False
    in_string = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == opener:
            depth += 1
        elif char == closer:
            depth -= 1
            if depth == 0:
                return text[start : index + 1]
    return None


def script_payloads(html: str) -> list[str]:
    chunks: list[str] = []
    for text in Selector(text=html).css("script::text").getall():
        start = text.find(PUSH)
        while start != -1:
            begin = start + len(PUSH) - 1
            raw = _balanced(text, begin, "(", ")")
            if raw:
                try:
                    chunk = json.loads(raw[1:-1])
                except json.JSONDecodeError:
                    chunk = None
                if isinstance(chunk, list) and len(chunk) > 1 and isinstance(chunk[1], str):
                    chunks.append(chunk[1])
            start = text.find(PUSH, start + 1)
    return chunks


def flight_payload(html: str) -> str:
    chunks = script_payloads(html)
    if not chunks:
        raise ValueError("no Next.js flight payload found (site layout changed?)")
    return "".join(chunks)


def json_props(payload: str, prop: str) -> list[Any]:
    values: list[Any] = []
    needle = f'"{prop}":'
    offset = 0
    while (found := payload.find(needle, offset)) != -1:
        offset = found + len(needle)
        cursor = offset
        while cursor < len(payload) and payload[cursor].isspace():
            cursor += 1
        opener = payload[cursor] if cursor < len(payload) else ""
        closer = {"[": "]", "{": "}"}.get(opener)
        if closer is None:
            continue
        raw = _balanced(payload, cursor, opener, closer)
        if raw is None:
            continue
        try:
            values.append(json.loads(raw))
        except json.JSONDecodeError:
            continue
    return values


def array_props(payload: str, prop: str) -> list[list[dict[str, Any]]]:
    arrays = []
    for value in json_props(payload, prop):
        if not isinstance(value, list):
            continue
        records = [item for item in value if isinstance(item, dict)]
        if records:
            arrays.append(records)
    return arrays
