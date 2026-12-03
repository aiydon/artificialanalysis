from __future__ import annotations

import random
import sys
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from typing import Any

from loguru import logger
from tqdm import tqdm

from .collectors import COLLECTORS
from .config import Settings
from .fetch import Fetcher
from .models import (
    DatasetBatch,
    DatasetStats,
    RunReport,
    SourceReport,
    SourceSpec,
    SourceState,
)
from .raw import RawArchive
from .store import Store, export_latest, write_manifest

FAILURE_RETRY_SECONDS = 30 * 60
MAX_SLEEP_SECONDS = 60 * 60


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def iso_after(seconds: float, at: datetime | None = None) -> str:
    target = (at or datetime.now(timezone.utc)) + timedelta(seconds=seconds)
    return target.astimezone(timezone.utc).isoformat(timespec="seconds")


def seconds_until(value: str | None) -> float | None:
    if not value:
        return None
    try:
        target = datetime.fromisoformat(value)
    except ValueError:
        return None
    if target.tzinfo is None:
        target = target.replace(tzinfo=timezone.utc)
    return max(0.0, (target - datetime.now(timezone.utc)).total_seconds())


def next_run_at(delay: float) -> str:
    target = datetime.now().astimezone() + timedelta(seconds=delay)
    return target.strftime("%Y-%m-%d %H:%M:%S")


def due_sources(
    store: Store,
    sources: Sequence[SourceSpec],
    now: str | None = None,
) -> list[SourceSpec]:
    states = store.source_states()
    current = now or utcnow()
    return [
        source
        for source in sources
        if (state := states.get(source.id)) is None
        or not state.next_due_at
        or state.next_due_at <= current
    ]


def _collect_source(
    collector: Any,
    settings: Settings,
    raw: RawArchive,
) -> list[DatasetBatch]:
    source = collector.spec
    proxy = settings.proxy if source.proxy else None
    if source.proxy and not proxy:
        raise ValueError(f"{source.id}: requires a proxy but none is configured")
    with Fetcher(proxy, settings.timeout, settings.retries) as fetcher:
        return collector.collect(fetcher, raw)


def _log_events(stats: DatasetStats, limit: int) -> None:
    events = stats.events
    if not events:
        return
    inserts = [event for event in events if event.change == "insert"]
    changed = [event for event in events if event.change != "insert"]
    markers = {"insert": "+", "update": "~", "remove": "-"}
    for event in changed:
        logger.info(
            "{} {} / {} │ {}",
            markers[event.change],
            event.dataset,
            event.key,
            event.summary,
        )
    for event in inserts[:limit]:
        logger.info(
            "{} {} / {} │ {}",
            markers[event.change],
            event.dataset,
            event.key,
            event.summary,
        )
    hidden = max(0, len(inserts) - limit)
    if hidden:
        logger.info(
            "… {} more inserts in {} (limit {}; --log-limit 0 shows all)",
            hidden,
            stats.dataset,
            limit,
        )


def _state_after(
    source: SourceSpec,
    previous: SourceState | None,
    attempted_at: str,
    ok: bool,
    error: str | None,
    records: int,
    jitter: float,
) -> SourceState:
    if ok:
        delay = source.interval * (1 + random.uniform(-jitter, jitter))
        due = iso_after(delay)
    else:
        due = iso_after(min(source.interval, FAILURE_RETRY_SECONDS))
    return SourceState(
        source=source.id,
        interval=source.interval,
        last_attempt_at=attempted_at,
        last_success_at=attempted_at if ok else (previous.last_success_at if previous else None),
        next_due_at=due,
        last_error=error,
        records=records,
    )


def run_once(
    settings: Settings,
    store: Store,
    source_ids: Sequence[str] | None = None,
    due_only: bool = False,
) -> RunReport | None:
    wanted = tuple(source_ids) if source_ids else settings.sources
    selected = [collector for collector in COLLECTORS if not wanted or collector.spec.id in wanted]
    if due_only:
        due = {source.id for source in due_sources(store, [c.spec for c in selected])}
        selected = [collector for collector in selected if collector.spec.id in due]
    if not selected:
        return None

    started_at = utcnow()
    clock = time.monotonic()
    run_id = store.begin(started_at)
    totals = {"records": 0, "inserted": 0, "updated": 0, "unchanged": 0, "removed": 0}
    errors: dict[str, str] = {}
    ok_datasets: list[str] = []
    sources_ok = 0
    source_reports: list[SourceReport] = []
    raw = RawArchive(settings.raw_dir)
    states = store.source_states()
    source_started = {collector.spec.id: time.monotonic() for collector in selected}

    progress = tqdm(
        total=len(selected),
        desc="sources",
        unit="src",
        leave=False,
        disable=None,
        file=sys.stderr,
    )
    try:
        with ThreadPoolExecutor(max_workers=min(settings.workers, len(selected))) as pool:
            futures = {
                pool.submit(_collect_source, collector, settings, raw): collector
                for collector in selected
            }
            for future in as_completed(futures):
                collector = futures[future]
                source = collector.spec
                progress.set_postfix_str(source.id)
                batches: list[DatasetBatch] = []
                source_error: str | None = None
                try:
                    batches = future.result()
                except Exception as exc:
                    source_error = f"{type(exc).__name__}: {exc}"
                    logger.opt(exception=exc).error("{} failed: {}", source.id, source_error)
                    for spec in source.datasets:
                        store.fail_dataset(run_id, spec.dataset, source_error)
                        errors[spec.dataset] = source_error
                    errors[source.id] = source_error
                    report = SourceReport(
                        source=source.id,
                        label=source.label,
                        status="failed",
                        datasets_total=len(source.datasets),
                        datasets_ok=0,
                        records=0,
                        inserted=0,
                        updated=0,
                        unchanged=0,
                        removed=0,
                        duration=time.monotonic() - source_started[source.id],
                        errors=(source_error,),
                    )
                    source_reports.append(report)
                    logger.error(report.summary_line())
                    progress.update(1)
                    previous = states.get(source.id)
                    store.set_source_state(
                        _state_after(
                            source,
                            previous,
                            started_at,
                            False,
                            source_error,
                            previous.records if previous else 0,
                            settings.jitter,
                        )
                    )
                    continue

                produced = {batch.dataset for batch in batches}
                source_records = 0
                source_totals = {
                    "records": 0,
                    "inserted": 0,
                    "updated": 0,
                    "unchanged": 0,
                    "removed": 0,
                }
                source_ok_datasets = 0
                for spec in source.datasets:
                    if spec.dataset not in produced:
                        message = "collector returned no batch"
                        store.fail_dataset(run_id, spec.dataset, message)
                        errors[spec.dataset] = message
                        source_error = message
                for batch in batches:
                    try:
                        stats = store.apply_dataset(run_id, batch, observed_at=started_at)
                        ok_datasets.append(batch.dataset)
                        source_ok_datasets += 1
                        source_records += stats.records
                        for field in totals:
                            totals[field] += getattr(stats, field)
                        for field in source_totals:
                            source_totals[field] += getattr(stats, field)
                        _log_events(stats, settings.record_log_limit)
                    except Exception as exc:
                        message = f"{type(exc).__name__}: {exc}"
                        logger.opt(exception=exc).error("{} failed: {}", batch.dataset, message)
                        store.fail_dataset(run_id, batch.dataset, message)
                        errors[batch.dataset] = message
                        source_error = message

                if not source_error:
                    sources_ok += 1
                report = SourceReport(
                    source=source.id,
                    label=source.label,
                    status=(
                        "ok"
                        if not source_error
                        else ("partial" if source_ok_datasets else "failed")
                    ),
                    datasets_total=len(source.datasets),
                    datasets_ok=source_ok_datasets,
                    duration=time.monotonic() - source_started[source.id],
                    errors=(source_error,) if source_error else (),
                    **source_totals,
                )
                source_reports.append(report)
                logger.info(report.summary_line())
                previous = states.get(source.id)
                store.set_source_state(
                    _state_after(
                        source,
                        previous,
                        started_at,
                        source_error is None,
                        source_error,
                        source_records,
                        settings.jitter,
                    )
                )
                progress.update(1)
    finally:
        progress.close()

    total_datasets = sum(len(collector.spec.datasets) for collector in selected)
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
        sources_total=len(selected),
        sources_ok=sources_ok,
        datasets_total=total_datasets,
        datasets_ok=len(ok_datasets),
        datasets_failed=total_datasets - len(ok_datasets),
        errors=errors,
        sources=tuple(source.spec.id for source in selected),
        source_reports=tuple(source_reports),
        **totals,
    )
    store.finish(
        run_id,
        finished_at,
        status,
        {
            "sources_ok": sources_ok,
            "datasets_ok": len(ok_datasets),
            "datasets_total": total_datasets,
            **totals,
            "errors": errors,
            "sources": report.sources,
        },
    )

    try:
        export_latest(store, settings.export_dir, ok_datasets)
        write_manifest(store, settings.manifest_path, [source.spec for source in COLLECTORS])
    except Exception:
        logger.exception("export/manifest failed")

    return report


def _next_wait(store: Store) -> float:
    states = store.source_states()
    due = [seconds_until(state.next_due_at) for state in states.values()]
    due = [value for value in due if value is not None]
    if not due:
        return MAX_SLEEP_SECONDS
    return max(1.0, min(due))


def run_forever(settings: Settings, store: Store, echo: Callable[[str], Any] = logger.info) -> None:
    while True:
        try:
            report = run_once(settings, store, due_only=True)
        except Exception as exc:
            logger.opt(exception=exc).error("crawl crashed: {}", type(exc).__name__)
            report = None
        if report is not None:
            wait = _next_wait(store)
            echo(report.summary_line(next_run_at(wait)))
            if report.errors:
                echo(report.error_line())
        try:
            time.sleep(_next_wait(store))
        except KeyboardInterrupt:
            echo("daemon stopped")
            return
