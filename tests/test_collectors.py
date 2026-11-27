import io
import json
from typing import Any, cast

from openpyxl import Workbook

from evalcrawler.collectors.epoch import EpochCollector
from evalcrawler.collectors.livebench import LiveBenchCollector
from evalcrawler.collectors.opencompass import HISTORY, OFFICIAL, OpenCompassCollector
from evalcrawler.collectors.superclue import SuperCLUECollector
from evalcrawler.fetch import Fetcher
from evalcrawler.raw import RawArchive


class FakeFetcher:
    def __init__(self, pages: dict[str, bytes]) -> None:
        self.pages = pages

    def get(self, url: str) -> bytes:
        return self.pages[url]

    def get_text(self, url: str) -> str:
        return self.pages[url].decode()

    def get_optional(self, url: str) -> bytes | None:
        if any(token in url for token in ("generalboard", "data/20261106")):
            return self.pages.get(url)
        return self.pages.get(url)


def as_fetcher(fake: FakeFetcher) -> Fetcher:
    return cast(Fetcher, fake)


def test_epoch_collector(tmp_path):
    pages = {
        "https://epoch.ai/data/eci_scores.csv": b"Model,eci,Organization\nA,10,OpenAI\n",
        "https://epoch.ai/data/processed_data_for_eci.csv": (
            b"model_id,benchmark_id,performance,benchmark\nm1,b1,0.5,MATH\n"
        ),
        "https://epoch.ai/data/edi_scores.csv": b"benchmark_name,edi\nMATH,30\n",
    }
    batches = EpochCollector().collect(as_fetcher(FakeFetcher(pages)), RawArchive(tmp_path / "raw"))
    by_name = {item.dataset: item for item in batches}
    assert by_name["epoch_models"].records[0]["eci"] == 10
    assert by_name["epoch_benchmark_results"].key == (
        "model",
        "model_version",
        "benchmark",
    )
    assert len(by_name["epoch_models"].raw) == 1


def test_opencompass_collector(tmp_path):
    data = {
        "modelBase": {
            "m1": {"model": "Model One", "org": "OpenAI", "country": "us"},
            "m2": {"model": "Model Two", "org": "Alibaba", "country": "cn"},
        },
        "OverallTable": [
            {"key": "m1", "Average": 80, "Knowledge": 70},
            {"key": "m2", "Average": 90, "Knowledge": 95},
        ],
        "KnowledgeTable": [{"key": "m1", "Average": 70, "FormalScientificKnowledge": 99}],
        "AgentTable": [
            {
                "key": "m1",
                "Average": 75,
                "TaskPlanningAndToolUse": 80,
                "CodeAndTerminalExecution": 70,
                "DataAnalysisAndDeepResearch": 60,
            }
        ],
        "AbstractionTable": [],
        "ReasoningTable": [],
        "InteractionTable": [],
        "SafetyTable": [],
    }
    history = {"records": [{"id": "e1", "date": "2026-11-20", "text": {"zh-CN": "x"}}]}
    pages = {
        OFFICIAL: json.dumps(data).encode(),
        HISTORY: json.dumps(history).encode(),
    }
    batches = OpenCompassCollector().collect(
        as_fetcher(FakeFetcher(pages)), RawArchive(tmp_path / "raw")
    )
    by_name = {item.dataset: item for item in batches}
    assert by_name["opencompass_models"].records[0]["Average"] == 80
    assert by_name["opencompass_agents"].records[0]["TaskPlanningAndToolUse"] == 80
    assert by_name["opencompass_categories"].records[0]["key"] == "Knowledge:m1"
    assert by_name["opencompass_history"].records[0]["id"] == "e1"


def test_superclue_collector(tmp_path):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(
        [
            "排名",
            "模型名称",
            "机构",
            "总参数量",
            "激活参数",
            "开/闭源",
            "总分",
            "智能体编程",
            "数理推理",
            "幻觉控制",
            "精确指令遵循",
            "超长上下文",
        ]
    )
    sheet.append([1, "Qwen", "阿里", "2TB", "71B", "闭源", 80.0, 70, 75, 85, 90, 95])
    buffer = io.BytesIO()
    workbook.save(buffer)
    content = buffer.getvalue()

    class SuperFake(FakeFetcher):
        def get_optional(self, url: str) -> bytes | None:
            return content if "generalboard" in url else None

    batches = SuperCLUECollector().collect(as_fetcher(SuperFake({})), RawArchive(tmp_path / "raw"))
    assert len(batches) == 1
    record = batches[0].records[0]
    assert record["model"] == "Qwen"
    assert record["overall"] == 80.0
    assert record["agentic_coding"] == 70
    assert record["rank"] == 1


def test_livebench_collector(tmp_path):
    base = "https://livebench.ai"
    homepage = b'<html><script src="./static/js/main.js"></script></html>'
    js = b'Yt=["20261014","20261106"]'
    pages: dict[str, bytes] = {
        base + "/": homepage,
        base + "/static/js/main.js": js,
        f"{base}/data/20261014/table.csv": b"model,coding\nold,1\n",
        f"{base}/data/20261106/table.csv": b"model,reasoning,coding\nnew,90,80\n",
        f"{base}/data/20261106/cost.csv": b"model,input_price_per_million\nnew,1.5\n",
        f"{base}/data/20261106/llm_time.csv": b"model,reasoning\nnew,2.0\n",
        f"{base}/data/20261106/categories.json": json.dumps({"Reasoning": ["reasoning"]}).encode(),
        f"{base}/data/20261106/breakdown.json": json.dumps({"Reasoning": {"parts": []}}).encode(),
    }

    class LiveFake(FakeFetcher):
        def get_optional(self, url: str) -> bytes | None:
            return self.pages.get(url)

    batches = LiveBenchCollector().collect(
        as_fetcher(LiveFake(pages)), RawArchive(tmp_path / "raw")
    )
    by_name = {item.dataset: item for item in batches}
    assert by_name["livebench_scores"].records[0]["model"] == "new"
    assert by_name["livebench_scores"].records[0]["reasoning"] == 90
    assert by_name["livebench_release"].records[0]["release"] == "20261106"
    assert len(by_name["livebench_release"].raw) == 2
