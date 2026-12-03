import io

from openpyxl import Workbook

from evalcrawler.collectors.livebench import release_candidates
from evalcrawler.collectors.superclue import month_candidates
from evalcrawler.parsers import coerce, csv_rows, record_key, xlsx_rows
from datetime import date


def test_coerce_scalars_and_dates():
    assert coerce("") is None
    assert coerce(" 42 ") == 42
    assert coerce("-1.5") == -1.5
    assert coerce("true") is True
    assert coerce("2026-11-28") == "2026-11-28"
    assert coerce("Qwen") == "Qwen"


def test_csv_rows_coerces_values():
    rows = csv_rows(b"model,score,date\nA,1.5,2026-11-01\n")
    assert rows == [{"model": "A", "score": 1.5, "date": "2026-11-01"}]


def test_xlsx_rows_and_blank_cells():
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["model", "score", None])
    sheet.append(["Qwen", 88.5, None])
    buffer = io.BytesIO()
    workbook.save(buffer)
    rows = xlsx_rows(buffer.getvalue())
    assert rows[0]["model"] == "Qwen"
    assert rows[0]["score"] == 88.5
    assert "column_3" not in rows[0]


def test_record_key_composite_and_fallback():
    record = {"model_id": "m1", "benchmark_id": "b2", "name": "x"}
    assert record_key(record, ("model_id", "benchmark_id")) == "m1/b2"
    assert record_key({"name": "x"}, ("missing",)) == "x"


def test_livebench_release_candidates():
    javascript = 'Yt=["20261014","20261025","20261106"]'
    assert release_candidates(javascript) == ["20261106", "20261025", "20261014"]


def test_superclue_month_candidates_wrap_year():
    assert month_candidates(date(2026, 1, 15), 3) == [(2026, 1), (2025, 12), (2025, 11)]


def test_raw_archive_deduplicates_content(tmp_path):
    from evalcrawler.raw import RawArchive

    archive = RawArchive(tmp_path / "raw")
    first = archive.save("demo", "demo", "https://example.com/a.csv", b"same", ".csv")
    second = archive.save("demo", "demo", "https://example.com/a.csv", b"same", ".csv")
    assert first.sha256 == second.sha256
    assert first.path == second.path
    assert len(list((tmp_path / "raw" / "demo").iterdir())) == 1


def test_raw_archive_compresses_results(tmp_path):
    import gzip

    from evalcrawler.raw import RawArchive

    archive = RawArchive(tmp_path / "raw")
    ref = archive.save(
        "demo", "demo", "https://example.com/page.html", b"<html>demo</html>", ".html"
    )
    assert ref.path.endswith(".html.gz")
    assert gzip.decompress((tmp_path / ref.path).read_bytes()) == b"<html>demo</html>"
    assert ref.size < len(b"<html>demo</html>") + 20
