from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from ..fetch import Fetcher
from ..models import DatasetBatch, DatasetSpec, SourceSpec
from ..raw import RawArchive
from ..rsc import array_props, flight_payload
from .base import Collector

BASE = "https://artificialanalysis.ai"


class AADataset(BaseModel):
    model_config = ConfigDict(frozen=True)

    dataset: str
    label: str
    props: tuple[str, ...]
    key: tuple[str, ...]
    choose: Literal["first", "largest"] = "first"
    task_field: bool = False
    primary: bool = False
    dashboard: bool = True


class AAPage(BaseModel):
    model_config = ConfigDict(frozen=True)

    path: str
    datasets: tuple[AADataset, ...]


PAGES: tuple[AAPage, ...] = (
    AAPage(
        path="/leaderboards/models",
        datasets=(
            AADataset(
                dataset="aa_llm_models",
                label="Artificial Analysis language models",
                props=("initialModels",),
                key=("release.slug", "suffix"),
                primary=True,
            ),
            AADataset(
                dataset="aa_llm_releases",
                label="Artificial Analysis model releases",
                props=("releases",),
                key=("slug",),
            ),
        ),
    ),
    AAPage(
        path="/leaderboards/providers",
        datasets=(
            AADataset(
                dataset="aa_llm_providers",
                label="Artificial Analysis API providers",
                props=("initialRows",),
                key=("host.slug", "hostApiId", "model.release.slug", "label"),
            ),
        ),
    ),
    AAPage(
        path="/image/models",
        datasets=(
            AADataset(
                dataset="aa_image_models",
                label="Artificial Analysis image models",
                props=("textToImage", "imageEditing"),
                key=("slug", "task"),
                task_field=True,
                primary=True,
            ),
        ),
    ),
    AAPage(
        path="/video/models",
        datasets=(
            AADataset(
                dataset="aa_video_models",
                label="Artificial Analysis video models",
                props=(
                    "textToVideo",
                    "imageToVideo",
                    "videoToVideo",
                    "textToVideoAudio",
                    "imageToVideoAudio",
                    "videoToVideoAudio",
                ),
                key=("slug", "task"),
                task_field=True,
                primary=True,
            ),
        ),
    ),
    AAPage(
        path="/speech-to-text/non-streaming",
        datasets=(
            AADataset(
                dataset="aa_speech_to_text",
                label="Artificial Analysis speech-to-text",
                props=("hostModels",),
                key=("id",),
                primary=True,
            ),
        ),
    ),
    AAPage(
        path="/text-to-speech/models",
        datasets=(
            AADataset(
                dataset="aa_text_to_speech",
                label="Artificial Analysis text-to-speech",
                props=("hostModels",),
                key=("slug",),
                primary=True,
            ),
        ),
    ),
    AAPage(
        path="/agents/chatbots",
        datasets=(
            AADataset(
                dataset="aa_chatbots",
                label="Artificial Analysis chatbots",
                props=("chatbots",),
                key=("id",),
                choose="largest",
                primary=True,
            ),
        ),
    ),
    AAPage(
        path="/agents/coding-agents",
        datasets=(
            AADataset(
                dataset="aa_coding_agents",
                label="Artificial Analysis coding agents",
                props=("benchmarkRows",),
                key=("id",),
                choose="largest",
                primary=True,
            ),
        ),
    ),
)

CAMEL = re.compile(r"(?<!^)(?=[A-Z])")


def task_name(prop: str) -> str:
    return CAMEL.sub("-", prop).lower().replace("_", "-")


class ArtificialAnalysisCollector(Collector):
    spec = SourceSpec(
        id="artificialanalysis",
        label="Artificial Analysis",
        group="综合",
        homepage=f"{BASE}/leaderboards/models",
        cadence="several times per day",
        interval=4 * 60 * 60,
        proxy=True,
        datasets=tuple(
            DatasetSpec(
                dataset=item.dataset,
                label=item.label,
                key=item.key,
                primary=item.primary,
                dashboard=item.dashboard,
            )
            for page in PAGES
            for item in page.datasets
        ),
    )

    def collect(self, fetcher: Fetcher, raw: RawArchive) -> list[DatasetBatch]:
        batches: list[DatasetBatch] = []
        for page in PAGES:
            url = BASE + page.path
            html = fetcher.get_text(url)
            payload = flight_payload(html)
            for spec in page.datasets:
                records: dict[str, dict[str, Any]] = {}
                for prop in spec.props:
                    arrays = array_props(payload, prop)
                    if not arrays:
                        raise ValueError(f"{spec.dataset}: property {prop!r} not found")
                    table = max(arrays, key=len) if spec.choose == "largest" else arrays[0]
                    task = task_name(prop) if spec.task_field else None
                    for row in table:
                        record = dict(row)
                        if task:
                            record["task"] = task
                        # store de-duplicates by DatasetSpec.key; keep the first
                        # occurrence for deterministic snapshots.
                        records.setdefault(self._key(record, spec), record)
                if not records:
                    raise ValueError(f"{spec.dataset}: no records extracted")
                ref = raw.save("artificialanalysis", spec.dataset, url, html.encode(), ".html")
                batches.append(
                    self.batch(
                        spec.dataset,
                        list(records.values()),
                        [ref],
                    )
                )
        return batches

    @staticmethod
    def _key(record: dict[str, Any], spec: AADataset) -> str:
        from ..parsers import record_key

        return record_key(record, spec.key)
