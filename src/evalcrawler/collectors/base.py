from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from ..fetch import Fetcher
from ..models import DatasetBatch, DatasetSpec, RawRef, SourceSpec
from ..raw import RawArchive


class Collector(ABC):
    spec: SourceSpec

    @abstractmethod
    def collect(self, fetcher: Fetcher, raw: RawArchive) -> list[DatasetBatch]:
        """Download and normalize all datasets for this source."""

    def dataset_spec(self, name: str) -> DatasetSpec:
        for spec in self.spec.datasets:
            if spec.dataset == name:
                return spec
        raise KeyError(f"{self.spec.id}: unknown dataset {name!r}")

    def batch(
        self,
        name: str,
        records: list[dict[str, Any]],
        raw_refs: list[RawRef] | tuple[RawRef, ...] = (),
    ) -> DatasetBatch:
        spec = self.dataset_spec(name)
        return DatasetBatch(
            dataset=spec.dataset,
            label=spec.label,
            group=self.spec.group,
            key=spec.key,
            records=records,
            primary=spec.primary,
            dashboard=spec.dashboard,
            raw=tuple(raw_refs),
        )
