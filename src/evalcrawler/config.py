from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, ConfigDict

# Epoch refreshes daily, OpenCompass several times a week, LiveBench every ~2
# weeks and SuperCLUE monthly. Four hours keeps the archive current while
# keeping the load on four public leaderboards low.
DEFAULT_INTERVAL = 4 * 60 * 60.0


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True)

    data_dir: Path = Path("data")
    proxy: str | None = None
    timeout: float = 240.0
    retries: int = 4
    interval: float = DEFAULT_INTERVAL
    jitter: float = 0.1
    workers: int = 4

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
        proxy=os.getenv("EVAL_PROXY") or None,
        timeout=float(os.getenv("EVAL_TIMEOUT", "240")),
        retries=int(os.getenv("EVAL_RETRIES", "4")),
        interval=float(os.getenv("EVAL_INTERVAL", str(DEFAULT_INTERVAL))),
        jitter=float(os.getenv("EVAL_JITTER", "0.1")),
        workers=int(os.getenv("EVAL_WORKERS", "4")),
    )
