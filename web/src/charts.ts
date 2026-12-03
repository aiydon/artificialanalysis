import * as echarts from "echarts";
import type { EChartsType } from "echarts";

export interface ThemeColors {
  axis: string;
  grid: string;
  muted: string;
  fg: string;
  tooltip: string;
  palette: string[];
}

export function themeColors(): ThemeColors {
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

const charts = new Map<string, EChartsType>();

function element<T extends HTMLElement>(selector: string): T {
  const node = document.querySelector<T>(selector);
  if (!node) throw new Error(`missing element ${selector}`);
  return node;
}

export function chartFor(id: string): EChartsType {
  const existing = charts.get(id);
  if (existing) return existing;
  const chart = echarts.init(element<HTMLDivElement>(`#${id}`), undefined, {
    renderer: "canvas",
  });
  charts.set(id, chart);
  return chart;
}

export function resizeCharts(): void {
  for (const chart of charts.values()) chart.resize();
}
