# eval-crawler

增量备份公开 AI 模型/Agent 评测榜单，保留原始文件、当前记录和变更历史，附一个 Bun + TypeScript + ECharts 看板。

## 数据源与更新频率

每个源独立调度，不再用一个固定循环同时抓全部榜单。`daemon` 只运行到期的源，成功后的下次时间按该源自己的间隔计算。

| 源 | 间隔 | 实测数据 | 说明 |
| --- | ---: | --- | --- |
| [Epoch AI](https://epoch.ai/benchmarks) | 24h | 3 个数据集，3,324 条 | ECI、模型×benchmark、EDI |
| [OpenCompass 司南](https://rank.opencompass.org.cn/leaderboard/llm) | 12h | 4 个数据集，222 条 | 总榜、Agent、能力表、更新历史 |
| [SuperCLUE](https://www.superclueai.com/) | 24h | 2 个数据集，42 条 | 中文通用榜 + 单题成本 |
| [LiveBench 2.0](https://livebench.ai/) | 24h | 4 个数据集，130 条 | 分数、成本、耗时、release |
| [Artificial Analysis](https://artificialanalysis.ai/leaderboards/models) | **1h** | **9 个数据集，1,971 条** | LLM、provider、release、image、video、STT、TTS、chatbot、coding agent；**走代理** |
| [LMArena](https://lmarena.ai/leaderboard) | 12h | 32,445 条 | HF 官方 `leaderboard-dataset`，26 个 board 合并为一张长表 |
| [SWE-bench](https://www.swebench.com/) | 24h | 323 条 | Multilingual / Verified / Lite / Test / Multimodal |
| [Aider Polyglot](https://aider.chat/docs/leaderboards/) | 24h | 68 条 | 编程能力 + 成本 |
| [LiveCodeBench](https://livecodebench.github.io/leaderboard.html) | 24h | 28 条 | 按模型聚合 generation 分数 |
| [ARC Prize](https://arcprize.org/leaderboard) | 24h | 126 条 | ARC-AGI-1/2/3、成本与 effort |

当前：**10/10 个源、27/27 个数据集、38,679 条记录**。SQLite 约 56 MB，原始文件约 4.6 MB（全部 raw 已 gzip）。

### 代理

- 只有 `SourceSpec.proxy=True` 的源使用代理；当前是 Artificial Analysis。
- 默认 `PROXY=http://127.0.0.1:7890`，可用 `make crawl PROXY=...` 覆盖。
- 直连源不会因为代理配置而绕路；`make crawl PROXY= ...` 可完全禁用代理。

## 数据组织

`data/evals.db`：

- `records(dataset, record_key, payload, content_hash, first_seen, last_seen, last_changed, active)`
  - 当前值；未变化只更新 `last_seen`；下榜标记 `active=0`。
- `changes(id, run_id, dataset, record_key, observed_at, change, payload)`
  - 每次 `insert/update/remove` 的完整快照；可按时间回放。
  - 时点查询使用窗口函数，取每个 key 在目标时间之前最后一次非 `remove` 的变更。
- `runs` / `dataset_runs`
  - 每次运行、每个数据集的记录数、增删改、耗时、错误。
- `source_state(source, interval, last_attempt_at, last_success_at, next_due_at, last_error, records)`
  - 每个榜单独立的更新计划与健康状态。
- `raw_files(run_id, source, dataset, sha256, path, url, size, first_seen)`
  - 原始文件的 SHA-256 索引；同一内容只落盘一次。

原始文件：

```
data/raw/artificialanalysis/<sha16>-<filename>.html.gz
data/raw/lmarena/<sha16>-<board>.parquet.gz
data/raw/swebench/<sha16>-leaderboard.html.gz
...
```

同一 URL 内容不变不会新增文件；AA 每 1 小时抓一次，因此会保留更密的原始快照。所有原始结果（HTML/CSV/JSON/XLSX/parquet）统一存为 `.gz` 内容寻址文件，压缩后仍可无损回放。LMArena 通过官方 HF parquet 读取 26 个 `latest` board，避免被网页 Cloudflare 拦截。

### 按时点检索

```bash
sqlite3 data/evals.db "
WITH ranked AS (
  SELECT record_key, payload, observed_at, change,
         ROW_NUMBER() OVER (PARTITION BY record_key ORDER BY id DESC) rn
  FROM changes
  WHERE dataset='lmarena_leaderboards'
    AND observed_at <= '2026-12-01T00:00:00+00:00'
)
SELECT record_key, json_extract(payload,'$.rating'), observed_at
FROM ranked WHERE rn=1 AND change!='remove'
ORDER BY json_extract(payload,'$.rating') DESC LIMIT 10;"
```

看板的 Leaderboard 也有“截止时点”，直接调用同一逻辑。

## 终端输出

- `loguru` 输出到 stderr，格式：`时间 | 级别 | 消息`。
- 新增/变化/删除逐条打印，例如：

```
2026-12-03 20:36:57 | INFO | + epoch_models / Gemini 4 Neon │ Model=Gemini 4 Neon · eci=171.58
2026-12-03 20:36:57 | INFO | ~ lmarena_leaderboards / text/overall/GPT-6 │ rating: 1500 -> 1502
2026-12-03 22:12:27 | INFO | source Artificial Analysis | ok | 9/9 datasets | 1,971 records | +0 new | ~0 changed | -0 removed | 5.8s
```

- 每个源整体完成后再输出一行 `source ...`，汇总该源下的全部数据集、记录、增删改、耗时和错误。
- `make daemon` / `make start` 使用静默模式：每个源只输出这一行，不打印逐条记录、重试细节或进度条；全局再输出一行汇总。手动 `make crawl` 仍保留逐条明细。

- 首轮数据量大，默认每个数据集最多打印 80 条新增，之后打印 `… N more inserts`；更新和删除不截断。
- `--log-limit 0` 打印全部新增。
- 源失败会打印异常堆栈；单个源失败不会中断其他源。

## 使用

```bash
make install

make crawl                 # 所有源抓一次（忽略 due 时间）
make crawl SOURCE=aider    # 只抓一个源
make due                   # 只抓已到期的源

make daemon                # 前台调度器，按每个源的间隔休眠
make start                 # 后台运行；日志 data/crawler.log
make status / logs / stop

make dashboard             # Bun 看板 :8501
make stats                 # 覆盖率、源新鲜度、原始归档大小
make datasets              # 源、间隔、数据集
make export                # JSONL/CSV + datasets.json
```

`make check` 会执行 Python 格式、`ty`、pytest，以及 Bun 的 `tsc`/Prettier。

## 看板

- **Overview**：KPI（最近运行、覆盖数据集、缺失数）、每次运行变化、数据覆盖/错误/最近抓取、每个源的下次到期时间。
- **Leaderboard**：任意数据集；按“截止时点”读取历史快照；搜索、Top N、指标 X/Y、Pareto、排序、CSV。
- **Timeline**：多选模型/记录 + 指标，画同一数据集内的横向/纵向时序对比。
- 左侧按**源头**选择，数据集下拉只显示该源下的数据集；Overview 的覆盖表也按源展示。
- **Trends**：单条记录的 `changes` 历史。
- **Runs**：每个数据集每次抓取的新增/变化/删除/耗时/错误。
- 源状态表：每个源的数据集数、记录数、压缩 raw 文件数/大小、更新间隔、下次到期、代理与错误。
- API：`/api/summary`、`/api/records?at=...`、`/api/history`、`/api/timeline?dataset=&keys=`、`/api/runs`。

## 结构

```
src/evalcrawler/
  config.py          pydantic Settings / proxy / log limit
  models.py          SourceSpec, DatasetSpec, SourceState, SourceReport
  fetch.py           httpx + tenacity
  parsers.py         CSV / JSON / XLSX / parsel
  rsc.py             Artificial Analysis Next.js payload
  raw.py             content-addressed raw archive
  store.py           SQLite, source_state, as-of history, manifest
  crawl.py           per-source scheduler + source summaries
  cli.py             click commands + loguru setup
  collectors/
    base.py          Collector/DatasetBatch helper
    epoch.py         opencompass.py    superclue.py
    livebench.py     artificialanalysis.py
    lmarena.py       swebench.py       aider.py
    livecodebench.py arcprize.py

web/src/
  app.ts             UI orchestration and events
  types.ts           manifest/API types
  data.ts            formatting, flattening, column inference
  charts.ts          ECharts instances/theme
  server.ts          Bun SQLite API
```

## 工程实现

- **httpx**：共享 Client、连接池、240s 超时。
- **tenacity**：传输错误、408/425/429/5xx 指数退避 + 抖动；默认 4 次重试。
- **pydantic**：Settings、DatasetSpec、SourceSpec、DatasetBatch、SourceState、RunReport。
- **gzip**：所有 raw 结果统一压缩，按原始内容的 SHA-256 内容寻址。
- **parsel**：Aider/SWE-bench HTML、Artificial Analysis Next.js flight payload。
- **pyarrow**：LMArena 官方 parquet。
- **openpyxl**：SuperCLUE XLSX。
- **loguru**：手动抓取的逐条变更；daemon 模式下仅源级汇总。
- **sqlite3**：增量写入、时点查询、source_state 调度。

## 限制

- Artificial Analysis 通过网页 server-rendered Next.js 数据提取；站点改版会失败，但不会删除已有记录。
- LMArena 使用 Hugging Face 官方数据集；如果 HF 的 `latest` parquet 命名变化，会由 manifest 自动发现，不会写死 board 列表。
- SWE-bench 页面内嵌 JSON 较大（约 2.4 MB），但只保留榜单字段，丢弃 `per_instance_details`。
- LiveCodeBench 当前只抓 generation split，聚合为模型级分数；原始 JSON 仍完整归档。
- ARC Prize 解析页面内的 model-card，保留每个模型的最优结果行；页面不提供统一 CSV 时以 HTML 原始快照为准。
- 代理只对标记源生效；如果本机代理不可用，AA 会失败并在 `make stats` / 看板中显示。
