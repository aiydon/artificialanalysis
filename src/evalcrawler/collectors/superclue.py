from __future__ import annotations

from datetime import date
from typing import Any
from urllib.parse import quote

from ..fetch import Fetcher
from ..models import DatasetBatch, DatasetSpec, SourceSpec
from ..parsers import xlsx_rows
from ..raw import RawArchive
from .base import Collector

BASE = "https://www.superclueai.com"


def month_candidates(today: date, count: int = 7) -> list[tuple[int, int]]:
    months = []
    year, month = today.year, today.month
    for _ in range(count):
        months.append((year, month))
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return months


def file_url(kind: str, year: int, month: int) -> str:
    if kind == "general":
        name = f"{year}年{month}月.xlsx"
        return f"{BASE}/data/generalboard/{quote(name)}"
    name = f"{year}年{month}月_成本.xlsx"
    return f"{BASE}/data/latency_and_price/{quote(name)}"


class SuperCLUECollector(Collector):
    spec = SourceSpec(
        id="superclue",
        label="SuperCLUE",
        group="中文",
        homepage="https://www.superclueai.com/",
        cadence="monthly general board; frequent special boards",
        interval=24 * 60 * 60,
        datasets=(
            DatasetSpec(
                dataset="superclue_general",
                label="SuperCLUE 中文通用榜",
                key=("model",),
                primary=True,
            ),
            DatasetSpec(
                dataset="superclue_cost",
                label="SuperCLUE 单题成本",
                key=("model",),
            ),
        ),
    )

    def collect(self, fetcher: Fetcher, raw: RawArchive) -> list[DatasetBatch]:
        general_content = None
        found_month = None
        for year, month in month_candidates(date.today()):
            content = fetcher.get_optional(file_url("general", year, month))
            if content is not None:
                general_content = content
                found_month = (year, month)
                break
        if general_content is None or found_month is None:
            raise ValueError("no SuperCLUE general board found in the last 7 months")
        cost_content = fetcher.get_optional(file_url("cost", *found_month))

        suffix = f"{found_month[0]}-{found_month[1]:02d}"
        general_ref = raw.save(
            "superclue",
            "superclue_general",
            file_url("general", *found_month),
            general_content,
            ".xlsx",
        )
        general_rows = xlsx_rows(general_content)
        records = []
        for row in general_rows:
            model = row.get("模型名称")
            if not model:
                continue
            rank = row.get("排名")
            records.append(
                {
                    "model": model,
                    "org": row.get("机构"),
                    "rank": rank if isinstance(rank, int) else None,
                    "params": row.get("总参数量"),
                    "active_params": row.get("激活参数"),
                    "access": row.get("开/闭源"),
                    "overall": row.get("总分"),
                    "agentic_coding": row.get("智能体编程"),
                    "math_reasoning": row.get("数理推理"),
                    "hallucination_control": row.get("幻觉控制"),
                    "instruction_following": row.get("精确指令遵循"),
                    "long_context": row.get("超长上下文"),
                    "month": suffix,
                }
            )
        if not records:
            raise ValueError("SuperCLUE general board has no model rows")

        batches = [self.batch("superclue_general", records, [general_ref])]
        if cost_content:
            cost_ref = raw.save(
                "superclue",
                "superclue_cost",
                file_url("cost", *found_month),
                cost_content,
                ".xlsx",
            )
            cost_records = []
            for row in xlsx_rows(cost_content):
                model = row.get("模型名称")
                if not model:
                    continue
                record: dict[str, Any] = {"model": model, "org": row.get("机构")}
                record.update(
                    {key: value for key, value in row.items() if key not in ("模型名称", "机构")}
                )
                record["avg_cost_cny"] = row.get("平均单题成本(元)")
                record["input_price_cny"] = row.get("未缓存输入单价(元/百万tokens)")
                record["output_price_cny"] = row.get("输出单价(元/百万tokens)")
                record["month"] = suffix
                cost_records.append(record)
            if cost_records:
                batches.append(self.batch("superclue_cost", cost_records, [cost_ref]))
        return batches
