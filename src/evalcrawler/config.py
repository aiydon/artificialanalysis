from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, ConfigDict

# Artificial Analysis is normally only reachable through a local HTTP proxy.
DEFAULT_PROXY = "http://127.0.0.1:7890"
DEFAULT_TIMEOUT = 240.0
DEFAULT_RETRIES = 4
DEFAULT_WORKERS = 4
DEFAULT_RECORD_LOG_LIMIT = 80


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True)

    data_dir: Path = Path("data")
    proxy: str | None = DEFAULT_PROXY
    timeout: float = DEFAULT_TIMEOUT
    retries: int = DEFAULT_RETRIES
    workers: int = DEFAULT_WORKERS
    jitter: float = 0.1
    record_log_limit: int = DEFAULT_RECORD_LOG_LIMIT
    record_events: bool = True
    sources: tuple[str, ...] = ()

    @property
    def db_path(self) -> Path:
        return self.data_dir / "evals.db"

    @property
    def manifest_path(self) -> Path:
        return self.data_dir / "datasets.json"

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def export_dir(self) -> Path:
        return self.data_dir / "export"


def settings_from_env() -> Settings:
    """Defaults come from EVAL_* environment variables; CLI flags override them."""
    return Settings(
        data_dir=Path(os.getenv("EVAL_DATA_DIR", "data")),
        proxy=os.getenv("EVAL_PROXY", DEFAULT_PROXY) or None,
        timeout=float(os.getenv("EVAL_TIMEOUT", str(DEFAULT_TIMEOUT))),
        retries=int(os.getenv("EVAL_RETRIES", str(DEFAULT_RETRIES))),
        workers=int(os.getenv("EVAL_WORKERS", str(DEFAULT_WORKERS))),
        jitter=float(os.getenv("EVAL_JITTER", "0.1")),
        record_log_limit=int(os.getenv("EVAL_RECORD_LOG_LIMIT", str(DEFAULT_RECORD_LOG_LIMIT))),
    )
