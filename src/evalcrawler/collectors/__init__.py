from __future__ import annotations

from ..models import SourceSpec
from .base import Collector
from .epoch import EpochCollector
from .livebench import LiveBenchCollector
from .opencompass import OpenCompassCollector
from .superclue import SuperCLUECollector

COLLECTORS: tuple[Collector, ...] = (
    EpochCollector(),
    OpenCompassCollector(),
    SuperCLUECollector(),
    LiveBenchCollector(),
)

SOURCES: tuple[SourceSpec, ...] = tuple(collector.spec for collector in COLLECTORS)


def dataset_names() -> list[str]:
    return [spec.dataset for source in SOURCES for spec in source.datasets]
