from __future__ import annotations

import logging
import random
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from typing import Any

from tqdm import tqdm

from .collectors import COLLECTORS, SOURCES
from .config import Settings
from .fetch import Fetcher
from .models import RunReport
from .raw import RawArchive
from .store import Store, export_latest, write_manifest

log = logging.getLogger(__name__)
FAILURE_RETRY_CAP = 300.0
TOTAL_DATASETS = sum(len(source.datasets) for source in SOURCES)


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def next_run_at(delay: float) -> str:
    target = datetime.now().astimezone() + timedelta(seconds=delay)
    return target.strftime("%Y-%m-%d %H:%M:%S")


def run_once(settings: Settings, store: Store) -> RunReport:
    started_at = utcnow()
    clock = time.monotonic()
    run_id = store.begin(started_at)
    totals = {"records": 0, "inserted": 0, "updated": 0, "unchanged": 0, "removed": 0}
    errors: dict[str, str] = {}
    ok_datasets: list[str] = []
    sources_ok = 0
    raw = RawArchive(settings.raw_dir)

    progress = tqdm(
        total=len(COLLECTORS),
        desc="sources",
        unit="src",
        leave=False,
        disable=None,
        file=sys.stderr,
    )
    try:
        with Fetcher(settings.proxy, settings.timeout, settings.retries) as fetcher:
            with ThreadPoolExecutor(max_workers=settings.workers) as pool:
                futures = {
                    pool.submit(collector.collect, fetcher, raw): collector
                    for collector in COLLECTORS
                }
                for future in as_completed(futures):
                    collector = futures[future]
                    source = collector.spec
                    progress.set_postfix_str(source.id)
                    try:
                        batches = future.result()
                    except Exception as exc:
                        message = f"{type(exc).__name__}: {exc}"
                        for spec in source.datasets:
                            store.fail_dataset(run_id, spec.dataset, message)
                            errors[spec.dataset] = message
                        errors[source.id] = message
                        progress.update(1)
                        continue

                    sources_ok += 1
                    for batch in batches:
                        try:
                            stats = store.apply_dataset(run_id, batch, observed_at=started_at)
                            ok_datasets.append(batch.dataset)
                            for field in totals:
                                totals[field] += getattr(stats, field)
                        except Exception as exc:
                            message = f"{type(exc).__name__}: {exc}"
                            store.fail_dataset(run_id, batch.dataset, message)
                            errors[batch.dataset] = message
                    progress.update(1)
    finally:
        progress.close()

    if not ok_datasets:
        status = "failed"
    elif errors:
        status = "partial"
    else:
        status = "ok"

    finished_at = utcnow()
    report = RunReport(
        run_id=run_id,
        status=status,
        started_at=started_at,
        finished_at=finished_at,
        duration=time.monotonic() - clock,
        sources_total=len(COLLECTORS),
        sources_ok=sources_ok,
        datasets_total=TOTAL_DATASETS,
        datasets_ok=len(ok_datasets),
        datasets_failed=TOTAL_DATASETS - len(ok_datasets),
        errors=errors,
        **totals,
    )
    store.finish(
        run_id,
        finished_at,
        status,
        {
            "sources_ok": sources_ok,
            "datasets_ok": len(ok_datasets),
            **totals,
            "errors": errors,
        },
    )

    try:
        export_latest(store, settings.export_dir, ok_datasets)
        write_manifest(store, settings.manifest_path, SOURCES)
    except Exception:
        log.exception("export/manifest failed")

    return report


def _next_delay(settings: Settings, failures: int) -> float:
    if failures == 0:
        base = settings.interval
    else:
        base = min(settings.interval, FAILURE_RETRY_CAP * 2 ** (failures - 1))
    delay = base * (1 + random.uniform(-settings.jitter, settings.jitter))
    return max(1.0, delay)


def run_forever(settings: Settings, store: Store, echo: Callable[[str], Any] = print) -> None:
    failures = 0
    while True:
        try:
            report = run_once(settings, store)
            failures = 0 if report.status != "failed" else failures + 1
        except Exception as exc:
            failures += 1
            log.exception("crawl run crashed")
            echo(f"{datetime.now():%Y-%m-%d %H:%M:%S} | failed | {type(exc).__name__}: {exc}")
            report = None

        delay = _next_delay(settings, failures)
        next_at = next_run_at(delay)
        if report is not None:
            echo(report.summary_line(next_at))
            if report.errors:
                echo(report.error_line())

        try:
            time.sleep(delay)
        except KeyboardInterrupt:
            echo("daemon stopped")
            return
