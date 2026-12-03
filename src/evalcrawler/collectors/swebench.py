from __future__ import annotations

import json
from typing import Any

from parsel import Selector

from ..fetch import Fetcher
from ..models import DatasetBatch, DatasetSpec, SourceSpec
from ..raw import RawArchive
from .base import Collector

URL = "https://www.swebench.com/"
DROP = {
    "per_instance_details",
    "logo",
    "logs",
    "trajs",
    "trajs_docent",
    "warning",
}


def parse(html: str) -> list[dict[str, Any]]:
    selector = Selector(text=html)
    node = selector.css("script#leaderboard-data::text").get()
    if not node:
        raise ValueError("SWE-bench leaderboard-data script missing")
    boards = json.loads(node)
    if not isinstance(boards, list):
        raise ValueError("SWE-bench leaderboard-data is not a list")
    records = []
    for board in boards:
        if not isinstance(board, dict):
            continue
        name = board.get("name")
        for row in board.get("results", []):
            if not isinstance(row, dict):
                continue
            record = {
                "board": name,
                **{key: value for key, value in row.items() if key not in DROP},
            }
            records.append(record)
    return records


class SWEBenchCollector(Collector):
    spec = SourceSpec(
        id="swebench",
        label="SWE-bench",
        group="编程",
        homepage=URL,
        cadence="periodic",
        interval=24 * 60 * 60,
        datasets=(
            DatasetSpec(
                dataset="swebench_leaderboard",
                label="SWE-bench agent leaderboards",
                key=("board", "folder"),
                primary=True,
            ),
        ),
    )

    def collect(self, fetcher: Fetcher, raw: RawArchive) -> list[DatasetBatch]:
        content = fetcher.get(URL)
        records = parse(content.decode("utf-8", errors="replace"))
        if not records:
            raise ValueError("SWE-bench has no leaderboard rows")
        ref = raw.save("swebench", "swebench_leaderboard", URL, content, ".html")
        return [self.batch("swebench_leaderboard", records, [ref])]
