from __future__ import annotations

import json
import sys
from pathlib import Path

import click
from loguru import logger

from . import __version__
from .collectors import SOURCES, dataset_names
from .config import Settings, settings_from_env
from .crawl import run_forever, run_once
from .store import Store, export_latest, write_manifest

SOURCE_IDS = tuple(source.id for source in SOURCES)


def configure_logging(level: str) -> None:
    logger.remove()
    logger.add(
        sys.stderr,
        level=level.upper(),
        colorize=sys.stderr.isatty(),
        format=(
            "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
            "<level>{level: <7}</level> | <level>{message}</level>"
        ),
    )


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(__version__, prog_name="eval-crawler")
@click.option("--data-dir", type=click.Path(path_type=Path), help="data directory (default: data)")
@click.option(
    "--proxy",
    help="HTTP(S) proxy for sources marked proxy=True (default: EVAL_PROXY or localhost:7890)",
)
@click.option("--timeout", type=float, help="per-request timeout in seconds")
@click.option("--retries", type=int, help="retry attempts per request")
@click.option("--workers", type=int, help="parallel sources")
@click.option("--log-limit", type=int, help="max inserted-record lines per dataset; 0 = unlimited")
@click.option(
    "--source",
    "sources",
    multiple=True,
    type=click.Choice(SOURCE_IDS),
    help="limit to one or more sources (repeatable)",
)
@click.option(
    "--log-level",
    type=click.Choice(["DEBUG", "INFO", "WARNING", "ERROR"], case_sensitive=False),
    default="INFO",
    show_default=True,
)
@click.pass_context
def cli(
    ctx: click.Context,
    data_dir: Path | None,
    proxy: str | None,
    timeout: float | None,
    retries: int | None,
    workers: int | None,
    log_limit: int | None,
    sources: tuple[str, ...],
    log_level: str,
) -> None:
    """Archive public AI leaderboards into an incremental SQLite database."""
    configure_logging(log_level)
    base = settings_from_env()
    settings = Settings(
        data_dir=data_dir or base.data_dir,
        proxy=base.proxy if proxy is None else (proxy or None),
        timeout=base.timeout if timeout is None else timeout,
        retries=base.retries if retries is None else retries,
        workers=base.workers if workers is None else workers,
        jitter=base.jitter,
        record_log_limit=base.record_log_limit if log_limit is None else log_limit,
        sources=sources,
    )
    if settings.workers < 1:
        raise click.BadParameter("must be at least 1", param_hint="--workers")
    if settings.retries < 1:
        raise click.BadParameter("must be at least 1", param_hint="--retries")
    if settings.record_log_limit < 0:
        raise click.BadParameter("must be >= 0", param_hint="--log-limit")
    ctx.obj = settings


def _run(settings: Settings, due_only: bool) -> None:
    store = Store(settings.db_path)
    try:
        report = run_once(settings, store, due_only=due_only)
    finally:
        store.close()
    if report is None:
        click.echo("nothing due")
        return
    click.echo(report.summary_line())
    if report.errors:
        click.echo(report.error_line())
    if report.status == "failed":
        raise SystemExit(1)


@cli.command()
@click.pass_obj
def crawl(settings: Settings) -> None:
    """Crawl the selected sources once, regardless of their next-due time."""
    _run(settings, due_only=False)


@cli.command()
@click.pass_obj
def due(settings: Settings) -> None:
    """Crawl only sources whose per-leaderboard interval has elapsed."""
    _run(settings, due_only=True)


@cli.command()
@click.option("--jitter", type=float, help="random +/- fraction on successful intervals")
@click.pass_obj
def daemon(settings: Settings, jitter: float | None) -> None:
    """Run due sources forever, sleeping until the next per-source deadline."""
    if jitter is not None:
        if jitter < 0 or jitter > 1:
            raise click.BadParameter("must be between 0 and 1", param_hint="--jitter")
        settings = settings.model_copy(update={"jitter": jitter})
    settings = settings.model_copy(update={"record_events": False})
    store = Store(settings.db_path)
    try:
        run_forever(settings, store, echo=click.echo)
    except KeyboardInterrupt:
        logger.info("daemon stopped")
    finally:
        store.close()


@cli.command()
@click.pass_obj
def export(settings: Settings) -> None:
    """Export the latest snapshot and refresh the dashboard manifest."""
    store = Store(settings.db_path)
    try:
        written = export_latest(store, settings.export_dir, dataset_names())
        write_manifest(store, settings.manifest_path, SOURCES)
    finally:
        store.close()
    click.echo(json.dumps(written, indent=2))


@cli.command()
@click.pass_obj
def stats(settings: Settings) -> None:
    """Show the last run, coverage, source freshness and raw archive size."""
    store = Store(settings.db_path)
    try:
        click.echo(json.dumps(store.stats(), indent=2, ensure_ascii=False))
    finally:
        store.close()


@cli.command("datasets")
def list_datasets() -> None:
    """List sources, intervals and datasets."""
    for source in SOURCES:
        proxy = " proxy" if source.proxy else ""
        interval = (
            f"{source.interval // 3600}h"
            if source.interval % 3600 == 0
            else f"{source.interval // 60}m"
        )
        click.echo(f"[{source.group}] {source.label} · every {interval}{proxy}")
        for spec in source.datasets:
            marker = "*" if spec.primary else " "
            click.echo(f" {marker} {spec.dataset:<30} {spec.label}")


@cli.command()
@click.argument("dataset")
@click.argument("key")
@click.option("--limit", default=20, show_default=True, help="number of changes to show")
@click.pass_obj
def history(settings: Settings, dataset: str, key: str, limit: int) -> None:
    """Show recorded changes for one dataset record."""
    store = Store(settings.db_path)
    try:
        rows = store.history(dataset, key, limit)
    finally:
        store.close()
    if not rows:
        raise click.ClickException(f"no changes for {dataset}/{key}")
    for row in rows:
        click.echo(f"{row['observed_at']}  {row['change']:<6}  {row['payload']}")


def main() -> None:
    cli(prog_name="eval-crawler")
