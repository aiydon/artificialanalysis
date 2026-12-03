export type Tab = "leaderboard" | "timeline" | "trends" | "runs";

export interface DatasetMeta {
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

export interface Totals {
  sources_ok?: number;
  datasets_ok?: number;
  records?: number;
  inserted?: number;
  updated?: number;
  unchanged?: number;
  removed?: number;
}

export interface Run {
  id: number;
  started_at: string;
  finished_at: string | null;
  status: string;
  totals: Totals | null;
}

export interface SourceMeta {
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
  records?: number;
  last_status?: string | null;
  raw_files?: number;
  raw_bytes?: number;
}

export interface Coverage {
  total: number;
  with_data: number;
  missing: string[];
  errored: Array<{ dataset: string; error?: string | null }>;
}

export interface Summary {
  generated_at: string | null;
  last_run: Run | null;
  runs: Run[];
  sources: SourceMeta[];
  datasets: DatasetMeta[];
  active: number;
  coverage?: Coverage;
}

export interface RecordRow {
  key: string;
  payload: Record<string, unknown>;
  first_seen: string;
  last_seen: string;
  last_changed: string;
}

export interface RecordsResponse {
  dataset: string;
  as_of?: string | null;
  records: RecordRow[];
}

export interface Change {
  observed_at: string;
  change: string;
  payload: Record<string, unknown>;
}

export interface HistoryResponse {
  dataset: string;
  key: string;
  changes: Change[];
}

export interface DatasetRun {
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

export interface RunsResponse {
  dataset: string;
  runs: DatasetRun[];
}

export interface TimelineChange {
  key: string;
  observed_at: string;
  change: string;
  payload: Record<string, unknown>;
}

export interface TimelineResponse {
  dataset: string;
  changes: TimelineChange[];
}

export type FlatRow = Record<string, unknown> & { _key: string; _last_changed: string };
