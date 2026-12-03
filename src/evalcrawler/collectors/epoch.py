from __future__ import annotations

from ..fetch import Fetcher
from ..models import DatasetBatch, DatasetSpec, SourceSpec
from ..parsers import csv_rows
from ..raw import RawArchive
from .base import Collector

BASE = "https://epoch.ai"


class EpochCollector(Collector):
    spec = SourceSpec(
        id="epoch",
        label="Epoch AI",
        group="综合",
        homepage="https://epoch.ai/benchmarks",
        cadence="daily",
        interval=24 * 60 * 60,
        datasets=(
            DatasetSpec(
                dataset="epoch_models",
                label="Epoch model scores (ECI)",
                key=("Model",),
                primary=True,
            ),
            DatasetSpec(
                dataset="epoch_benchmark_results",
                label="Epoch benchmark results",
                key=("model", "model_version", "benchmark"),
            ),
            DatasetSpec(
                dataset="epoch_benchmarks",
                label="Epoch benchmark difficulty",
                key=("benchmark_name",),
            ),
        ),
    )

    def collect(self, fetcher: Fetcher, raw: RawArchive) -> list[DatasetBatch]:
        jobs = (
            (
                "epoch_models",
                "/data/eci_scores.csv",
            ),
            (
                "epoch_benchmark_results",
                "/data/processed_data_for_eci.csv",
            ),
            (
                "epoch_benchmarks",
                "/data/edi_scores.csv",
            ),
        )
        batches: list[DatasetBatch] = []
        for dataset, path in jobs:
            url = BASE + path
            content = fetcher.get(url)
            ref = raw.save("epoch", dataset, url, content, ".csv")
            records = csv_rows(content)
            if not records:
                raise ValueError(f"{dataset}: empty CSV")
            batches.append(self.batch(dataset, records, [ref]))
        return batches
