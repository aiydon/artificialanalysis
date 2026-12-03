import * as echarts from "echarts";
import type { EChartsType } from "echarts";

type Tab = "leaderboard" | "timeline" | "trends" | "runs";

interface DatasetMeta {
  dataset: string;
  source?: string;
  group: string;
  label: string;
  primary: boolean;
  dashboard: boolean;
  count: number;
  last_changed: string | null;
  last_run_at?: string | null;
  last_status?: string | null;
  last_error?: string | null;
}

interface Totals {
  sources_ok?: number;
  datasets_ok?: number;
  records?: number;
  inserted?: number;
  updated?: number;
  unchanged?: number;
  removed?: number;
}

interface Run {
  id: number;
  started_at: string;
  finished_at: string | null;
  status: string;
  totals: Totals | null;
}

interface SourceMeta {
  id: string;
  label: string;
  group: string;
  homepage: string;
  cadence: string;
  interval?: number;
  proxy?: boolean;
  last_attempt_at?: string | null;
  last_success_at?: string | null;
  next_due_at?: string | null;
  last_error?: string | null;
}

interface Coverage {
  total: number;
  with_data: number;
  missing: string[];
  errored: Array<{ dataset: string; error?: string | null }>;
}

interface Summary {
  generated_at: string | null;
  last_run: Run | null;
  runs: Run[];
  sources: SourceMeta[];
  datasets: DatasetMeta[];
  active: number;
  coverage?: Coverage;
}

interface RecordRow {
  key: string;
  payload: Record<string, unknown>;
  first_seen: string;
  last_seen: string;
  last_changed: string;
}

interface RecordsResponse {
  dataset: string;
  as_of?: string | null;
  records: RecordRow[];
}

interface Change {
  observed_at: string;
  change: string;
  payload: Record<string, unknown>;
}

interface HistoryResponse {
  dataset: string;
  key: string;
  changes: Change[];
}

interface DatasetRun {
  run_id: number;
  started_at: string;
  status: string;
  records: number;
  inserted: number;
  updated: number;
  unchanged: number;
  removed: number;
  duration_ms: number;
  error: string | null;
}

interface RunsResponse {
  dataset: string;
  runs: DatasetRun[];
}

interface TimelineChange {
  key: string;
  observed_at: string;
  change: string;
  payload: Record<string, unknown>;
}

interface TimelineResponse {
  dataset: string;
  changes: TimelineChange[];
}

type FlatRow = Record<string, unknown> & { _key: string; _last_changed: string };

const Y_PRIORITY = [
  "intelligenceIndex",
  "eci",
  "Average",
  "overall",
  "rating",
  "pass@1",
  "resolved",
  "percent_correct",
  "score",
  "long_agentic",
  "reasoning",
  "coding",
  "browser",
  "data_analysis",
  "research",
  "design",
  "performance",
  "edi",
  "score",
  "value",
];
const X_PRIORITY = [
  "apiPrice",
  "avg_cost_cny",
  "input_price_cny",
  "output_price_cny",
  "input_price_per_million",
  "output_price_per_million",
  "inferenceSpeed",
  "cost",
  "responseTokenCost",
  "thinkingTokenCost",
  "rank",
];
const NAME_PRIORITY = [
  "model",
  "Model",
  "模型名称",
  "name",
  "display_name",
  "shortName",
  "label",
  "slug",
  "key",
];
const CREATOR_PRIORITY = [
  "org",
  "Organization",
  "organization",
  "机构",
  "creator",
  "modelCreatorName",
  "creator.name",
];
interface ThemeColors {
  axis: string;
  grid: string;
  muted: string;
  fg: string;
  tooltip: string;
  palette: string[];
}

function themeColors(): ThemeColors {
  const styles = getComputedStyle(document.documentElement);
  const read = (name: string, fallback: string): string =>
    styles.getPropertyValue(name).trim() || fallback;
  return {
    axis: read("--chart-axis", "#233252"),
    grid: read("--chart-grid", "#1a253c"),
    muted: read("--muted", "#8ea0bf"),
    fg: read("--fg", "#e8eefb"),
    tooltip: read("--chart-tooltip", "#162138"),
    palette: Array.from({ length: 12 }, (_, index) => read(`--chart-${index + 1}`, "#6ea8fe")),
  };
}

const MAX_TABLE_ROWS = 200;

const state: {
  summary: Summary | null;
  group: string;
  dataset: string;
  records: RecordRow[];
  flat: FlatRow[];
  numeric: string[];
  name: string;
  creator: string;
  y: string;
  x: string;
  search: string;
  topN: number;
  logX: boolean;
  showRaw: boolean;
  tab: Tab;
  asOf: string;
  trendKey: string;
  trendMetric: string;
  timelineKeys: string[];
  timelineMetric: string;
} = {
  summary: null,
  group: "overview",
  dataset: "",
  records: [],
  flat: [],
  numeric: [],
  name: "",
  creator: "",
  y: "",
  x: "",
  search: "",
  topN: 25,
  logX: false,
  showRaw: false,
  tab: "leaderboard",
  asOf: "",
  trendKey: "",
  trendMetric: "",
  timelineKeys: [],
  timelineMetric: "",
};

const charts = new Map<string, EChartsType>();
let loadToken = 0;
let historyToken = 0;
let runsToken = 0;
let searchTimer: number | undefined;
let busyCount = 0;
let refreshing = false;
let restoredUi = false;
let autoTimer: number | undefined;

function el<T extends HTMLElement>(selector: string): T {
  const node = document.querySelector<T>(selector);
  if (!node) throw new Error(`missing element ${selector}`);
  return node;
}

function chartFor(id: string): EChartsType {
  const existing = charts.get(id);
  if (existing) return existing;
  const chart = echarts.init(el<HTMLDivElement>(`#${id}`), undefined, { renderer: "canvas" });
  charts.set(id, chart);
  return chart;
}

function resizeCharts(): void {
  for (const chart of charts.values()) chart.resize();
}

async function getJSON<T>(url: string): Promise<T> {
  const response = await fetch(url, { headers: { accept: "application/json" } });
  if (!response.ok) throw new Error(`${response.status} ${response.statusText}`);
  return (await response.json()) as T;
}

function toast(message: string, isError = false): void {
  const node = el<HTMLDivElement>("#toast");
  node.textContent = message;
  node.className = isError ? "toast error" : "toast";
  node.hidden = false;
  window.setTimeout(() => {
    node.hidden = true;
  }, 4500);
}

function toNumber(value: unknown): number {
  if (typeof value === "number") return Number.isFinite(value) ? value : Number.NaN;
  if (typeof value === "string" && value.trim() !== "") return Number(value);
  return Number.NaN;
}

function formatValue(value: unknown): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "number") {
    if (!Number.isFinite(value)) return "";
    return value.toLocaleString(undefined, { maximumFractionDigits: 3 });
  }
  if (typeof value === "boolean") return value ? "✓" : "";
  if (Array.isArray(value)) return JSON.stringify(value);
  return String(value);
}

function formatInterval(seconds: number | undefined): string {
  if (!seconds) return "—";
  if (seconds % 86400 === 0) return `${seconds / 86400}d`;
  if (seconds % 3600 === 0) return `${seconds / 3600}h`;
  return `${Math.round(seconds / 60)}m`;
}

function formatTime(value: unknown): string {
  if (typeof value !== "string" || !value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(undefined, {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function escapeHtml(value: unknown): string {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function flatten(
  value: Record<string, unknown>,
  prefix = "",
  out: Record<string, unknown> = {},
): Record<string, unknown> {
  for (const [key, item] of Object.entries(value)) {
    const name = prefix ? `${prefix}.${key}` : key;
    if (item !== null && typeof item === "object" && !Array.isArray(item)) {
      flatten(item as Record<string, unknown>, name, out);
    } else {
      out[name] = item;
    }
  }
  return out;
}

function scalarColumns(rows: Array<Record<string, unknown>>): string[] {
  const columns = new Set<string>();
  for (const row of rows) {
    for (const [key, value] of Object.entries(row)) {
      if (key.startsWith("_")) continue;
      if (value === null || typeof value !== "object" || Array.isArray(value)) columns.add(key);
    }
  }
  return [...columns];
}

function numericColumns(rows: Array<Record<string, unknown>>): string[] {
  const columns = new Set<string>();
  for (const row of rows) {
    for (const [key, value] of Object.entries(row)) {
      if (key.startsWith("_") || key === "id" || key === "slug") continue;
      if (typeof value === "number" && Number.isFinite(value)) columns.add(key);
    }
  }
  return [...columns];
}

function pick(columns: string[], preferred: string[]): string {
  for (const name of preferred) {
    if (columns.includes(name)) return name;
  }
  return columns[0] ?? "";
}

function visibleDatasets(): DatasetMeta[] {
  return (state.summary?.datasets ?? []).filter((item) => item.dashboard || state.showRaw);
}

function renderKpis(): void {
  const summary = state.summary;
  if (!summary) return;
  const run = summary.last_run;
  const totals = run?.totals ?? {};
  const coverage = summary.coverage;
  const cards: Array<[string, string, string]> = [
    ["Last run", formatTime(run?.finished_at ?? run?.started_at), run?.status ?? "—"],
    [
      "Active records",
      summary.active.toLocaleString(),
      `${summary.sources?.length ?? 0} sources · ${visibleDatasets().length} visible / ${coverage?.total ?? visibleDatasets().length} datasets`,
    ],
    [
      "New / changed",
      `+${(totals.inserted ?? 0).toLocaleString()} / ~${(totals.updated ?? 0).toLocaleString()}`,
      `${(totals.removed ?? 0).toLocaleString()} removed`,
    ],
    [
      "Data coverage",
      coverage ? `${coverage.with_data}/${coverage.total}` : `${visibleDatasets().length}`,
      coverage?.missing.length ? `${coverage.missing.length} missing` : "all datasets present",
    ],
  ];
  const box = el<HTMLElement>("#kpis");
  box.replaceChildren();
  for (const [label, value, hint] of cards) {
    const card = document.createElement("div");
    card.className = "kpi";
    const caption = document.createElement("span");
    caption.textContent = label;
    const strong = document.createElement("strong");
    strong.textContent = value;
    const small = document.createElement("small");
    small.textContent = hint;
    card.append(caption, strong, small);
    box.append(card);
  }

  const badge = el<HTMLElement>("#run-badge");
  const status = run?.status ?? "unknown";
  badge.className = `badge ${status}`;
  badge.textContent = `${status} · ${formatTime(run?.finished_at)}`;
  el<HTMLElement>("#db-state").textContent = summary.generated_at
    ? `只读 SQLite · 更新于 ${formatTime(summary.generated_at)}`
    : "只读 SQLite";
}

interface TableState {
  columns: string[];
  rows: Array<Record<string, unknown>>;
  limit: number;
  sort: { column: string; direction: 1 | -1 } | null;
}

const tableStates = new WeakMap<HTMLElement, TableState>();

function compareCells(left: unknown, right: unknown): number {
  if (left === right) return 0;
  if (left === null || left === undefined) return 1;
  if (right === null || right === undefined) return -1;
  if (typeof left === "number" && typeof right === "number") return left - right;
  return String(left).localeCompare(String(right), undefined, { numeric: true });
}

function drawTable(container: HTMLElement, tableState: TableState): void {
  container.replaceChildren();
  if (!tableState.rows.length) {
    const empty = document.createElement("div");
    empty.className = "empty";
    empty.textContent = "没有数据";
    container.append(empty);
    return;
  }
  const rows = tableState.sort
    ? [...tableState.rows].sort(
        (left, right) =>
          compareCells(left[tableState.sort!.column], right[tableState.sort!.column]) *
          tableState.sort!.direction,
      )
    : tableState.rows;

  const element = document.createElement("table");
  const head = document.createElement("thead");
  const headRow = document.createElement("tr");
  for (const column of tableState.columns) {
    const cell = document.createElement("th");
    cell.className = "sortable";
    cell.textContent = column;
    cell.title = "点击排序";
    if (tableState.sort?.column === column) {
      const mark = document.createElement("span");
      mark.className = "sort-mark";
      mark.textContent = tableState.sort.direction === 1 ? "▲" : "▼";
      cell.append(mark);
    }
    cell.addEventListener("click", () => {
      tableState.sort =
        tableState.sort?.column === column
          ? { column, direction: tableState.sort.direction === 1 ? -1 : 1 }
          : { column, direction: 1 };
      drawTable(container, tableState);
    });
    headRow.append(cell);
  }
  head.append(headRow);

  const body = document.createElement("tbody");
  for (const row of rows.slice(0, tableState.limit)) {
    const tr = document.createElement("tr");
    for (const column of tableState.columns) {
      const td = document.createElement("td");
      const value = row[column];
      td.textContent = formatValue(value);
      if (typeof value === "number") td.className = "num";
      tr.append(td);
    }
    body.append(tr);
  }
  element.append(head, body);
  container.append(element);
}

function table(
  container: HTMLElement,
  columns: string[],
  rows: Array<Record<string, unknown>>,
  limit = MAX_TABLE_ROWS,
): void {
  const previous = tableStates.get(container);
  const tableState: TableState =
    previous && previous.columns.join("\u0000") === columns.join("\u0000")
      ? { ...previous, rows, limit }
      : { columns, rows, limit, sort: null };
  tableStates.set(container, tableState);
  drawTable(container, tableState);
}

function renderOverview(): void {
  const summary = state.summary;
  if (!summary) return;
  const colors = themeColors();

  const runs = summary.runs;
  const runChart = chartFor("runs-chart");
  runChart.setOption(
    {
      backgroundColor: "transparent",
      grid: { left: 48, right: 20, top: 20, bottom: 36 },
      tooltip: {
        trigger: "axis",
        backgroundColor: colors.tooltip,
        borderColor: colors.axis,
        textStyle: { color: colors.fg },
      },
      legend: {
        bottom: 0,
        textStyle: { color: colors.muted },
        icon: "roundRect",
      },
      xAxis: {
        type: "category",
        data: runs.map((run) => `#${run.id}`),
        axisLine: { lineStyle: { color: colors.axis } },
        axisLabel: { color: colors.muted },
      },
      yAxis: {
        type: "value",
        axisLabel: { color: colors.muted },
        splitLine: { lineStyle: { color: colors.grid } },
      },
      series: [
        {
          name: "inserted",
          type: "line",
          smooth: true,
          showSymbol: runs.length <= 2,
          data: runs.map((run) => run.totals?.inserted ?? 0),
          lineStyle: { width: 2, color: colors.palette[0] },
          itemStyle: { color: colors.palette[0] },
          areaStyle: { opacity: 0.08 },
        },
        {
          name: "updated",
          type: "line",
          smooth: true,
          showSymbol: runs.length <= 2,
          data: runs.map((run) => run.totals?.updated ?? 0),
          lineStyle: { width: 2, color: colors.palette[1] },
          itemStyle: { color: colors.palette[1] },
        },
        {
          name: "removed",
          type: "line",
          smooth: true,
          showSymbol: runs.length <= 2,
          data: runs.map((run) => run.totals?.removed ?? 0),
          lineStyle: { width: 2, color: colors.palette[3] },
          itemStyle: { color: colors.palette[3] },
        },
      ],
    },
    true,
  );

  const container = el<HTMLElement>("#datasets-table");
  container.replaceChildren();
  const datasets = [...visibleDatasets()].sort((a, b) =>
    `${a.group}/${a.dataset}`.localeCompare(`${b.group}/${b.dataset}`),
  );
  if (!datasets.length) {
    const empty = document.createElement("div");
    empty.className = "empty";
    empty.textContent = "还没有数据，先运行 make once";
    container.append(empty);
    return;
  }
  const element = document.createElement("table");
  const head = document.createElement("thead");
  head.innerHTML =
    "<tr><th>group</th><th>dataset</th><th>label</th><th>records</th><th>status</th><th>last changed</th><th>last run</th></tr>";
  const body = document.createElement("tbody");
  for (const dataset of datasets) {
    const tr = document.createElement("tr");
    const group = document.createElement("td");
    group.textContent = dataset.group;
    const name = document.createElement("td");
    const button = document.createElement("button");
    button.className = "link";
    button.textContent = dataset.dataset;
    button.dataset.dataset = dataset.dataset;
    button.dataset.group = dataset.group;
    name.append(button);
    const label = document.createElement("td");
    label.textContent = dataset.label;
    const count = document.createElement("td");
    count.className = "num";
    count.textContent = dataset.count.toLocaleString();
    const statusCell = document.createElement("td");
    const status = dataset.count > 0 ? "ok" : "missing";
    statusCell.textContent = dataset.last_error
      ? `${dataset.last_status ?? "error"}: ${dataset.last_error}`.slice(0, 80)
      : status;
    if (dataset.last_error) statusCell.title = dataset.last_error;
    const changed = document.createElement("td");
    changed.textContent = formatTime(dataset.last_changed);
    const lastRun = document.createElement("td");
    lastRun.textContent = formatTime(dataset.last_run_at);
    tr.append(group, name, label, count, statusCell, changed, lastRun);
    body.append(tr);
  }
  element.append(head, body);
  container.append(element);

  const sourceBox = el<HTMLElement>("#sources-table");
  sourceBox.replaceChildren();
  const sources = summary.sources ?? [];
  if (!sources.length) {
    const empty = document.createElement("div");
    empty.className = "empty";
    empty.textContent = "还没有源状态，先运行 make crawl";
    sourceBox.append(empty);
    return;
  }
  const sourceTable = document.createElement("table");
  sourceTable.innerHTML =
    "<thead><tr><th>source</th><th>group</th><th>interval</th><th>last success</th><th>next due</th><th>proxy</th><th>error</th></tr></thead>";
  const sourceBody = document.createElement("tbody");
  for (const source of sources) {
    const row = document.createElement("tr");
    const values = [
      source.label,
      source.group,
      formatInterval(source.interval),
      formatTime(source.last_success_at),
      formatTime(source.next_due_at),
      source.proxy ? "yes" : "no",
      source.last_error ? source.last_error.slice(0, 80) : "",
    ];
    for (const value of values) {
      const cell = document.createElement("td");
      cell.textContent = value;
      row.append(cell);
    }
    sourceBody.append(row);
  }
  sourceTable.append(sourceBody);
  sourceBox.append(sourceTable);
}

function fillGroupSelect(): void {
  const select = el<HTMLSelectElement>("#group");
  const groups = [...new Set(visibleDatasets().map((item) => item.group))];
  select.replaceChildren();
  const overview = document.createElement("option");
  overview.value = "overview";
  overview.textContent = "overview";
  select.append(overview);
  for (const group of groups) {
    const option = document.createElement("option");
    option.value = group;
    option.textContent = group;
    select.append(option);
  }
  if (!groups.includes(state.group)) state.group = "overview";
  select.value = state.group;
}

function datasetOptions(): DatasetMeta[] {
  return visibleDatasets().filter((item) => item.group === state.group);
}

function fillDatasetSelect(): void {
  const select = el<HTMLSelectElement>("#dataset");
  const items = datasetOptions();
  select.replaceChildren();
  for (const item of items) {
    const option = document.createElement("option");
    option.value = item.dataset;
    option.textContent = `${item.dataset} · ${item.label} (${item.count.toLocaleString()})`;
    select.append(option);
  }
  const selected =
    items.find((item) => item.dataset === state.dataset) ??
    items.find((item) => item.primary) ??
    items[0];
  if (!selected) {
    state.dataset = "";
    select.disabled = true;
    return;
  }
  state.dataset = selected.dataset;
  select.value = selected.dataset;
  select.disabled = false;
}

function fillMetricSelects(preserve: boolean): void {
  const previousY = state.y;
  const ySelect = el<HTMLSelectElement>("#metric-y");
  ySelect.replaceChildren();
  for (const metric of state.numeric) {
    const option = document.createElement("option");
    option.value = metric;
    option.textContent = metric;
    ySelect.append(option);
  }
  state.y =
    preserve && state.numeric.includes(previousY) ? previousY : pick(state.numeric, Y_PRIORITY);
  ySelect.value = state.y;
  refreshXOptions(preserve);
}

function refreshXOptions(preserve = false): void {
  const previousX = state.x;
  const xSelect = el<HTMLSelectElement>("#metric-x");
  const options = state.numeric.filter((metric) => metric !== state.y);
  xSelect.replaceChildren();
  for (const metric of options) {
    const option = document.createElement("option");
    option.value = metric;
    option.textContent = metric;
    xSelect.append(option);
  }
  state.x = preserve && options.includes(previousX) ? previousX : pick(options, X_PRIORITY);
  xSelect.value = state.x;
}

function filteredRows(): FlatRow[] {
  const query = state.search.trim().toLowerCase();
  if (!query) return state.flat;
  return state.flat.filter((row) =>
    [state.name, state.creator, "_key"]
      .map((column) => String(row[column] ?? ""))
      .some((value) => value.toLowerCase().includes(query)),
  );
}

function renderBar(rows: FlatRow[]): void {
  const chart = chartFor("bar-chart");
  const colors = themeColors();
  const points = rows
    .map((row) => ({ row, value: toNumber(row[state.y]) }))
    .filter((point) => Number.isFinite(point.value))
    .sort((a, b) => b.value - a.value)
    .slice(0, state.topN)
    .reverse();
  if (!points.length) {
    chart.clear();
    return;
  }
  chart.setOption(
    {
      backgroundColor: "transparent",
      grid: { left: 170, right: 30, top: 10, bottom: 24 },
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow" },
        backgroundColor: colors.tooltip,
        borderColor: colors.axis,
        textStyle: { color: colors.fg },
        formatter: (params: unknown) => {
          const items = params as Array<{ dataIndex: number }>;
          const point = points[items[0]?.dataIndex ?? 0];
          if (!point) return "";
          const name = String(point.row[state.name] ?? point.row._key);
          return `<b>${escapeHtml(name)}</b><br/>${escapeHtml(state.y)}: ${formatValue(
            point.value,
          )}`;
        },
      },
      xAxis: {
        type: "value",
        axisLine: { lineStyle: { color: colors.axis } },
        axisLabel: { color: colors.muted },
        splitLine: { lineStyle: { color: colors.grid } },
      },
      yAxis: {
        type: "category",
        data: points.map((point) => String(point.row[state.name] ?? point.row._key)),
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: colors.fg, width: 160, overflow: "truncate" },
      },
      series: [
        {
          type: "bar",
          data: points.map((point) => point.value),
          barMaxWidth: 18,
          itemStyle: {
            borderRadius: [0, 6, 6, 0],
            color: colors.palette[0],
          },
        },
      ],
    },
    true,
  );
}

function renderScatter(rows: FlatRow[]): void {
  const chart = chartFor("scatter-chart");
  const colors = themeColors();
  const points = rows
    .map((row) => ({
      row,
      x: toNumber(row[state.x]),
      y: toNumber(row[state.y]),
      creator: state.creator ? String(row[state.creator] ?? "—") : "—",
    }))
    .filter((point) => Number.isFinite(point.x) && Number.isFinite(point.y))
    .filter((point) => !state.logX || point.x > 0);

  if (!points.length) {
    chart.clear();
    return;
  }

  const creatorCounts = new Map<string, number>();
  for (const point of points) {
    creatorCounts.set(point.creator, (creatorCounts.get(point.creator) ?? 0) + 1);
  }
  const topCreators = [...creatorCounts.entries()]
    .sort((a, b) => b[1] - a[1])
    .slice(0, 12)
    .map(([name]) => name);
  const seriesNames = new Set(topCreators);
  const grouped = new Map<string, typeof points>();
  for (const point of points) {
    const key = seriesNames.has(point.creator) ? point.creator : "其他";
    const bucket = grouped.get(key) ?? [];
    bucket.push(point);
    grouped.set(key, bucket);
  }

  chart.setOption(
    {
      backgroundColor: "transparent",
      grid: { left: 54, right: 18, top: 24, bottom: 56 },
      legend: {
        type: "scroll",
        bottom: 0,
        textStyle: { color: colors.muted },
        pageTextStyle: { color: colors.muted },
      },
      tooltip: {
        trigger: "item",
        backgroundColor: colors.tooltip,
        borderColor: colors.axis,
        textStyle: { color: colors.fg },
        formatter: (params: unknown) => {
          const item = params as {
            data?: { value?: [number, number]; name?: string; key?: string; creator?: string };
          };
          const data = item.data;
          if (!data?.value) return "";
          return [
            `<b>${escapeHtml(data.name)}</b>`,
            `${escapeHtml(data.creator)}`,
            `${escapeHtml(state.x)}: ${formatValue(data.value[0])}`,
            `${escapeHtml(state.y)}: ${formatValue(data.value[1])}`,
            `<span style="color:${colors.muted}">${escapeHtml(data.key)}</span>`,
          ].join("<br/>");
        },
      },
      xAxis: {
        type: state.logX ? "log" : "value",
        name: state.x,
        nameTextStyle: { color: colors.muted, fontSize: 10 },
        axisLine: { lineStyle: { color: colors.axis } },
        axisLabel: { color: colors.muted },
        splitLine: { lineStyle: { color: colors.grid } },
      },
      yAxis: {
        type: "value",
        name: state.y,
        nameTextStyle: { color: colors.muted, fontSize: 10 },
        axisLine: { lineStyle: { color: colors.axis } },
        axisLabel: { color: colors.muted },
        splitLine: { lineStyle: { color: colors.grid } },
        scale: true,
      },
      series: [...grouped.entries()].map(([name, group], index) => ({
        name,
        type: "scatter",
        symbolSize: name === "其他" ? 6 : 9,
        itemStyle: { color: colors.palette[index % colors.palette.length], opacity: 0.85 },
        emphasis: { focus: "series" },
        data: group.map((point) => ({
          value: [point.x, point.y],
          name: String(point.row[state.name] ?? point.row._key),
          key: point.row._key,
          creator: point.creator,
        })),
      })),
    },
    true,
  );
}

function tableColumns(): string[] {
  const scalar = scalarColumns(state.flat);
  const preferred = [state.name, "_key", state.creator, state.y, state.x].filter(
    (column) => column && (column === "_key" || scalar.includes(column)),
  );
  const rest = scalar.filter((column) => !preferred.includes(column));
  return [...new Set([...preferred, ...rest])].slice(0, 18);
}

function renderLeaderboard(): void {
  const rows = filteredRows();
  el<HTMLElement>("#row-count").textContent =
    `${rows.length} / ${state.flat.length} 行 · 表格最多显示 ${MAX_TABLE_ROWS} 行`;
  renderBar(rows);
  renderScatter(rows);
  if (!state.numeric.length) {
    table(el<HTMLElement>("#records-table"), scalarColumns(state.flat).slice(0, 12), rows);
    return;
  }
  table(el<HTMLElement>("#records-table"), tableColumns(), rows);
}

function downloadCsv(): void {
  const rows = filteredRows();
  const columns = [...new Set(rows.flatMap((row) => Object.keys(row)))];
  const escape = (value: unknown): string => {
    const text =
      value === null || value === undefined
        ? ""
        : typeof value === "object"
          ? JSON.stringify(value)
          : String(value);
    return `"${text.replaceAll('"', '""')}"`;
  };
  const lines = [
    columns.map((column) => `"${column.replaceAll('"', '""')}"`).join(","),
    ...rows.map((row) => columns.map((column) => escape(row[column])).join(",")),
  ];
  const blob = new Blob([`\uFEFF${lines.join("\n")}`], {
    type: "text/csv;charset=utf-8",
  });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = `${state.dataset || "dataset"}.csv`;
  link.click();
  URL.revokeObjectURL(link.href);
}

async function loadDataset(dataset: string, force = false, resetView = true): Promise<void> {
  if (!dataset) return;
  const token = ++loadToken;
  setBusy(true);
  try {
    const at = state.asOf ? `&at=${encodeURIComponent(state.asOf)}` : "";
    const data = await getJSON<RecordsResponse>(
      `/api/records?dataset=${encodeURIComponent(dataset)}${force ? "&refresh=1" : ""}${at}`,
    );
    if (token !== loadToken) return;
    state.records = data.records;
    state.flat = data.records.map((record) => ({
      ...flatten(record.payload),
      _key: record.key,
      _last_changed: record.last_changed,
    }));
    state.numeric = numericColumns(state.flat);
    const columns = scalarColumns(state.flat);
    state.name = pick(columns, NAME_PRIORITY) || "_key";
    state.creator = pick(columns, CREATOR_PRIORITY) || "";
    if (resetView) {
      state.trendKey = "";
      state.search = "";
      el<HTMLInputElement>("#search").value = "";
    }

    const meta = state.summary?.datasets.find((item) => item.dataset === dataset);
    el<HTMLElement>("#title").textContent = meta?.label ?? dataset;
    el<HTMLElement>("#subtitle").textContent =
      `${dataset} · ${state.flat.length.toLocaleString()} 条记录` +
      (data.as_of ? ` · 截至 ${formatTime(data.as_of)}` : "");
    fillMetricSelects(!resetView);
    fillTimelineSelects(resetView);
    renderLeaderboard();
    if (state.tab === "timeline") await loadTimeline();
    if (state.tab === "trends") await loadTrend();
    if (state.tab === "runs") await loadRuns();
  } catch (error) {
    toast(`读取 ${dataset} 失败: ${error instanceof Error ? error.message : error}`, true);
  } finally {
    setBusy(false);
  }
}

function fillTimelineSelects(reset = false): void {
  const metricSelect = el<HTMLSelectElement>("#timeline-metric");
  metricSelect.replaceChildren();
  for (const metric of state.numeric) {
    const option = document.createElement("option");
    option.value = metric;
    option.textContent = metric;
    metricSelect.append(option);
  }
  if (!state.numeric.length) {
    state.timelineMetric = "";
    metricSelect.disabled = true;
    el<HTMLSelectElement>("#timeline-keys").replaceChildren();
    return;
  }
  metricSelect.disabled = false;
  if (!state.numeric.includes(state.timelineMetric)) {
    state.timelineMetric = pick(state.numeric, Y_PRIORITY);
  }
  metricSelect.value = state.timelineMetric;

  const score = (row: FlatRow): number => {
    const value = toNumber(row[state.timelineMetric]);
    return Number.isFinite(value) ? value : Number.NEGATIVE_INFINITY;
  };
  const ranked = [...state.flat].sort(
    (a, b) => score(b) - score(a) || String(a[state.name]).localeCompare(String(b[state.name])),
  );
  const available = new Set(ranked.map((row) => row._key));
  if (reset) state.timelineKeys = [];
  state.timelineKeys = state.timelineKeys.filter((key) => available.has(key));
  if (!state.timelineKeys.length) {
    state.timelineKeys = ranked.slice(0, 8).map((row) => row._key);
  }
  const keySelect = el<HTMLSelectElement>("#timeline-keys");
  keySelect.replaceChildren();
  const shown = new Set(state.timelineKeys);
  for (const row of ranked.slice(0, 40)) {
    const option = document.createElement("option");
    option.value = row._key;
    option.textContent = `${String(row[state.name] ?? row._key)} · ${row._key}`;
    option.selected = shown.has(row._key);
    keySelect.append(option);
  }
  for (const row of ranked) {
    if (
      shown.has(row._key) &&
      ![...keySelect.options].some((option) => option.value === row._key)
    ) {
      const option = document.createElement("option");
      option.value = row._key;
      option.textContent = `${String(row[state.name] ?? row._key)} · ${row._key}`;
      option.selected = true;
      keySelect.append(option);
    }
  }
}

async function loadTimeline(): Promise<void> {
  if (!state.dataset || !state.timelineKeys.length || !state.timelineMetric) return;
  const chart = chartFor("timeline-chart");
  const colors = themeColors();
  try {
    const data = await getJSON<TimelineResponse>(
      `/api/timeline?dataset=${encodeURIComponent(state.dataset)}&keys=${encodeURIComponent(
        state.timelineKeys.join(","),
      )}`,
    );
    const grouped = new Map<string, Array<[string, number]>>();
    for (const change of data.changes) {
      if (change.change === "remove") continue;
      const flat = flatten(change.payload);
      const value = toNumber(flat[state.timelineMetric]);
      if (!Number.isFinite(value)) continue;
      const bucket = grouped.get(change.key) ?? [];
      bucket.push([change.observed_at, value]);
      grouped.set(change.key, bucket);
    }
    const entries = [...grouped.entries()].filter(([, points]) => points.length > 0);
    el<HTMLElement>("#timeline-hint").textContent =
      `${entries.length} 个记录 · ${state.timelineMetric} · ${data.changes.length} 次变化`;
    if (!entries.length) {
      chart.clear();
      return;
    }
    chart.setOption(
      {
        backgroundColor: "transparent",
        grid: { left: 62, right: 24, top: 28, bottom: 58 },
        legend: {
          type: "scroll",
          bottom: 0,
          textStyle: { color: colors.muted },
          pageTextStyle: { color: colors.muted },
        },
        tooltip: {
          trigger: "axis",
          backgroundColor: colors.tooltip,
          borderColor: colors.axis,
          textStyle: { color: colors.fg },
        },
        xAxis: {
          type: "time",
          axisLine: { lineStyle: { color: colors.axis } },
          axisLabel: { color: colors.muted },
        },
        yAxis: {
          type: "value",
          name: state.timelineMetric,
          nameTextStyle: { color: colors.muted, fontSize: 10 },
          axisLabel: { color: colors.muted },
          splitLine: { lineStyle: { color: colors.grid } },
          scale: true,
        },
        series: entries.map(([key, points], index) => ({
          name: key,
          type: "line",
          showSymbol: points.length <= 30,
          symbolSize: 5,
          connectNulls: false,
          data: points,
          lineStyle: { width: 2, color: colors.palette[index % colors.palette.length] },
          itemStyle: { color: colors.palette[index % colors.palette.length] },
        })),
      },
      true,
    );
  } catch (error) {
    toast(`读取时序失败: ${error instanceof Error ? error.message : error}`, true);
  }
}

async function loadTrend(): Promise<void> {
  if (!state.flat.length) return;
  const recordSelect = el<HTMLSelectElement>("#trend-record");
  const score = (row: FlatRow): number => {
    const value = toNumber(row[state.y]);
    return Number.isFinite(value) ? value : Number.NEGATIVE_INFINITY;
  };
  const sorted = [...state.flat].sort(
    (a, b) => score(b) - score(a) || String(a[state.name]).localeCompare(String(b[state.name])),
  );
  recordSelect.replaceChildren();
  for (const row of sorted) {
    const option = document.createElement("option");
    option.value = row._key;
    option.textContent = `${String(row[state.name] ?? row._key)} · ${row._key}`;
    recordSelect.append(option);
  }
  if (!state.trendKey || !sorted.some((row) => row._key === state.trendKey)) {
    state.trendKey = sorted[0]?._key ?? "";
  }
  recordSelect.value = state.trendKey;
  await loadHistory();
}

async function loadHistory(): Promise<void> {
  if (!state.dataset || !state.trendKey) return;
  const token = ++historyToken;
  const chart = chartFor("trend-chart");
  const colors = themeColors();
  try {
    const data = await getJSON<HistoryResponse>(
      `/api/history?dataset=${encodeURIComponent(state.dataset)}&key=${encodeURIComponent(
        state.trendKey,
      )}`,
    );
    if (token !== historyToken) return;
    const rows: Array<Record<string, unknown>> = data.changes.map((change) => ({
      ...flatten(change.payload),
      _observed_at: change.observed_at,
      _change: change.change,
    }));
    el<HTMLElement>("#trend-hint").textContent = `${rows.length} 次变化`;
    const numeric = numericColumns(rows);
    const metricSelect = el<HTMLSelectElement>("#trend-metric");
    metricSelect.replaceChildren();
    for (const metric of numeric) {
      const option = document.createElement("option");
      option.value = metric;
      option.textContent = metric;
      metricSelect.append(option);
    }
    if (!numeric.length) {
      chart.clear();
      table(el<HTMLElement>("#trend-table"), ["_observed_at", "_change"], rows);
      return;
    }
    if (!numeric.includes(state.trendMetric)) {
      state.trendMetric = pick(numeric, Y_PRIORITY);
    }
    metricSelect.value = state.trendMetric;

    const points = rows
      .map((row) => ({
        time: String(row._observed_at),
        value: toNumber(row[state.trendMetric]),
      }))
      .filter((point) => Number.isFinite(point.value));
    chart.setOption(
      {
        backgroundColor: "transparent",
        grid: { left: 58, right: 24, top: 30, bottom: 40 },
        tooltip: {
          trigger: "axis",
          backgroundColor: colors.tooltip,
          borderColor: colors.axis,
          textStyle: { color: colors.fg },
        },
        xAxis: {
          type: "time",
          axisLine: { lineStyle: { color: colors.axis } },
          axisLabel: { color: colors.muted },
          splitLine: { show: false },
        },
        yAxis: {
          type: "value",
          name: state.trendMetric,
          nameTextStyle: { color: colors.muted, fontSize: 10 },
          axisLabel: { color: colors.muted },
          splitLine: { lineStyle: { color: colors.grid } },
          scale: true,
        },
        series: [
          {
            type: "line",
            data: points.map((point) => [point.time, point.value]),
            showSymbol: true,
            symbolSize: 6,
            lineStyle: { width: 2, color: colors.palette[0] },
            itemStyle: { color: colors.palette[0] },
            areaStyle: { opacity: 0.08 },
          },
        ],
      },
      true,
    );
    table(
      el<HTMLElement>("#trend-table"),
      ["_observed_at", "_change", ...numeric.slice(0, 8)],
      rows,
    );
  } catch (error) {
    toast(`读取历史失败: ${error instanceof Error ? error.message : error}`, true);
  }
}

async function loadRuns(): Promise<void> {
  if (!state.dataset) return;
  const token = ++runsToken;
  const colors = themeColors();
  try {
    const data = await getJSON<RunsResponse>(
      `/api/runs?dataset=${encodeURIComponent(state.dataset)}`,
    );
    if (token !== runsToken) return;
    const chart = chartFor("dataset-runs-chart");
    const runs = [...data.runs].reverse();
    chart.setOption(
      {
        backgroundColor: "transparent",
        grid: { left: 44, right: 20, top: 20, bottom: 36 },
        tooltip: {
          trigger: "axis",
          backgroundColor: colors.tooltip,
          borderColor: colors.axis,
          textStyle: { color: colors.fg },
        },
        legend: { bottom: 0, textStyle: { color: colors.muted }, icon: "roundRect" },
        xAxis: {
          type: "category",
          data: runs.map((run) => `#${run.run_id}`),
          axisLine: { lineStyle: { color: colors.axis } },
          axisLabel: { color: colors.muted },
        },
        yAxis: {
          type: "value",
          axisLabel: { color: colors.muted },
          splitLine: { lineStyle: { color: colors.grid } },
        },
        series: [
          {
            name: "inserted",
            type: "line",
            smooth: true,
            showSymbol: runs.length <= 2,
            data: runs.map((run) => run.inserted),
            lineStyle: { color: colors.palette[0] },
            itemStyle: { color: colors.palette[0] },
          },
          {
            name: "updated",
            type: "line",
            smooth: true,
            showSymbol: runs.length <= 2,
            data: runs.map((run) => run.updated),
            lineStyle: { color: colors.palette[1] },
            itemStyle: { color: colors.palette[1] },
          },
          {
            name: "removed",
            type: "line",
            smooth: true,
            showSymbol: runs.length <= 2,
            data: runs.map((run) => run.removed),
            lineStyle: { color: colors.palette[3] },
            itemStyle: { color: colors.palette[3] },
          },
        ],
      },
      true,
    );
    table(
      el<HTMLElement>("#dataset-runs-table"),
      [
        "run_id",
        "started_at",
        "status",
        "records",
        "inserted",
        "updated",
        "unchanged",
        "removed",
        "duration_ms",
        "error",
      ],
      data.runs as unknown as Array<Record<string, unknown>>,
    );
  } catch (error) {
    toast(`读取运行记录失败: ${error instanceof Error ? error.message : error}`, true);
  }
}

function setTab(tab: Tab): void {
  state.tab = tab;
  for (const button of document.querySelectorAll<HTMLButtonElement>("#tabs button")) {
    button.classList.toggle("active", button.dataset.tab === tab);
  }
  el<HTMLElement>("#view-leaderboard").hidden = tab !== "leaderboard";
  el<HTMLElement>("#view-timeline").hidden = tab !== "timeline";
  el<HTMLElement>("#view-trends").hidden = tab !== "trends";
  el<HTMLElement>("#view-runs").hidden = tab !== "runs";
  if (tab === "leaderboard") renderLeaderboard();
  if (tab === "timeline") void loadTimeline();
  if (tab === "trends") void loadTrend();
  if (tab === "runs") void loadRuns();
  saveUi();
  requestAnimationFrame(resizeCharts);
}

function showOverview(): void {
  el<HTMLElement>("#tabs").hidden = true;
  el<HTMLSelectElement>("#dataset").disabled = true;
  el<HTMLElement>("#view-overview").hidden = false;
  el<HTMLElement>("#view-leaderboard").hidden = true;
  el<HTMLElement>("#view-timeline").hidden = true;
  el<HTMLElement>("#view-trends").hidden = true;
  el<HTMLElement>("#view-runs").hidden = true;
  el<HTMLElement>("#title").textContent = "AI 榜单增量归档";
  el<HTMLElement>("#subtitle").textContent =
    "Epoch · OpenCompass · SuperCLUE · LiveBench · Artificial Analysis · LMArena · Coding · ARC";
  renderOverview();
  requestAnimationFrame(resizeCharts);
}

function showDataset(): void {
  el<HTMLElement>("#tabs").hidden = false;
  el<HTMLElement>("#view-overview").hidden = true;
  setTab(state.tab);
}

function syncThemeButton(): void {
  const theme = document.documentElement.dataset.theme === "light" ? "light" : "dark";
  const button = el<HTMLButtonElement>("#theme");
  button.textContent = theme === "dark" ? "☀" : "☾";
  button.title = theme === "dark" ? "切换到浅色模式" : "切换到深色模式";
}

function setTheme(theme: "dark" | "light"): void {
  document.documentElement.dataset.theme = theme;
  try {
    localStorage.setItem("aa-theme", theme);
  } catch {
    // storage can be unavailable in private mode
  }
  syncThemeButton();
  if (!state.summary) return;
  if (state.group === "overview") renderOverview();
  else if (state.tab === "leaderboard") renderLeaderboard();
  else if (state.tab === "trends") void loadHistory();
  else void loadRuns();
  requestAnimationFrame(resizeCharts);
}

function setBusy(on: boolean): void {
  busyCount += on ? 1 : -1;
  el<HTMLElement>("#loading").hidden = busyCount <= 0;
}

function saveUi(): void {
  try {
    localStorage.setItem(
      "aa-ui",
      JSON.stringify({
        group: state.group,
        dataset: state.dataset,
        tab: state.tab,
        raw: state.showRaw,
        asOf: state.asOf,
      }),
    );
  } catch {
    // storage can be unavailable in private mode
  }
}

function restoreUi(): void {
  try {
    const saved = JSON.parse(localStorage.getItem("aa-ui") ?? "null") as {
      group?: string;
      dataset?: string;
      tab?: string;
      raw?: boolean;
      asOf?: string;
    } | null;
    if (!saved) return;
    state.showRaw = saved.raw === true;
    el<HTMLInputElement>("#raw").checked = state.showRaw;
    const match = visibleDatasets().find((item) => item.dataset === saved.dataset);
    if (match) {
      state.group = match.group;
      state.dataset = match.dataset;
    } else if (
      saved.group === "overview" ||
      visibleDatasets().some((item) => item.group === saved.group)
    ) {
      state.group = saved.group ?? "overview";
    }
    state.asOf = typeof saved.asOf === "string" ? saved.asOf : "";
    el<HTMLInputElement>("#asof").value = state.asOf
      ? new Date(state.asOf).toISOString().slice(0, 16)
      : "";
    if (
      saved.tab === "leaderboard" ||
      saved.tab === "timeline" ||
      saved.tab === "trends" ||
      saved.tab === "runs"
    ) {
      state.tab = saved.tab;
    }
  } catch {
    // ignore malformed stored state
  }
}

function startAutoRefresh(): void {
  if (autoTimer) window.clearInterval(autoTimer);
  autoTimer = window.setInterval(() => {
    if (!refreshing) void refresh(false);
  }, 60_000);
}

function stopAutoRefresh(): void {
  if (autoTimer) window.clearInterval(autoTimer);
  autoTimer = undefined;
}

async function refresh(force = true): Promise<void> {
  if (refreshing) return;
  refreshing = true;
  setBusy(true);
  el<HTMLButtonElement>("#refresh").disabled = true;
  try {
    state.summary = await getJSON<Summary>("/api/summary");
    if (!restoredUi) {
      restoreUi();
      restoredUi = true;
    }
    renderKpis();
    fillGroupSelect();
    fillDatasetSelect();
    renderOverview();
    if (state.group === "overview") {
      showOverview();
    } else {
      showDataset();
      await loadDataset(state.dataset, force, false);
    }
    saveUi();
  } catch (error) {
    toast(`刷新失败: ${error instanceof Error ? error.message : error}`, true);
  } finally {
    setBusy(false);
    refreshing = false;
    el<HTMLButtonElement>("#refresh").disabled = false;
  }
}

function bind(): void {
  el<HTMLSelectElement>("#group").addEventListener("change", (event) => {
    state.group = (event.target as HTMLSelectElement).value;
    if (state.group === "overview") {
      showOverview();
      return;
    }
    state.dataset = "";
    fillDatasetSelect();
    showDataset();
    saveUi();
    void loadDataset(state.dataset);
  });

  el<HTMLSelectElement>("#dataset").addEventListener("change", (event) => {
    state.dataset = (event.target as HTMLSelectElement).value;
    saveUi();
    void loadDataset(state.dataset);
  });

  el<HTMLElement>("#tabs").addEventListener("click", (event) => {
    const button = (event.target as HTMLElement).closest<HTMLButtonElement>("button[data-tab]");
    if (button?.dataset.tab) setTab(button.dataset.tab as Tab);
  });

  el<HTMLInputElement>("#search").addEventListener("input", (event) => {
    window.clearTimeout(searchTimer);
    searchTimer = window.setTimeout(() => {
      state.search = (event.target as HTMLInputElement).value;
      renderLeaderboard();
    }, 150);
  });

  el<HTMLInputElement>("#topn").addEventListener("input", (event) => {
    state.topN = Number((event.target as HTMLInputElement).value);
    el<HTMLOutputElement>("#topn-value").value = String(state.topN);
    renderLeaderboard();
  });

  el<HTMLInputElement>("#logx").addEventListener("change", (event) => {
    state.logX = (event.target as HTMLInputElement).checked;
    renderScatter(filteredRows());
  });

  el<HTMLSelectElement>("#metric-y").addEventListener("change", (event) => {
    state.y = (event.target as HTMLSelectElement).value;
    refreshXOptions();
    renderLeaderboard();
  });

  el<HTMLSelectElement>("#metric-x").addEventListener("change", (event) => {
    state.x = (event.target as HTMLSelectElement).value;
    renderScatter(filteredRows());
  });

  el<HTMLInputElement>("#asof").addEventListener("change", (event) => {
    const value = (event.target as HTMLInputElement).value;
    state.asOf = value ? new Date(value).toISOString() : "";
    saveUi();
    void loadDataset(state.dataset, false, false);
  });

  el<HTMLButtonElement>("#asof-clear").addEventListener("click", () => {
    state.asOf = "";
    el<HTMLInputElement>("#asof").value = "";
    saveUi();
    void loadDataset(state.dataset, false, false);
  });

  el<HTMLSelectElement>("#timeline-keys").addEventListener("change", (event) => {
    state.timelineKeys = [...(event.target as HTMLSelectElement).selectedOptions].map(
      (option) => option.value,
    );
    void loadTimeline();
  });

  el<HTMLSelectElement>("#timeline-metric").addEventListener("change", (event) => {
    state.timelineMetric = (event.target as HTMLSelectElement).value;
    fillTimelineSelects(false);
    void loadTimeline();
  });

  el<HTMLButtonElement>("#timeline-top").addEventListener("click", () => {
    fillTimelineSelects(true);
    void loadTimeline();
  });

  el<HTMLButtonElement>("#download").addEventListener("click", downloadCsv);
  el<HTMLButtonElement>("#refresh").addEventListener("click", () => void refresh(true));

  el<HTMLSelectElement>("#trend-record").addEventListener("change", (event) => {
    state.trendKey = (event.target as HTMLSelectElement).value;
    void loadHistory();
  });

  el<HTMLSelectElement>("#trend-metric").addEventListener("change", (event) => {
    state.trendMetric = (event.target as HTMLSelectElement).value;
    void loadHistory();
  });

  el<HTMLInputElement>("#raw").addEventListener("change", (event) => {
    state.showRaw = (event.target as HTMLInputElement).checked;
    fillGroupSelect();
    renderKpis();
    if (state.group === "overview") {
      showOverview();
      return;
    }
    const previous = state.dataset;
    fillDatasetSelect();
    showDataset();
    saveUi();
    void loadDataset(state.dataset, false, state.dataset !== previous);
  });

  el<HTMLElement>("#datasets-table").addEventListener("click", (event) => {
    const target = (event.target as HTMLElement).closest<HTMLButtonElement>("button[data-dataset]");
    if (!target?.dataset.dataset) return;
    state.group = target.dataset.group ?? "other";
    state.dataset = target.dataset.dataset;
    el<HTMLSelectElement>("#group").value = state.group;
    fillDatasetSelect();
    showDataset();
    saveUi();
    void loadDataset(state.dataset);
  });

  el<HTMLButtonElement>("#theme").addEventListener("click", () => {
    const theme = document.documentElement.dataset.theme === "light" ? "dark" : "light";
    setTheme(theme);
  });

  el<HTMLInputElement>("#auto").addEventListener("change", (event) => {
    const enabled = (event.target as HTMLInputElement).checked;
    if (enabled) startAutoRefresh();
    else stopAutoRefresh();
    try {
      localStorage.setItem("aa-auto", enabled ? "1" : "0");
    } catch {
      // ignore storage errors
    }
  });

  document.addEventListener("keydown", (event) => {
    const target = event.target as HTMLElement;
    const typing =
      target.tagName === "INPUT" || target.tagName === "SELECT" || target.tagName === "TEXTAREA";
    if (event.key === "/" && !typing) {
      event.preventDefault();
      el<HTMLInputElement>("#search").focus();
    }
    if (event.key === "Escape" && typing) target.blur();
  });

  window.addEventListener("resize", resizeCharts);
}

syncThemeButton();
bind();
try {
  if (localStorage.getItem("aa-auto") === "1") {
    el<HTMLInputElement>("#auto").checked = true;
    startAutoRefresh();
  }
} catch {
  // ignore storage errors
}
void refresh(true);
