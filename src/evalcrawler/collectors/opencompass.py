from __future__ import annotations

from typing import Any

from ..fetch import Fetcher
from ..models import DatasetBatch, DatasetSpec, SourceSpec
from ..parsers import json_dict
from ..raw import RawArchive
from .base import Collector

CDN = "https://cdn.opencompass.org.cn/assets/lm"
OFFICIAL = f"{CDN}/data-lm-ability_official.json?benchmark=text"
HISTORY = f"{CDN}/history-lm-ability-official.json"

TABLE_NAMES = (
    "OverallTable",
    "KnowledgeTable",
    "AbstractionTable",
    "ReasoningTable",
    "InteractionTable",
    "SafetyTable",
    "AgentTable",
)


class OpenCompassCollector(Collector):
    spec = SourceSpec(
        id="opencompass",
        label="OpenCompass 司南",
        group="综合",
        homepage="https://rank.opencompass.org.cn/leaderboard/llm",
        cadence="several times per week",
        interval=12 * 60 * 60,
        datasets=(
            DatasetSpec(
                dataset="opencompass_models",
                label="OpenCompass LLM leaderboard",
                key=("slug",),
                primary=True,
            ),
            DatasetSpec(
                dataset="opencompass_agents",
                label="OpenCompass agent scores",
                key=("slug",),
            ),
            DatasetSpec(
                dataset="opencompass_categories",
                label="OpenCompass category scores",
                key=("key",),
                dashboard=False,
            ),
            DatasetSpec(
                dataset="opencompass_history",
                label="OpenCompass update history",
                key=("id",),
                dashboard=False,
            ),
        ),
    )

    def collect(self, fetcher: Fetcher, raw: RawArchive) -> list[DatasetBatch]:
        official_content = fetcher.get(OFFICIAL)
        history_content = fetcher.get(HISTORY)
        official_ref = raw.save(
            "opencompass", "opencompass_models", OFFICIAL, official_content, ".json"
        )
        history_ref = raw.save(
            "opencompass", "opencompass_history", HISTORY, history_content, ".json"
        )
        data = json_dict(official_content)
        history = json_dict(history_content)

        base: dict[str, dict[str, Any]] = data.get("modelBase", {})
        overall = {
            row.get("key"): row
            for row in data.get("OverallTable", [])
            if isinstance(row, dict) and row.get("key")
        }
        models = []
        for rank, (slug, model) in enumerate(base.items(), start=1):
            record = {"slug": slug, "rank": rank, **model}
            record.update(
                {key: value for key, value in overall.get(slug, {}).items() if key != "key"}
            )
            models.append(record)

        agents = []
        for row in data.get("AgentTable", []):
            slug = row.get("key")
            model = base.get(slug, {}) if slug else {}
            record = {
                "slug": slug,
                "model": model.get("model"),
                "org": model.get("org"),
                "country": model.get("country"),
                "is_cn": model.get("is_cn"),
                **{key: value for key, value in row.items() if key != "key"},
            }
            agents.append(record)

        categories = []
        for table in TABLE_NAMES[1:]:
            for row in data.get(table, []):
                if not isinstance(row, dict):
                    continue
                slug = row.get("key")
                model = base.get(slug, {}) if slug else {}
                record = {
                    "key": f"{table.removesuffix('Table')}:{slug}",
                    "table": table.removesuffix("Table"),
                    "model": model.get("model"),
                    "org": model.get("org"),
                    **{key: value for key, value in row.items() if key != "key"},
                }
                categories.append(record)

        history_records = [
            record
            for record in history.get("records", [])
            if isinstance(record, dict) and record.get("id")
        ]

        batches = [
            self.batch("opencompass_models", models, [official_ref]),
            self.batch("opencompass_agents", agents, [official_ref]),
            self.batch("opencompass_categories", categories),
            self.batch("opencompass_history", history_records, [history_ref]),
        ]
        for batch in batches:
            if not batch.records:
                raise ValueError(f"{batch.dataset}: no records")
        return batches
