from __future__ import annotations

import json
import re
from typing import Any

from parsel import Selector

from ..fetch import Fetcher
from ..models import DatasetBatch, DatasetSpec, SourceSpec
from ..raw import RawArchive
from .base import Collector

URL = "https://arcprize.org/leaderboard"
PERCENT = re.compile(r"[-+]?\d+(?:\.\d+)?")


def pct(text: str) -> float | None:
    if "—" in text or not text.strip():
        return None
    match = PERCENT.search(text.replace("%", ""))
    return float(match.group(0)) if match else None


def parse(html: str) -> list[dict[str, Any]]:
    selector = Selector(text=html)
    records = []
    for card in selector.css("div.leaderboard-model-card"):
        raw_key = card.attrib.get("data-model-key")
        if not raw_key:
            continue
        try:
            key = json.loads(raw_key)
        except json.JSONDecodeError:
            continue
        if not isinstance(key, list) or len(key) < 2:
            continue
        data_row = None
        for row in card.css("tr"):
            cells = row.css("td")
            if len(cells) >= 8:
                data_row = [" ".join(cell.css("::text").getall()).strip() for cell in cells]
                break
        if data_row is None:
            continue
        records.append(
            {
                "model": key[1],
                "creator": key[0],
                "release_date": key[2][:10] if len(key) > 2 and isinstance(key[2], str) else None,
                "effort": data_row[0],
                "date": data_row[1],
                "arc_agi_1": pct(data_row[2]),
                "arc_agi_2": pct(data_row[3]),
                "arc_agi_3_standard": pct(data_row[4]),
                "arc_agi_3_adapter": pct(data_row[5]),
                "score": pct(data_row[6]),
                "cost": data_row[7],
            }
        )
    return records


class ARCPrizeCollector(Collector):
    spec = SourceSpec(
        id="arcprize",
        label="ARC Prize",
        group="推理",
        homepage=URL,
        cadence="periodic",
        interval=24 * 60 * 60,
        datasets=(
            DatasetSpec(
                dataset="arcprize_leaderboard",
                label="ARC Prize leaderboard",
                key=("model", "date"),
                primary=True,
            ),
        ),
    )

    def collect(self, fetcher: Fetcher, raw: RawArchive) -> list[DatasetBatch]:
        content = fetcher.get(URL)
        records = parse(content.decode("utf-8", errors="replace"))
        if not records:
            raise ValueError("ARC Prize leaderboard has no model cards")
        ref = raw.save("arcprize", "arcprize_leaderboard", URL, content, ".html")
        return [self.batch("arcprize_leaderboard", records, [ref])]
