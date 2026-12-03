from __future__ import annotations

from ..models import SourceSpec
from .aider import AiderCollector
from .arcprize import ARCPrizeCollector
from .artificialanalysis import ArtificialAnalysisCollector
from .base import Collector
from .epoch import EpochCollector
from .livebench import LiveBenchCollector
from .livecodebench import LiveCodeBenchCollector
from .lmarena import LMArenaCollector
from .opencompass import OpenCompassCollector
from .superclue import SuperCLUECollector
from .swebench import SWEBenchCollector

COLLECTORS: tuple[Collector, ...] = (
    EpochCollector(),
    OpenCompassCollector(),
    SuperCLUECollector(),
    LiveBenchCollector(),
    ArtificialAnalysisCollector(),
    LMArenaCollector(),
    SWEBenchCollector(),
    AiderCollector(),
    LiveCodeBenchCollector(),
    ARCPrizeCollector(),
)

SOURCES: tuple[SourceSpec, ...] = tuple(collector.spec for collector in COLLECTORS)
COLLECTOR_BY_ID = {collector.spec.id: collector for collector in COLLECTORS}


def dataset_names() -> list[str]:
    return [spec.dataset for source in SOURCES for spec in source.datasets]
