from __future__ import annotations

import re
from typing import Any

from parsel import Selector

from ..fetch import Fetcher
from ..models import DatasetBatch, DatasetSpec, SourceSpec
from ..raw import RawArchive
from .base import Collector

URL = "https://aider.chat/docs/leaderboards/"
PERCENT = re.compile(r"[-+]?\d+(?:\.\d+)?")
MONEY = re.compile(r"[-+]?\d+(?:\.\d+)?")


def _number(text: str) -> float | None:
    match = PERCENT.search(text.replace(",", ""))
    return float(match.group(0)) if match else None


def _money(text: str) -> float | None:
    match = MONEY.search(text.replace(",", "").replace("$", ""))
    return float(match.group(0)) if match else None


def parse(html: str) -> list[dict[str, Any]]:
    table = Selector(text=html).css("table")
    if not table:
        raise ValueError("Aider leaderboard table missing")
    records = []
    for row in table[0].css("tr"):
        cells = row.css("td")
        if len(cells) < 7:
            continue
        text = [" ".join(cell.css("::text").getall()).strip() for cell in cells]
        model = text[1]
        if not model or model.lower() == "model":
            continue
        records.append(
            {
                "model": model,
                "percent_correct": _number(text[2]),
                "cost_usd": _money(text[3]),
                "command": text[4],
                "correct_edit_format": _number(text[5]),
                "edit_format": text[6],
            }
        )
    return records


class AiderCollector(Collector):
    spec = SourceSpec(
        id="aider",
        label="Aider Polyglot",
        group="编程",
        homepage=URL,
        cadence="periodic",
        interval=24 * 60 * 60,
        datasets=(
            DatasetSpec(
                dataset="aider_polyglot",
                label="Aider Polyglot coding leaderboard",
                key=("model",),
                primary=True,
            ),
        ),
    )

    def collect(self, fetcher: Fetcher, raw: RawArchive) -> list[DatasetBatch]:
        content = fetcher.get(URL)
        records = parse(content.decode("utf-8", errors="replace"))
        if not records:
            raise ValueError("Aider leaderboard has no model rows")
        ref = raw.save("aider", "aider_polyglot", URL, content, ".html")
        return [self.batch("aider_polyglot", records, [ref])]
