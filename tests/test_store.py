import csv
import json
import sqlite3

from evalcrawler.models import DatasetBatch, DatasetSpec, RawRef, SourceSpec
from evalcrawler.store import Store, export_latest, flatten, write_manifest


def batch(records, key=("model",), dataset="demo") -> DatasetBatch:
    return DatasetBatch(
        dataset=dataset,
        label="Demo",
        group="Demo",
        key=key,
        records=records,
    )


def source() -> SourceSpec:
    return SourceSpec(
        id="demo",
        label="Demo",
        group="Demo",
        homepage="https://example.com",
        cadence="daily",
        datasets=(DatasetSpec(dataset="demo", label="Demo", key=("model",), primary=True),),
    )


def test_flatten_nested_and_lists():
    assert flatten({"a": {"b": 1}, "c": [1, 2], "d": None}) == {
        "a.b": 1,
        "c": "[1, 2]",
        "d": None,
    }


def test_incremental_insert_update_remove_and_raw(tmp_path):
    store = Store(tmp_path / "evals.db")
    raw = RawRef(
        source="demo",
        dataset="demo",
        url="https://example.com/a.csv",
        sha256="a" * 64,
        path="raw/demo/" + "a" * 16 + "-a.csv",
        size=10,
    )
    run1 = store.begin("t0")
    first = store.apply_dataset(
        run1,
        batch(
            [{"model": "m1", "score": 1}, {"model": "m2", "score": 2}],
        ),
        "t1",
    )
    assert (first.inserted, first.updated, first.removed) == (2, 0, 0)

    run2 = store.begin("t1")
    second_batch = DatasetBatch(
        dataset="demo",
        label="Demo",
        group="Demo",
        key=("model",),
        records=[{"model": "m1", "score": 1}, {"model": "m2", "score": 3}],
        raw=(raw,),
    )
    second = store.apply_dataset(run2, second_batch, "t2")
    assert (second.inserted, second.updated, second.unchanged, second.removed) == (0, 1, 1, 0)
    assert store._db.execute("SELECT COUNT(*) FROM raw_files").fetchone()[0] == 1

    run3 = store.begin("t2")
    third = store.apply_dataset(run3, batch([{"model": "m1", "score": 1}]), "t3")
    assert (third.inserted, third.updated, third.removed) == (0, 0, 1)

    latest = store.latest("demo")
    assert [row["record_key"] for row in latest] == ["m1"]
    history = store.history("demo", "m2", limit=10)
    assert [row["change"] for row in reversed(history)] == ["insert", "update", "remove"]
    store.close()


def test_export_and_manifest(tmp_path):
    store = Store(tmp_path / "evals.db")
    run = store.begin("t0")
    store.apply_dataset(run, batch([{"model": "m1", "score": 2, "meta": {"x": 1}}]), "t1")
    written = export_latest(store, tmp_path / "export", ["demo", "missing"])
    assert written == {"demo": 1}
    rows = list(csv.DictReader((tmp_path / "export" / "demo.csv").open()))
    assert rows[0]["model"] == "m1"
    assert rows[0]["meta.x"] == "1"
    record = json.loads((tmp_path / "export" / "demo.jsonl").read_text().strip())
    assert record["_dataset"] == "demo"

    payload = write_manifest(store, tmp_path / "datasets.json", [source()])
    assert payload["datasets"][0]["count"] == 1
    assert payload["sources"][0]["id"] == "demo"
    assert payload["sources"][0]["records"] == 0
    store.close()


def test_stats_decodes_totals(tmp_path):
    store = Store(tmp_path / "evals.db")
    run = store.begin("t0")
    store.finish(run, "t1", "ok", {"records": 2, "inserted": 2})
    stats = store.stats()
    assert stats["last_run"]["totals"]["records"] == 2
    store.close()


def test_compress_legacy_raw_files(tmp_path):
    from pathlib import Path

    store = Store(tmp_path / "evals.db")
    raw_dir = tmp_path / "raw"
    old = raw_dir / "demo" / "old.html"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"<html>" + b"x" * 1000 + b"</html>")
    run = store.begin("t0")
    batch_with_raw = DatasetBatch(
        dataset="demo",
        label="Demo",
        group="Demo",
        key=("model",),
        records=[{"model": "m1"}],
        raw=(
            RawRef(
                source="demo",
                dataset="demo",
                url="https://example.com/old.html",
                sha256="a" * 64,
                path="raw/demo/old.html",
                size=1013,
            ),
        ),
    )
    store.apply_dataset(run, batch_with_raw, "t1")
    assert store.compress_raw(raw_dir) == 1
    row = store._db.execute("SELECT path, size FROM raw_files").fetchone()
    assert row["path"].endswith(".html.gz")
    assert row["size"] < 1013
    assert not old.exists()
    store.close()


def test_legacy_database_is_archived(tmp_path):
    path = tmp_path / "evals.db"
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE observations (run_id INTEGER)")
    connection.close()
    store = Store(path)
    store.close()
    assert list(tmp_path.glob("evals.legacy-*.db"))


def test_as_of_and_source_state(tmp_path):
    store = Store(tmp_path / "evals.db")
    first = store.begin("t0")
    store.apply_dataset(first, batch([{"model": "m1", "score": 1}]), "2026-01-01T00:00:00+00:00")
    second = store.begin("t1")
    store.apply_dataset(
        second,
        batch([{"model": "m1", "score": 2}, {"model": "m2", "score": 3}]),
        "2026-01-02T00:00:00+00:00",
    )
    as_of = store.as_of("demo", "2026-01-01T12:00:00+00:00")
    assert [(row["record_key"], json.loads(row["payload"])["score"]) for row in as_of] == [
        ("m1", 1)
    ]

    from evalcrawler.models import SourceState

    store.set_source_state(SourceState(source="demo", interval=3600, next_due_at="2026-01-03"))
    state = store.source_states()["demo"]
    assert state.interval == 3600
    assert store.stats()["source_state"]["demo"]["next_due_at"] == "2026-01-03"
    store.close()
