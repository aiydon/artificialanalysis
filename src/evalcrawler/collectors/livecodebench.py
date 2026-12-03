from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from statistics import mean
from typing import Any

from ..fetch import Fetcher
from ..models import DatasetBatch, DatasetSpec, SourceSpec
from ..raw import RawArchive
from .base import Collector

BASE = "https://livecodebench.github.io"
URL = f"{BASE}/performances_generation.json"


def iso_date(milliseconds: Any) -> str | None:
    if not isinstance(milliseconds, (int, float)):
        return None
    return datetime.fromtimestamp(milliseconds / 1000, timezone.utc).date().isoformat()


def aggregate(data: dict[str, Any]) -> list[dict[str, Any]]:
    performances = data.get("performances")
    models = data.get("models")
    if not isinstance(performances, list) or not isinstance(models, list):
        raise ValueError("LiveCodeBench JSON has no performances/models")
    meta = {
        item.get("model_repr"): item
        for item in models
        if isinstance(item, dict) and item.get("model_repr")
    }
    by_model: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for row in performances:
        if not isinstance(row, dict):
            continue
        model = row.get("model")
        score = row.get("pass@1")
        difficulty = row.get("difficulty")
        if not model or not isinstance(score, (int, float)):
            continue
        by_model[str(model)]["all"].append(float(score))
        if difficulty in {"easy", "medium", "hard"}:
            by_model[str(model)][str(difficulty)].append(float(score))

    records = []
    for model, scores in by_model.items():
        info = meta.get(model, {})
        record = {
            "model": model,
            "model_name": info.get("model_name"),
            "model_style": info.get("model_style"),
            "release_date": iso_date(info.get("release_date")),
            "link": info.get("link"),
            "pass@1": round(mean(scores["all"]), 4) if scores["all"] else None,
            "easy": round(mean(scores["easy"]), 4) if scores["easy"] else None,
            "medium": round(mean(scores["medium"]), 4) if scores["medium"] else None,
            "hard": round(mean(scores["hard"]), 4) if scores["hard"] else None,
            "questions": len(scores["all"]),
        }
        records.append(record)
    return records


class LiveCodeBenchCollector(Collector):
    spec = SourceSpec(
        id="livecodebench",
        label="LiveCodeBench",
        group="编程",
        homepage=f"{BASE}/leaderboard.html",
        cadence="periodic",
        interval=24 * 60 * 60,
        datasets=(
            DatasetSpec(
                dataset="livecodebench_models",
                label="LiveCodeBench generation scores",
                key=("model",),
                primary=True,
            ),
        ),
    )

    def collect(self, fetcher: Fetcher, raw: RawArchive) -> list[DatasetBatch]:
        content = fetcher.get(URL)
        data = json.loads(content.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("LiveCodeBench JSON is not an object")
        records = aggregate(data)
        if not records:
            raise ValueError("LiveCodeBench has no model scores")
        ref = raw.save("livecodebench", "livecodebench_models", URL, content, ".json")
        return [self.batch("livecodebench_models", records, [ref])]
