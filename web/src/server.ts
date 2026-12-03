import { Database } from "bun:sqlite";
import { resolve } from "node:path";
import index from "./index.html";

interface DatasetMeta {
  dataset: string;
  source?: string;
  group: string;
  label: string;
  primary?: boolean;
  dashboard?: boolean;
  count?: number;
  last_changed?: string | null;
  last_run_at?: string | null;
  last_status?: string | null;
  last_error?: string | null;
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

interface Manifest {
  generated_at?: string;
  last_run?: unknown;
  sources?: SourceMeta[];
  datasets: DatasetMeta[];
}

interface CountRow {
  dataset: string;
  active: number;
  last_changed: string | null;
}

interface RecordRow {
  record_key: string;
  payload: string;
  first_seen: string;
  last_seen: string;
  last_changed: string;
}

interface HistoryRow {
  observed_at: string;
  change: string;
  payload: string;
}

interface TimelineRow {
  record_key: string;
  observed_at: string;
  change: string;
  payload: string;
}

const root = resolve(import.meta.dir, "../..");
const dbPath = process.env.EVAL_DB ?? resolve(root, "data", "evals.db");
const manifestPath = process.env.EVAL_MANIFEST ?? resolve(root, "data", "datasets.json");
const port = Number(process.env.EVAL_PORT ?? process.env.PORT ?? 8501);
const hostname = process.env.EVAL_HOST ?? "127.0.0.1";

let db: Database;
try {
  db = new Database(dbPath, { readonly: true });
} catch (error) {
  console.error(`cannot open ${dbPath}: ${error instanceof Error ? error.message : error}`);
  process.exit(1);
}

function json(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "content-type": "application/json; charset=utf-8",
      "cache-control": "no-store",
    },
  });
}

async function loadManifest(): Promise<Manifest | null> {
  try {
    return (await Bun.file(manifestPath).json()) as Manifest;
  } catch {
    return null;
  }
}

function fallbackDatasets(): DatasetMeta[] {
  const rows = db.query("SELECT DISTINCT dataset FROM latest ORDER BY dataset").all() as Array<{
    dataset: string;
  }>;
  return rows.map((row) => ({
    dataset: row.dataset,
    group: "other",
    label: row.dataset,
    dashboard: true,
    primary: false,
  }));
}

function datasetCatalog(manifest: Manifest | null): DatasetMeta[] {
  const base = manifest?.datasets?.length ? manifest.datasets : fallbackDatasets();
  const counts = new Map<string, CountRow>();
  for (const row of db
    .query(
      "SELECT dataset, COUNT(*) AS active, MAX(last_changed) AS last_changed FROM latest GROUP BY dataset",
    )
    .all() as CountRow[]) {
    counts.set(row.dataset, row);
  }
  return base.map((item) => {
    const count = counts.get(item.dataset);
    return {
      ...item,
      dashboard: item.dashboard !== false,
      primary: item.primary === true,
      count: count?.active ?? 0,
      last_changed: count?.last_changed ?? item.last_changed ?? null,
    };
  });
}

function parseTotals(value: unknown): unknown {
  if (typeof value !== "string" || !value) return null;
  try {
    return JSON.parse(value);
  } catch {
    return null;
  }
}

async function summary(): Promise<Response> {
  const manifest = await loadManifest();
  const datasets = datasetCatalog(manifest);
  const rawRuns = db
    .query(
      "SELECT id, started_at, finished_at, status, totals FROM runs ORDER BY id DESC LIMIT 120",
    )
    .all() as Array<{
    id: number;
    started_at: string;
    finished_at: string | null;
    status: string;
    totals: string | null;
  }>;
  const runs = rawRuns.map((run) => ({ ...run, totals: parseTotals(run.totals) })).reverse();
  const active = datasets.reduce((sum, item) => sum + (item.count ?? 0), 0);
  const missing = datasets.filter((item) => (item.count ?? 0) === 0).map((item) => item.dataset);
  const errored = datasets
    .filter(
      (item) => item.last_status === "failed" || item.last_status === "partial" || item.last_error,
    )
    .map((item) => ({ dataset: item.dataset, error: item.last_error }));
  return json({
    generated_at: manifest?.generated_at ?? null,
    last_run: runs.length ? runs[runs.length - 1] : null,
    runs,
    sources: manifest?.sources ?? [],
    datasets,
    active,
    coverage: {
      total: datasets.length,
      with_data: datasets.length - missing.length,
      missing,
      errored,
    },
  });
}

const recordsStmt = db.query(
  "SELECT record_key, payload, first_seen, last_seen, last_changed FROM latest WHERE dataset = ? ORDER BY record_key",
);
const asOfStmt = db.query(
  `WITH ranked AS (
     SELECT record_key, payload, observed_at, change,
            ROW_NUMBER() OVER (PARTITION BY record_key ORDER BY id DESC) AS rn
     FROM changes WHERE dataset = ? AND observed_at <= ?
   )
   SELECT record_key, payload, observed_at FROM ranked
   WHERE rn = 1 AND change != 'remove' ORDER BY record_key`,
);
const historyStmt = db.query(
  "SELECT observed_at, change, payload FROM changes WHERE dataset = ? AND record_key = ? ORDER BY id",
);

const datasetRunsStmt = db.query(
  "SELECT d.run_id, r.started_at, r.status, d.records, d.inserted, d.updated, d.unchanged, d.removed, d.duration_ms, d.error FROM dataset_runs AS d JOIN runs AS r ON r.id = d.run_id WHERE d.dataset = ? ORDER BY d.run_id DESC LIMIT 120",
);

const recordCache = new Map<string, { at: number; value: unknown }>();
const CACHE_MS = 15_000;

function records(dataset: string, refresh: boolean, at: string | null): Response {
  const key = `${dataset}|${at ?? "latest"}`;
  const hit = recordCache.get(key);
  if (!refresh && hit && Date.now() - hit.at < CACHE_MS) return json(hit.value);
  let rows: Array<RecordRow | { record_key: string; payload: string; observed_at: string }>;
  if (at) {
    rows = asOfStmt.all(dataset, at) as Array<{
      record_key: string;
      payload: string;
      observed_at: string;
    }>;
  } else {
    rows = recordsStmt.all(dataset) as RecordRow[];
  }
  const value = {
    dataset,
    as_of: at,
    records: rows.map((row) => ({
      key: row.record_key,
      payload: JSON.parse(row.payload),
      first_seen: "first_seen" in row ? row.first_seen : row.observed_at,
      last_seen: "last_seen" in row ? row.last_seen : row.observed_at,
      last_changed: "last_changed" in row ? row.last_changed : row.observed_at,
    })),
  };
  recordCache.set(key, { at: Date.now(), value });
  return json(value);
}

function history(dataset: string, key: string): Response {
  const rows = historyStmt.all(dataset, key) as HistoryRow[];
  return json({
    dataset,
    key,
    changes: rows.map((row) => ({
      observed_at: row.observed_at,
      change: row.change,
      payload: JSON.parse(row.payload),
    })),
  });
}

function timeline(dataset: string, keys: string[]): Response {
  const wanted = keys.filter(Boolean);
  let rows: TimelineRow[];
  if (wanted.length) {
    const placeholders = wanted.map(() => "?").join(",");
    rows = db
      .query(
        `SELECT record_key, observed_at, change, payload FROM changes
         WHERE dataset = ? AND record_key IN (${placeholders}) ORDER BY id`,
      )
      .all(dataset, ...wanted) as TimelineRow[];
  } else {
    rows = db
      .query(
        "SELECT record_key, observed_at, change, payload FROM changes WHERE dataset = ? ORDER BY id",
      )
      .all(dataset) as TimelineRow[];
  }
  return json({
    dataset,
    changes: rows.map((row) => ({
      key: row.record_key,
      observed_at: row.observed_at,
      change: row.change,
      payload: JSON.parse(row.payload),
    })),
  });
}

function runs(dataset: string): Response {
  const rows = datasetRunsStmt.all(dataset) as Array<{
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
  }>;
  return json({ dataset, runs: rows });
}

const server = Bun.serve({
  port,
  hostname,
  routes: {
    "/": index,
    "/api/summary": () => summary(),
    "/api/records": (request: Request) => {
      const url = new URL(request.url);
      const dataset = url.searchParams.get("dataset");
      if (!dataset) return json({ error: "dataset is required" }, 400);
      return records(dataset, url.searchParams.has("refresh"), url.searchParams.get("at"));
    },
    "/api/history": (request: Request) => {
      const url = new URL(request.url);
      const dataset = url.searchParams.get("dataset");
      const key = url.searchParams.get("key");
      if (!dataset || !key) return json({ error: "dataset and key are required" }, 400);
      return history(dataset, key);
    },
    "/api/timeline": (request: Request) => {
      const url = new URL(request.url);
      const dataset = url.searchParams.get("dataset");
      if (!dataset) return json({ error: "dataset is required" }, 400);
      const keys = (url.searchParams.get("keys") ?? "").split(",").filter(Boolean);
      return timeline(dataset, keys);
    },
    "/api/runs": (request: Request) => {
      const dataset = new URL(request.url).searchParams.get("dataset");
      if (!dataset) return json({ error: "dataset is required" }, 400);
      return runs(dataset);
    },
    "/api/health": () => json({ ok: true }),
  },
  error(error: unknown) {
    console.error(error);
    return json({ error: error instanceof Error ? error.message : String(error) }, 500);
  },
});

console.log(`eval board http://${server.hostname}:${server.port}`);
console.log(`db       ${dbPath}`);
