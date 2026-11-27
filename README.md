# eval-crawler

增量备份公开 AI 模型/Agent 评测榜单，保留原始文件与当前记录，附一个 Bun + TypeScript + ECharts 看板。

不再抓取 artificialanalysis.ai。当前选择的是**直连可访问、更新稳定、国内外模型都覆盖**的四个榜单。

## 数据源

| 源 | 更新节奏 | 最近数据（本次实测） | 覆盖 |
| --- | --- | --- | --- |
| [Epoch AI](https://epoch.ai/benchmarks) | 每日 | 2026-11-28 | 258 个模型、2,917 条 benchmark 结果、57 个 benchmark；Alibaba/DeepSeek/Z.ai/Moonshot/ByteDance/MiniMax + OpenAI/Anthropic/Google |
| [OpenCompass 司南](https://rank.opencompass.org.cn/leaderboard/llm) | 每周多次 | 最新上榜 2026-11-20 | 27 个模型 + 7 个能力表 + Agent 分项 + 更新历史；国内外旗舰模型 |
| [SuperCLUE](https://www.superclueai.com/) | 月度总榜 + 高频专项 | 2026-11 | 21 个模型，中文通用榜 + 单题成本；DeepSeek/Qwen/GLM/Kimi + GPT/Gemini |
| [LiveBench 2.0](https://livebench.ai/) | 2–3 周一个 release | release 2026-11-06 | 41 个模型，7 个能力维度 + 成本 + 时间；国内外主流模型 |

默认每 **4 小时** 抓一次（`INTERVAL=14400`）。这些源大多日更或周更，同时网络跨境不稳定，4 小时在新鲜度和请求量之间比较均衡。

## 数据产物

### 1. 增量 SQLite

`data/evals.db`：

- `records(dataset, record_key, payload, content_hash, first_seen, last_seen, last_changed, active)`
  - 每个 key 只保留当前 payload；未变化时仅更新 `last_seen`。
  - 下榜记录标记 `active=0`，不删除历史。
- `changes(...)`：只记录 `insert` / `update` / `remove` 事件。
- `runs` / `dataset_runs`：每次运行及每个数据集的新增、变化、删除、耗时、错误。
- `raw_files(...)`：原始下载文件的 SHA-256、路径、大小、首次出现时间。
- `latest` 视图：当前有效记录。

### 2. 原始文件归档

`data/raw/<source>/<sha16>-<filename>`，内容寻址：

- 同一文件只写一次；重复抓取不增加磁盘占用。
- 保存 Epoch CSV、OpenCompass JSON、SuperCLUE XLSX、LiveBench CSV/JSON。
- 即使站点改版，原始快照仍可回放/重新解析。

实测首次：13 个数据集、3,620 条记录、12 个原始文件（约 620 KB）、SQLite 4.3 MB。第二次抓取 0 新增/0 变化，数据库和 raw 目录都不增长。

### 3. 导出

`make export` 写出 `data/export/<dataset>.jsonl` 与 `.csv`，并刷新 `data/datasets.json`（看板目录）。

## 数据集

共 13 个：

```
epoch_models                Epoch ECI 模型表（258）
epoch_benchmark_results     模型 × benchmark 性能（2,917）
epoch_benchmarks            benchmark 难度 EDI（57）

opencompass_models          OpenCompass 总榜（27）
opencompass_agents          Agent 分项（27）
opencompass_categories      7 个能力表长表（162）
opencompass_history         榜单更新记录

superclue_general           SuperCLUE 中文通用榜（21）
superclue_cost              单题成本（21）

livebench_scores            LiveBench 7 维分数（41）
livebench_costs             LiveBench 成本（41）
livebench_times             LiveBench 耗时（41）
livebench_release           release / 类别 / 权重元数据
```

`make datasets` 查看完整列表；看板默认显示 10 个可用榜单，勾选“显示隐藏数据”可查看 3 个长表/元数据数据集。

## 工程实现

- **httpx**：共享 Client、连接池；默认超时 **240s**（跨境链路慢）。
- **tenacity**：传输错误、408/425/429/5xx 指数退避重试，默认 4 次，2–30s 抖动。
- **parsel**：发现 LiveBench 构建脚本、Epoch 页面链接。
- **pydantic**：Settings、DatasetSpec、SourceSpec、DatasetBatch、RunReport。
- **tqdm**：按源显示进度；后台自动关闭，只保留一行汇总。
- **openpyxl**：解析 SuperCLUE 月度 XLSX。
- **sqlite3 + SHA-256**：增量记录；content-addressed 原始归档。
- 4 个源并行抓取（`--workers`），SQLite 写入单线程串行。

## 使用

```bash
make install
make once                          # 默认直连
make once PROXY=http://127.0.0.1:7890 TIMEOUT=300   # 网络差时
make start                         # 后台常驻，无需 crontab
make dashboard                     # Bun 看板 :8501
make status / logs / stop
make stats / datasets / export
```

每次运行输出一行：

```
2026-11-28 01:17:35 | ok | 4/4 sources | 13/13 datasets | 3,620 records | +3,620 new | ~0 changed | -0 removed | 53.8s | next 2026-11-28 05:17:35
```

网络差时 tenacity 会自动重试；正常约 30–60s，跨境链路抖动时单轮可能拉长到数分钟。不会因单个源失败而退出，失败源会在第二行列出。

## 看板

```bash
make dashboard
```

- Overview：最近运行、活跃记录、每次运行变化、数据集规模。
- Leaderboard：任意数据集，自动选择主指标/价格轴；搜索、Top N、对数轴、Pareto、可排序表格、CSV。
- Trends：单个模型/记录的 `changes` 历史。
- Runs：每个数据集每次抓取的增量与错误。
- 明暗主题、60s 自动刷新、`/` 聚焦搜索、隐藏数据集开关、选择状态持久化。
- API：`/api/summary`、`/api/records`、`/api/history`、`/api/runs`。

看板只读 `data/evals.db`，数据缓存 15s。

## 查询

```bash
sqlite3 data/evals.db "SELECT dataset, COUNT(*) FROM latest GROUP BY dataset;"

# ECI 最高的模型
sqlite3 data/evals.db "
SELECT json_extract(payload,'$.Model'),
       json_extract(payload,'$.eci'),
       json_extract(payload,'$.Organization')
FROM latest WHERE dataset='epoch_models'
ORDER BY json_extract(payload,'$.eci') DESC LIMIT 10;"

uv run eval-crawler history epoch_models 'Claude Fable 5.2'
```

## 结构

```
src/evalcrawler/
  config.py          pydantic Settings
  fetch.py           httpx + tenacity
  parsers.py         CSV / JSON / XLSX / parsel 工具
  raw.py             content-addressed 原始归档
  store.py           增量 SQLite + manifest + exports
  crawl.py           并行抓取、tqdm、常驻循环
  cli.py             click 命令
  collectors/
    epoch.py
    opencompass.py
    superclue.py
    livebench.py

web/                 Bun + TypeScript + ECharts 看板
```

## 限制

- OpenCompass 只取站点当前启用的 **text-only** 榜单；`full` 模式在站点上尚未启用。
- SuperCLUE 只取通用榜和成本榜；Agent/多模态等子榜需要登录/交互，暂未纳入。
- LiveBench 只备份当前 release，不回溯历史 release。
- Epoch 取 ECI、模型×benchmark、EDI 三张表，不下载完整 `benchmark_data.zip`。
- 站点改版或接口迁移会导致对应源失败，但不会删除已有记录；失败会在运行摘要中列出。
