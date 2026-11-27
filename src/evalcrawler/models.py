from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict


class DatasetSpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    dataset: str
    label: str
    key: tuple[str, ...]
    primary: bool = False
    dashboard: bool = True


class SourceSpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    label: str
    group: str
    homepage: str
    cadence: str
    datasets: tuple[DatasetSpec, ...]


class RawRef(BaseModel):
    model_config = ConfigDict(frozen=True)

    source: str
    dataset: str
    url: str
    sha256: str
    path: str
    size: int


class DatasetBatch(BaseModel):
    model_config = ConfigDict(frozen=True)

    dataset: str
    label: str
    group: str
    key: tuple[str, ...]
    records: list[dict[str, Any]]
    primary: bool = False
    dashboard: bool = True
    raw: tuple[RawRef, ...] = ()


class DatasetStats(BaseModel):
    dataset: str
    ok: bool = True
    records: int = 0
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0
    removed: int = 0
    duration_ms: int = 0
    error: str | None = None


class RunReport(BaseModel):
    run_id: int
    status: str
    started_at: str
    finished_at: str
    duration: float
    sources_total: int
    sources_ok: int
    datasets_total: int
    datasets_ok: int
    datasets_failed: int
    records: int
    inserted: int
    updated: int
    unchanged: int
    removed: int
    errors: dict[str, str]

    def summary_line(self, next_at: str | None = None) -> str:
        from datetime import datetime

        stamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")
        parts = [
            stamp,
            self.status,
            f"{self.sources_ok}/{self.sources_total} sources",
            f"{self.datasets_ok}/{self.datasets_total} datasets",
            f"{self.records:,} records",
            f"+{self.inserted:,} new",
            f"~{self.updated:,} changed",
            f"-{self.removed:,} removed",
            f"{self.duration:.1f}s",
        ]
        if next_at:
            parts.append(f"next {next_at}")
        return " | ".join(parts)

    def error_line(self) -> str:
        errors = [f"{name}: {message}" for name, message in self.errors.items()]
        return "  errors: " + "; ".join(errors)[:800]
