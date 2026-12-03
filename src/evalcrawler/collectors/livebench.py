from __future__ import annotations

import re
from urllib.parse import urljoin

from ..fetch import Fetcher
from ..models import DatasetBatch, DatasetSpec, SourceSpec
from ..parsers import csv_rows, json_dict, script_sources
from ..raw import RawArchive
from .base import Collector

BASE = "https://livebench.ai"
FALLBACK_RELEASE = "20261106"


def release_candidates(javascript: str) -> list[str]:
    match = re.search(r"Yt=\[([^\]]+)\]", javascript)
    source = match.group(1) if match else javascript
    found = re.findall(r"20\d{6}", source)
    return sorted(set(found), reverse=True)


class LiveBenchCollector(Collector):
    spec = SourceSpec(
        id="livebench",
        label="LiveBench 2.0",
        group="综合",
        homepage="https://livebench.ai/",
        cadence="one release every 2-3 weeks",
        interval=24 * 60 * 60,
        datasets=(
            DatasetSpec(
                dataset="livebench_scores",
                label="LiveBench category scores",
                key=("model",),
                primary=True,
            ),
            DatasetSpec(
                dataset="livebench_costs",
                label="LiveBench run costs",
                key=("model",),
            ),
            DatasetSpec(
                dataset="livebench_times",
                label="LiveBench run times",
                key=("model",),
            ),
            DatasetSpec(
                dataset="livebench_release",
                label="LiveBench release metadata",
                key=("release",),
                dashboard=False,
            ),
        ),
    )

    def collect(self, fetcher: Fetcher, raw: RawArchive) -> list[DatasetBatch]:
        homepage = fetcher.get_text(BASE + "/")
        scripts = [urljoin(BASE + "/", src) for src in script_sources(homepage)]
        javascript = ""
        for script in scripts:
            if "main" in script and script.endswith(".js"):
                javascript = fetcher.get_text(script)
                break
        candidates = release_candidates(javascript)
        if FALLBACK_RELEASE not in candidates:
            candidates.append(FALLBACK_RELEASE)

        table_content = None
        release = None
        for candidate in candidates[:10]:
            content = fetcher.get_optional(f"{BASE}/data/{candidate}/table.csv")
            if content is not None:
                table_content = content
                release = candidate
                break
        if table_content is None or release is None:
            raise ValueError("could not discover a LiveBench release")

        def data_url(name: str) -> str:
            return f"{BASE}/data/{release}/{name}"

        table_url = data_url("table.csv")
        table_ref = raw.save("livebench", "livebench_scores", table_url, table_content, ".csv")
        scores = csv_rows(table_content)
        if not scores:
            raise ValueError("LiveBench scores are empty")
        batches = [self.batch("livebench_scores", scores, [table_ref])]

        optional = (
            ("livebench_costs", "cost.csv"),
            ("livebench_times", "llm_time.csv"),
        )
        for dataset, name in optional:
            content = fetcher.get_optional(data_url(name))
            if content is None:
                continue
            ref = raw.save("livebench", dataset, data_url(name), content, ".csv")
            records = csv_rows(content)
            if records:
                batches.append(self.batch(dataset, records, [ref]))

        categories_content = fetcher.get_optional(data_url("categories.json"))
        breakdown_content = fetcher.get_optional(data_url("breakdown.json"))
        raw_refs = []
        categories = {}
        if categories_content is not None:
            raw_refs.append(
                raw.save(
                    "livebench",
                    "livebench_release",
                    data_url("categories.json"),
                    categories_content,
                    ".json",
                )
            )
            categories = json_dict(categories_content)
        if breakdown_content is not None:
            raw_refs.append(
                raw.save(
                    "livebench",
                    "livebench_release",
                    data_url("breakdown.json"),
                    breakdown_content,
                    ".json",
                )
            )
        release_record = {
            "release": release,
            "categories": categories,
            "weights": categories.get("_overall_weights", {}),
        }
        batches.append(self.batch("livebench_release", [release_record], raw_refs))
        return batches
