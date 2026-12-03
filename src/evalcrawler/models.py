from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class DatasetSpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    dataset: str
    label: str
    key: tuple[str, ...]
    primary: bool = False
    dashboard: bool = True


class SourceSpec(BaseModel):
    """A leaderboard and its independent refresh policy.

    ``interval`` is seconds between successful crawls.  ``proxy`` marks sources
    that cannot be reached directly; their fetcher receives Settings.proxy.
    """

    model_config = ConfigDict(frozen=True)

    id: str
    label: str
    group: str
    homepage: str
    cadence: str
    datasets: tuple[DatasetSpec, ...]
    interval: int = 24 * 60 * 60
    proxy: bool = False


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


class ChangeEvent(BaseModel):
    """One inserted, updated or removed record, suitable for terminal output."""

    model_config = ConfigDict(frozen=True)

    dataset: str
    key: str
    change: Literal["insert", "update", "remove"]
    observed_at: str
    summary: str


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
    events: list[ChangeEvent] = Field(default_factory=list)


class SourceState(BaseModel):
    source: str
    interval: int
    last_attempt_at: str | None = None
    last_success_at: str | None = None
    next_due_at: str | None = None
    last_error: str | None = None
    records: int = 0


class SourceReport(BaseModel):
    source: str
    label: str
    status: str
    datasets_total: int
    datasets_ok: int
    records: int
    inserted: int
    updated: int
    unchanged: int
    removed: int
    duration: float
    errors: tuple[str, ...] = ()

    def summary_line(self) -> str:
        parts = [
            f"source {self.label}",
            self.status,
            f"{self.datasets_ok}/{self.datasets_total} datasets",
            f"{self.records:,} records",
            f"+{self.inserted:,} new",
            f"~{self.updated:,} changed",
            f"-{self.removed:,} removed",
            f"{self.duration:.1f}s",
        ]
        if self.errors:
            parts.append(f"error: {self.errors[0][:160]}")
        return " | ".join(parts)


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
    sources: tuple[str, ...] = ()
    source_reports: tuple[SourceReport, ...] = ()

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
        return "  errors: " + "; ".join(errors)[:1200]
