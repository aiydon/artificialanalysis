from __future__ import annotations

import io
import re
from typing import Any

import pyarrow.parquet as pq

from ..fetch import Fetcher
from ..models import DatasetBatch, DatasetSpec, SourceSpec
from ..parsers import json_dict
from ..raw import RawArchive
from .base import Collector

API = "https://huggingface.co/api/datasets/lmarena-ai/leaderboard-dataset"
FILES = "https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset/resolve/main"
DATASET = "lmarena_leaderboards"
LATEST = re.compile(r"^([^/]+)/latest-\d+-of-\d+\.parquet$")


def latest_boards(meta: dict[str, Any]) -> list[str]:
    boards = []
    for item in meta.get("siblings", []):
        name = item.get("rfilename", "")
        match = LATEST.match(name)
        if match:
            boards.append(match.group(1))
    return sorted(set(boards))


class LMArenaCollector(Collector):
    spec = SourceSpec(
        id="lmarena",
        label="LMArena",
        group="人类偏好",
        homepage="https://lmarena.ai/leaderboard",
        cadence="daily",
        interval=12 * 60 * 60,
        datasets=(
            DatasetSpec(
                dataset=DATASET,
                label="LMArena text / vision / image / video / agent boards",
                key=("board", "category", "model_name"),
                primary=True,
            ),
        ),
    )

    def collect(self, fetcher: Fetcher, raw: RawArchive) -> list[DatasetBatch]:
        meta = json_dict(fetcher.get(API))
        boards = latest_boards(meta)
        if not boards:
            raise ValueError("LMArena manifest has no latest parquet files")
        records: list[dict[str, Any]] = []
        refs = []
        for board in boards:
            url = f"{FILES}/{board}/latest-00000-of-00001.parquet"
            content = fetcher.get(url)
            refs.append(raw.save("lmarena", DATASET, url, content, ".parquet"))
            table = pq.read_table(io.BytesIO(content))
            for row in table.to_pylist():
                record = {
                    "board": board,
                    "category": row.get("category"),
                    **{key: value for key, value in row.items() if key != "category"},
                }
                records.append(record)
        if not records:
            raise ValueError("LMArena parquet files are empty")
        records.sort(
            key=lambda row: (
                str(row.get("board")),
                str(row.get("category")),
                row.get("rank") if isinstance(row.get("rank"), (int, float)) else 10**9,
                str(row.get("model_name")),
            )
        )
        return [self.batch(DATASET, records, refs)]
