import json

from evalcrawler.collectors.aider import parse as parse_aider
from evalcrawler.collectors.livecodebench import aggregate
from evalcrawler.collectors.lmarena import latest_boards
from evalcrawler.collectors.swebench import parse as parse_swe
from evalcrawler.rsc import array_props, flight_payload, script_payloads


def test_aider_table():
    html = """
    <table><tr><th></th><th>Model</th><th>Percent correct</th><th>Cost</th>
    <th>Command</th><th>Correct edit format</th><th>Edit Format</th></tr>
    <tr><td>▶</td><td>gpt-5 (high)</td><td>88.0%</td><td>$29.08</td>
    <td>aider --model openai/gpt-5</td><td>91.6%</td><td>diff</td></tr></table>
    """
    rows = parse_aider(html)
    assert rows == [
        {
            "model": "gpt-5 (high)",
            "percent_correct": 88.0,
            "cost_usd": 29.08,
            "command": "aider --model openai/gpt-5",
            "correct_edit_format": 91.6,
            "edit_format": "diff",
        }
    ]


def test_livecodebench_aggregate():
    data = {
        "models": [
            {
                "model_name": "demo",
                "model_repr": "Demo",
                "model_style": "API",
                "release_date": 1704067200000,
                "link": "https://example.com",
            }
        ],
        "performances": [
            {"model": "Demo", "pass@1": 50, "difficulty": "easy"},
            {"model": "Demo", "pass@1": 100, "difficulty": "hard"},
        ],
    }
    assert aggregate(data) == [
        {
            "model": "Demo",
            "model_name": "demo",
            "model_style": "API",
            "release_date": "2024-01-01",
            "link": "https://example.com",
            "pass@1": 75.0,
            "easy": 50.0,
            "medium": None,
            "hard": 100.0,
            "questions": 2,
        }
    ]


def test_swebench_embedded_json():
    data = [
        {
            "name": "Verified",
            "results": [
                {
                    "folder": "run-1",
                    "resolved": 72.5,
                    "model_display": "Demo",
                    "per_instance_details": {"huge": True},
                }
            ],
        }
    ]
    html = f'<script id="leaderboard-data" type="application/json">{json.dumps(data)}</script>'
    rows = parse_swe(html)
    assert rows[0]["board"] == "Verified"
    assert rows[0]["resolved"] == 72.5
    assert "per_instance_details" not in rows[0]


def test_lmarena_boards():
    meta = {
        "siblings": [
            {"rfilename": "text/latest-00000-of-00001.parquet"},
            {"rfilename": "vision/latest-00000-of-00001.parquet"},
            {"rfilename": "text/full-00000-of-00001.parquet"},
        ]
    }
    assert latest_boards(meta) == ["text", "vision"]


def test_rsc_array_props():
    payload = '1:{"initialModels":[{"slug":"a","score":1}],"other":[]}'
    html = f"<script>self.__next_f.push([1,{json.dumps(payload)}])</script>"
    assert script_payloads(html) == [payload]
    assert flight_payload(html) == payload
    assert array_props(flight_payload(html), "initialModels") == [[{"slug": "a", "score": 1}]]


def test_arcprize_cards():
    from evalcrawler.collectors.arcprize import parse as parse_arc

    html = """
    <div class="leaderboard-model-card" data-model-key='["Google","Gemini 4 Neon","2026-11-18T00:00:00.000Z"]'>
      <table><tr><th>Effort</th></tr>
      <tr><td></td><td>2026-11-18</td><td>98.5%</td><td>93.8%</td>
      <td>—</td><td>—</td><td>—</td><td>$1.2K</td></tr></table>
    </div>
    """
    rows = parse_arc(html)
    assert rows[0]["model"] == "Gemini 4 Neon"
    assert rows[0]["arc_agi_1"] == 98.5
    assert rows[0]["cost"] == "$1.2K"


def test_source_report_summary():
    from evalcrawler.models import SourceReport

    report = SourceReport(
        source="demo",
        label="Demo",
        status="ok",
        datasets_total=3,
        datasets_ok=3,
        records=12,
        inserted=2,
        updated=1,
        unchanged=9,
        removed=0,
        duration=1.25,
    )
    line = report.summary_line()
    assert "source Demo" in line
    assert "3/3 datasets" in line
    assert "+2 new" in line
