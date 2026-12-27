"""D1 — CleanForge professional design system.

Plain, professional SaaS-style CSS. No gradients, no glows, no AI-looking effects.
Covers every class used by sections.py (D2) and cleaner_app.py.
"""
from __future__ import annotations

import html
import math
import re
from typing import Any

PALETTE: dict[str, str] = {
    "accent": "#2563eb",
    "accent-hover": "#1d4ed8",
    "success": "#059669",
    "danger": "#dc2626",
    "warning": "#d97706",
    "muted": "#64748b",
    "ink": "#0f172a",
    "surface": "#ffffff",
    "border": "#e2e8f0",
    "bg": "#f8fafc",
    "dark-bg": "#0f172a",
    "dark-panel": "#1e293b",
    "dark-border": "#334155",
    "dark-text": "#f1f5f9",
    "dark-muted": "#94a3b8",
    "cyan": "#2563eb",
    "emerald": "#059669",
    "amber": "#d97706",
    "rose": "#dc2626",
    "violet": "#7c3aed",
    "blue": "#2563eb",
}

_SAFE_COLOR_RE = re.compile(r"^(?:#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\))$")


def esc(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def pct(value: float) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = 0.0
    if not math.isfinite(number):
        number = 0.0
    return f"{number * 100:.1f}%"


def _clamp(value: Any, low: float = 0.0, high: float = 1.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return low
    if not math.isfinite(number):
        return low
    return max(low, min(high, number))


def _safe_color(color: Any, default: str = PALETTE["accent"]) -> str:
    text = "" if color is None else str(color).strip()
    return text if _SAFE_COLOR_RE.match(text) else default


CSS = r"""
/* ─── CleanForge professional design system ─────────────────────────────── */
:root {
  --bg: #f8fafc;
  --panel: #ffffff;
  --panel-2: #f1f5f9;
  --border: #e2e8f0;
  --border-strong: #cbd5e1;
  --text: #0f172a;
  --muted: #64748b;
  --faint: #94a3b8;
  --accent: #2563eb;
  --accent-hover: #1d4ed8;
  --success: #059669;
  --danger: #dc2626;
  --warning: #d97706;
  --shadow: 0 1px 2px rgba(0, 0, 0, 0.05);
  --radius: 8px;
  --radius-sm: 6px;
  --sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
  --mono: ui-monospace, SFMono-Regular, "SF Mono", Consolas, monospace;
  color-scheme: light;
}

[data-theme="dark"] {
  --bg: #0f172a;
  --panel: #1e293b;
  --panel-2: #334155;
  --border: #334155;
  --border-strong: #475569;
  --text: #f1f5f9;
  --muted: #94a3b8;
  --faint: #64748b;
  --accent: #3b82f6;
  --accent-hover: #60a5fa;
  --success: #10b981;
  --danger: #ef4444;
  --warning: #f59e0b;
  --shadow: 0 1px 2px rgba(0, 0, 0, 0.3);
  color-scheme: dark;
}

*, *::before, *::after { box-sizing: border-box; }

html { -webkit-text-size-adjust: 100%; }

html, body {
  margin: 0;
  padding: 0;
  min-height: 100%;
  background-color: var(--bg);
  color: var(--text);
  font-family: var(--sans);
  font-size: 14px;
  line-height: 1.6;
  overflow-x: clip;
}

body { -webkit-font-smoothing: antialiased; }

a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }

.mono { font-family: var(--mono); font-variant-numeric: tabular-nums; }
.muted { color: var(--muted); }
.faint { color: var(--faint); }

.wrap {
  max-width: 1100px;
  margin: 0 auto;
  padding: 32px 20px 56px;
}

/* ── Topbar ───────────────────────────────────────────────────────────── */
.topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 20px 0;
  margin-bottom: 32px;
  border-bottom: 1px solid var(--border);
}
.brand {
  display: flex; align-items: center; gap: 10px;
  font-weight: 800; font-size: 18px; color: var(--text);
  letter-spacing: -0.02em;
}
.brand .mark {
  width: 30px; height: 30px; border-radius: 6px;
  background: var(--accent); color: #ffffff;
  display: grid; place-items: center; font-weight: 900; font-size: 14px;
}
.topbar-meta { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.badge {
  display: inline-flex; align-items: center; gap: 6px;
  padding: 4px 10px; border: 1px solid var(--border);
  background: var(--panel); border-radius: 999px;
  font-size: 11px; font-weight: 600; color: var(--muted);
}
.badge.offline { border-color: var(--success); color: var(--success); }
.theme-btn {
  display: inline-flex; align-items: center; gap: 6px;
  padding: 6px 12px; border: 1px solid var(--border);
  background: var(--panel); border-radius: var(--radius-sm);
  color: var(--text); font-size: 12px; font-weight: 600;
  cursor: pointer; transition: all 0.15s;
}
.theme-btn:hover { border-color: var(--accent); color: var(--accent); }

/* ── Section title ────────────────────────────────────────────────────── */
.section-title {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: var(--muted);
  margin: 0 0 16px;
  display: flex;
  align-items: center;
  gap: 8px;
}
.section-title .dot {
  width: 6px; height: 6px; border-radius: 50%;
  background: var(--accent); display: inline-block;
}

/* ── Hero ─────────────────────────────────────────────────────────────── */
.hero { margin-bottom: 32px; }
.hero-badge {
  font-size: 11px; font-weight: 700; letter-spacing: 0.12em;
  text-transform: uppercase; color: var(--accent);
  margin-bottom: 10px; display: inline-block;
}
.hero-title {
  font-size: clamp(26px, 3.5vw, 36px);
  line-height: 1.15; margin: 0 0 10px;
  font-weight: 800; color: var(--text); letter-spacing: -0.03em;
}
.hero-title .grad {
  background: linear-gradient(135deg, var(--accent), #7c3aed);
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
}
.hero-sub {
  font-size: 16px; color: var(--muted); margin: 0 0 20px;
  line-height: 1.6; max-width: 640px;
}
.verdict {
  background: var(--panel-2);
  border: 1px solid var(--border);
  border-left: 3px solid var(--success);
  border-radius: var(--radius-sm);
  padding: 14px 18px;
  font-size: 14px; color: var(--text);
}
.verdict b { color: var(--text); }

/* ── KPI strip ────────────────────────────────────────────────────────── */
.kpis {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 32px;
}
.kpi {
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 18px;
  display: flex; flex-direction: column; gap: 8px;
}
.kpi-label {
  font-size: 11px; font-weight: 700; letter-spacing: 0.1em;
  text-transform: uppercase; color: var(--muted);
}
.kpi-value {
  font-family: var(--mono); font-size: 22px; font-weight: 700;
  color: var(--text); letter-spacing: -0.02em;
}
.kpi-sub { font-size: 12px; color: var(--muted); }

/* ── Buttons ──────────────────────────────────────────────────────────── */
.btn {
  display: inline-flex; align-items: center; gap: 8px;
  padding: 10px 18px; border: 1px solid var(--border);
  background: var(--panel); border-radius: var(--radius-sm);
  color: var(--text); font-size: 13px; font-weight: 600;
  cursor: pointer; transition: all 0.15s;
}
.btn:hover:not(:disabled) { border-color: var(--accent); color: var(--accent); background: var(--panel-2); }
.btn:disabled { opacity: 0.5; cursor: not-allowed; }
.btn-primary {
  background: var(--accent); border-color: var(--accent); color: #ffffff;
}
.btn-primary:hover:not(:disabled) { background: var(--accent-hover); border-color: var(--accent-hover); }

/* ── Upload dropzone ──────────────────────────────────────────────────── */
.dropzone {
  border: 2px dashed var(--border);
  border-radius: var(--radius);
  padding: 40px 24px; text-align: center;
  margin: 16px 0; cursor: pointer;
  transition: all 0.15s;
}
.dropzone:hover { border-color: var(--accent); background: rgba(37, 99, 235, 0.03); }
.dropzone.dz-drag { border-color: var(--accent); background: rgba(37, 99, 235, 0.06); }
.dz-icon { font-size: 40px; margin-bottom: 10px; display: inline-block; }
.dz-title { font-size: 16px; font-weight: 700; color: var(--text); margin-bottom: 6px; }
.dz-sub { font-size: 13px; color: var(--muted); }

.fileinfo {
  display: flex; align-items: center; gap: 10px;
  margin-top: 10px; padding: 10px 14px;
  background: var(--panel-2); border: 1px solid var(--border);
  border-radius: var(--radius-sm);
}
.fileinfo-name { font-weight: 700; color: var(--text); overflow: hidden;
  text-overflow: ellipsis; white-space: nowrap; min-width: 0; }
.fileinfo-size { font-size: 12px; color: var(--muted); margin-left: 6px; }

/* ── Progress ─────────────────────────────────────────────────────────── */
.app-progress { display: none; margin-top: 12px; }
.app-progress-track {
  height: 6px; background: var(--border); border-radius: 999px; overflow: hidden;
}
.app-progress-bar { height: 100%; width: 0%;
  background: var(--accent); border-radius: 999px; transition: width 0.3s; }
.app-progress-text { font-size: 12px; color: var(--muted); margin-top: 8px; }

/* ── Compare panels ───────────────────────────────────────────────────── */
.compare-grid, .app-compare-grid {
  display: grid; grid-template-columns: 1fr 1fr; gap: 14px; margin-bottom: 20px;
}
.compare-panel, .app-compare-panel {
  border: 1px solid var(--border); border-radius: var(--radius-sm);
  overflow: hidden; display: flex; flex-direction: column;
}
.compare-header, .app-compare-header {
  display: flex; align-items: center; justify-content: space-between;
  padding: 10px 16px;
  background: var(--panel-2); border-bottom: 1px solid var(--border);
}
.compare-label, .app-compare-label { font-size: 12px; font-weight: 700; color: var(--text); }
.compare-pill, .app-compare-pill {
  font-size: 10px; font-weight: 800; padding: 3px 8px;
  border-radius: 999px; letter-spacing: 0.05em;
}
.pill-bad, .app-pill-bad { background: #fef2f2; color: #991b1b; }
.pill-ok, .app-pill-ok { background: #f0fdf4; color: #166534; }
.compare-body, .app-compare-body { padding: 18px; }

/* ── Charts ───────────────────────────────────────────────────────────── */
.charts, .app-charts {
  display: grid; grid-template-columns: 1fr 1fr; gap: 14px; margin-bottom: 20px;
}
.chart-card, .app-chart-card {
  border: 1px solid var(--border); border-radius: var(--radius-sm);
  padding: 18px; background: var(--panel);
}
.chart-title, .app-chart-title {
  font-size: 11px; font-weight: 700; letter-spacing: 0.08em;
  color: var(--muted); margin-bottom: 12px; text-transform: uppercase;
}
.bar-chart, .app-bar-chart { display: flex; flex-direction: column; gap: 7px; }
.bar-row, .app-bar-row {
  display: flex; align-items: center; gap: 8px;
  font-size: 12px;
}
.bar-label, .app-bar-label {
  width: 120px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  color: var(--muted); font-size: 12px;
}
.bar-track, .app-bar-track { flex: 1; height: 7px; background: var(--border);
  border-radius: 999px; overflow: hidden; }
.bar-fill, .app-bar-fill { height: 100%; border-radius: 999px; background: var(--accent); }
.bar-val, .app-bar-val { width: 40px; text-align: right; color: var(--text);
  font-family: var(--mono); font-size: 11.5px; }

/* ── Tables ───────────────────────────────────────────────────────────── */
.table-wrap, .app-table-wrap {
  overflow: auto; border: 1px solid var(--border);
  border-radius: var(--radius-sm); background: var(--panel);
}
.data-table, .app-data-table {
  width: 100%; border-collapse: collapse; font-size: 12.5px;
}
.data-table th, .app-data-table th {
  text-align: left; color: var(--muted); font-size: 10.5px;
  font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase;
  padding: 9px 12px; border-bottom: 1px solid var(--border);
  background: var(--panel-2); white-space: nowrap;
}
.data-table td, .app-data-table td {
  padding: 8px 12px; border-bottom: 1px solid var(--border);
  vertical-align: top; color: var(--text);
}
.data-table tr:last-child td, .app-data-table tr:last-child td { border-bottom: none; }
.data-table tr:hover td, .app-data-table tr:hover td { background: var(--panel-2); }
td.empty, td.app-empty { color: var(--faint); }

/* ── Stat cards ───────────────────────────────────────────────────────── */
.stat-card, .app-stat-card {
  border: 1px solid var(--border); border-radius: var(--radius-sm);
  padding: 16px 18px; background: var(--panel-2);
}
.stat-title, .app-stat-title {
  font-size: 11px; font-weight: 700; letter-spacing: 0.08em;
  color: var(--muted); margin-bottom: 10px; text-transform: uppercase;
}
.stat-row, .app-stat-row { display: flex; justify-content: space-between;
  font-size: 13px; padding: 4px 0; }
.stat-key, .app-stat-key { color: var(--muted); }
.stat-val, .app-stat-val { color: var(--text); font-family: var(--mono);
  font-variant-numeric: tabular-nums; }

/* ── Small title ──────────────────────────────────────────────────────── */
.small-title, .app-small-title {
  font-size: 11.5px; font-weight: 700; letter-spacing: 0.06em;
  color: var(--muted); margin-bottom: 8px; text-transform: uppercase;
}

/* ── Scorecard: donuts + dimension bars ───────────────────────────────── */
.score-head {
  display: flex; align-items: center; gap: 24px; margin-bottom: 24px;
  flex-wrap: wrap;
}
.donut-wrap { line-height: 0; }
.donut { width: 52px; height: 52px; overflow: visible; }
.score-legend { display: flex; flex-direction: column; gap: 8px; font-size: 12px; color: var(--muted); }
.key {
  display: inline-block; width: 12px; height: 4px; border-radius: 2px;
  margin-right: 8px; vertical-align: middle;
}

.dim-row { margin-bottom: 14px; }
.dim-head {
  display: flex; justify-content: space-between; align-items: baseline;
  gap: 8px; margin-bottom: 6px;
}
.dim-name { font-weight: 600; color: var(--text); }
.dim-vals { font-family: var(--mono); font-size: 12px; }

.track {
  height: 6px; background: var(--border);
  border-radius: 999px; overflow: hidden;
}
.track .bar {
  height: 100%; border-radius: 999px;
}
.track .bar.before { background: var(--panel-2); }
.track .bar.after { background: var(--success); }

/* ── Horizontal bar charts (hbar) ─────────────────────────────────────── */
.hbar-row {
  display: grid;
  grid-template-columns: minmax(100px, 140px) minmax(0, 1fr) 44px;
  gap: 10px; align-items: center;
  margin-bottom: 10px; font-size: 12px;
}
.hbar-row:last-child { margin-bottom: 0; }
.hbar-lbl {
  color: var(--muted); overflow: hidden;
  text-overflow: ellipsis; white-space: nowrap;
  min-width: 0;
}
.hbar-track {
  height: 7px; background: var(--border);
  border-radius: 999px; overflow: hidden; min-width: 0;
}
.hbar { height: 100%; border-radius: 999px; opacity: 0.92; }
.hbar-num { text-align: right; font-family: var(--mono);
  font-variant-numeric: tabular-nums; color: var(--text);
  font-weight: 600; }

/* ── Model proof bars ─────────────────────────────────────────────────── */
.model-row { margin-bottom: 14px; }
.model-row:last-child { margin-bottom: 0; }
.model-head {
  display: flex; justify-content: space-between;
  align-items: baseline; gap: 12px;
  font-size: 13px; margin-bottom: 6px; flex-wrap: wrap;
}
.model-score {
  font-family: var(--mono); font-weight: 800;
  font-size: 17px; letter-spacing: -0.02em;
}
.model-track {
  height: 12px; background: var(--border);
  border-radius: 999px; overflow: hidden;
}
.model-bar { height: 100%; border-radius: 999px; }
.model-note { font-size: 11.5px; color: var(--muted);
  margin-top: 5px; line-height: 1.45; }

/* ── Heatmap ──────────────────────────────────────────────────────────── */
.heatmap {
  display: grid; gap: 3px; position: relative;
  overflow: clip; padding-top: 26px; margin-top: 8px;
  min-width: 0;
}
.hm-axis {
  display: flex; align-items: center;
  font-family: var(--mono); font-size: 9.5px;
  color: var(--muted); white-space: nowrap;
  overflow: hidden; text-overflow: ellipsis;
  min-width: 0;
}
.hm-col { justify-content: center; text-align: center;
  writing-mode: vertical-rl; transform: rotate(180deg);
  height: 64px; padding: 2px 0; }
.hm-row { justify-content: flex-end; padding-right: 8px; }
.hm-cell {
  position: relative; display: grid; place-items: center;
  height: 28px; min-width: 0; border-radius: 4px;
  border: 1px solid rgba(148, 163, 184, 0.14);
  color: #e8eef9; font-family: var(--mono);
  font-size: 9px; font-weight: 700; cursor: help;
}
.hm-cell:hover { border-color: var(--accent); }
.hm-cell::after {
  content: attr(data-tip);
  position: absolute; bottom: calc(100% + 6px); left: 50%;
  transform: translateX(-50%); z-index: 6;
  padding: 5px 8px; border-radius: 6px;
  background: #070b14; border: 1px solid var(--border-strong);
  color: #e8eef9; font-family: var(--sans);
  font-size: 10.5px; font-weight: 600;
  white-space: nowrap; pointer-events: none;
  opacity: 0; transition: opacity 0.14s ease;
  box-shadow: 0 8px 20px rgba(2, 6, 16, 0.5);
}
.hm-cell:hover::after { opacity: 1; }
.hm-scale {
  display: flex; align-items: center; gap: 10px;
  margin-top: 12px; font-family: var(--mono);
  font-size: 10px; color: var(--muted);
}
.hm-scale-bar { flex: 1; height: 7px; border-radius: 999px;
  border: 1px solid var(--border);
  background: linear-gradient(90deg, #0d1729, #2563eb 55%, #d97706); }

/* ── Tags / pills ─────────────────────────────────────────────────────── */
.tag {
  display: inline-block; padding: 2px 8px;
  border-radius: 999px; font-size: 10.5px; font-weight: 700;
  letter-spacing: 0.02em; white-space: nowrap;
  border: 1px solid transparent;
}
.tag.bad { background: #fef2f2; color: #991b1b; border-color: #fecaca; }
.tag.warn { background: #fef3c7; color: #92400e; border-color: #fcd34d; }
.tag.ok { background: #f0fdf4; color: #166534; border-color: #dcfce7; }
.tag.info { background: #eff6ff; color: #1e40af; border-color: #dbeafe; }

/* ── Issue rows ───────────────────────────────────────────────────────── */
.issue-row {
  display: flex; align-items: center; justify-content: space-between;
  gap: 10px; padding: 8px 12px; margin-bottom: 7px;
  border-radius: var(--radius-sm); border: 1px solid var(--border);
  background: var(--panel-2); font-size: 12px; flex-wrap: wrap;
}
.issue-row.sev-high { border-left: 3px solid var(--danger); }
.issue-row.sev-medium { border-left: 3px solid var(--warning); }
.issue-row.sev-low { border-left: 3px solid var(--accent); }
.issue-count { font-family: var(--mono); font-weight: 750; color: var(--text); }

/* ── Canonicalisation chips ───────────────────────────────────────────── */
.map-col { margin-bottom: 14px; }
.map-col:last-child { margin-bottom: 0; }
.map-title {
  font-size: 11px; letter-spacing: 0.1em;
  text-transform: uppercase; color: var(--muted);
  font-weight: 700; margin-bottom: 7px;
}
.map-items { display: flex; flex-wrap: wrap; gap: 7px; }
.map-item {
  display: inline-flex; align-items: center; gap: 6px;
  background: var(--panel-2); border: 1px solid var(--border);
  border-radius: 8px; padding: 4px 9px;
  font-size: 11.5px; max-width: 100%;
}
.map-raw { color: var(--danger); text-decoration: line-through; opacity: 0.92; }
.map-arrow { color: var(--faint); }
.map-canon { color: var(--success); font-weight: 700; }

/* ── Chain of custody stages ──────────────────────────────────────────── */
.stage-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 160px), 1fr));
  gap: 10px;
}
.stage {
  position: relative; overflow: hidden;
  background: var(--panel-2);
  border: 1px solid var(--border);
  border-top: 2px solid var(--accent);
  border-radius: 10px; padding: 11px 13px;
  transition: transform 0.2s ease;
}
.stage:hover { transform: translateY(-2px); }
.stage-n {
  font-family: var(--mono); font-size: 9.5px; color: var(--accent);
  letter-spacing: 0.1em; font-weight: 700;
}
.stage-t { font-weight: 700; font-size: 12.5px; margin: 3px 0 2px; }
.stage-c {
  font-family: var(--mono); font-size: 19px;
  color: var(--accent); font-weight: 800;
}

/* ── Audit explorer / controls / pager ────────────────────────────────── */
.controls {
  display: flex; flex-wrap: wrap; gap: 10px;
  align-items: center; margin-bottom: 14px;
}
.controls input, .controls select {
  background: var(--panel-2); border: 1px solid var(--border);
  color: var(--text); border-radius: 8px;
  padding: 8px 11px; font-family: var(--sans);
  font-size: 12.5px; outline: none; min-width: 0;
}
.controls input { flex: 1 1 220px; }
.pager {
  display: flex; justify-content: space-between;
  align-items: center; gap: 10px; flex-wrap: wrap;
  margin-top: 12px; font-size: 12px; color: var(--muted);
}
.pager button {
  background: var(--panel-2); border: 1px solid var(--border);
  color: var(--text); border-radius: 7px;
  padding: 6px 12px; cursor: pointer;
  font-family: var(--sans); font-size: 12px; font-weight: 650;
}
.pager button:hover:not(:disabled) { border-color: var(--accent); color: var(--accent); }
.pager button:disabled { opacity: 0.45; cursor: not-allowed; }

.action-pill {
  display: inline-block; font-size: 10px; font-weight: 750;
  padding: 2px 7px; border-radius: 999px;
  text-transform: uppercase; letter-spacing: 0.04em;
  white-space: nowrap;
}
.action-fixed { background: #f0fdf4; color: #166534; }
.action-removed { background: #fef2f2; color: #991b1b; }
.action-flagged { background: #fef3c7; color: #92400e; }
.action-quarantined { background: #f3e8ff; color: #7c3aed; }
.action-dropped_column { background: #fef2f2; color: #dc2626; }
.action-info { background: #eff6ff; color: #1e40af; }

.empty-good {
  background: #f0fdf4; border: 1px solid #dcfce7;
  border-left: 3px solid var(--success); border-radius: 10px;
  padding: 14px 16px; color: var(--success);
  font-weight: 650; font-size: 12.5px;
}

.legend { font-size: 11.5px; color: var(--muted); margin: 9px 0 0; }
.chip-diff {
  display: inline-block; width: 11px; height: 11px;
  border-radius: 3px; background: rgba(217, 119, 6, 0.35);
  border: 1px solid #d97706; vertical-align: -1px;
  margin-right: 5px;
}

/* ── Tabs ─────────────────────────────────────────────────────────────── */
.tabs {
  display: flex; gap: 6px; flex-wrap: wrap;
  border-bottom: 1px solid var(--border);
  margin-bottom: 16px;
}
.tab {
  padding: 8px 14px; border: 1px solid transparent;
  border-bottom: none; border-radius: 8px 8px 0 0;
  background: transparent; color: var(--muted);
  font-family: var(--sans); font-size: 12px; font-weight: 700;
  letter-spacing: 0.03em; cursor: pointer;
  transition: color 0.18s ease, background 0.18s ease;
}
.tab:hover { color: var(--text); background: var(--panel-2); }
.tab.active, .tab[aria-selected="true"] {
  color: var(--accent); background: var(--panel-2);
}

/* ── Footer ───────────────────────────────────────────────────────────── */
footer {
  margin-top: 40px; padding-top: 20px;
  border-top: 1px solid var(--border);
  color: var(--muted); font-size: 12px;
  display: flex; justify-content: space-between;
  gap: 12px; flex-wrap: wrap;
}

/* ── Grid2 / Grid3 ────────────────────────────────────────────────────── */
.grid2, .grid3 { display: grid; gap: 18px; margin-bottom: 18px; }
.grid2 { grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr); }
.grid3 { grid-template-columns: repeat(3, minmax(0, 1fr)); }

/* ── Callout / note ───────────────────────────────────────────────────── */
.callout, .note {
  border-radius: var(--radius-sm);
  padding: 12px 15px; margin: 14px 0;
  font-size: 12.5px; line-height: 1.6;
}
.callout {
  background: linear-gradient(100deg, rgba(37, 99, 235, 0.09), transparent), var(--panel-2);
  border: 1px solid var(--border); border-left: 3px solid var(--accent);
}
.note {
  background: var(--panel-2);
  border: 1px dashed var(--border-strong); color: var(--muted);
}

/* ── Table scroll alias ───────────────────────────────────────────────── */
.table-scroll {
  overflow: auto; border: 1px solid var(--border);
  border-radius: var(--radius-sm); background: var(--panel);
}

/* ── Responsive ───────────────────────────────────────────────────────── */
@media (max-width: 900px) {
  .wrap { padding: 24px 16px 48px; }
  .compare-grid, .app-compare-grid, .charts, .app-charts
  { grid-template-columns: 1fr; }
  .topbar { flex-direction: column; align-items: flex-start; gap: 16px; }
  .kpis { grid-template-columns: 1fr 1fr; }
  .stage-grid { grid-template-columns: 1fr; }
}
@media (max-width: 600px) { .kpis { grid-template-columns: 1fr; } }

/* Reduced motion */
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation-duration: 0.001ms !important; transition-duration: 0.001ms !important; }
  .card:hover, .stage:hover, .theme-btn:hover { transform: none !important; }
}
"""


def donut(score: float, label: str, color: str = PALETTE["accent"]) -> str:
    value = _clamp(score)
    stroke = _safe_color(color, PALETTE["accent"])
    circumference = 2 * math.pi * 22
    offset = circumference * (1 - value)
    safe_label = esc(label)
    return (
        '<div class="donut-wrap">'
        f'<svg viewBox="0 0 52 52" width="52" height="52" class="donut" '
        f'role="img" aria-label="{safe_label} {pct(value)}">'
        '<circle cx="26" cy="26" r="22" fill="none" stroke="#e2e8f0" stroke-width="5"/>'
        f'<circle cx="26" cy="26" r="22" fill="none" stroke="{stroke}" '
        f'stroke-width="5" stroke-linecap="round" stroke-dasharray="{circumference:.2f}" '
        f'stroke-dashoffset="{offset:.2f}" transform="rotate(-90 26 26)"/>'
        f'<text x="26" y="30" text-anchor="middle" font-family="ui-monospace, SFMono-Regular, monospace" '
        f'font-size="12" font-weight="700" fill="#0f172a">{pct(value)}</text>'
        f'<text x="26" y="43" text-anchor="middle" font-family="ui-monospace, SFMono-Regular, monospace" '
        f'font-size="9" fill="#64748b">{safe_label}</text>'
        '</svg></div>'
    )


def dimension_bars(before: dict, after: dict) -> str:
    before = before or {}
    after = after or {}
    b_dims = before.get("dimensions") or {}
    a_dims = after.get("dimensions") or {}
    dims = list(a_dims.keys()) or list(b_dims.keys())
    rows: list[str] = []
    for dim in dims:
        b = _clamp(b_dims.get(dim, 0.0))
        a = _clamp(a_dims.get(dim, 0.0))
        delta = (a - b) * 100
        tone = PALETTE["success"] if delta >= 0 else PALETTE["danger"]
        name = esc(str(dim).replace("_", " ").title())
        rows.append(
            '<div style="margin-bottom:14px">'
            '<div style="display:flex;justify-content:space-between;align-items:baseline;gap:8px;margin-bottom:6px">'
            f'<span class="dim-name" title="{name}">{name}</span>'
            f'<span class="dim-vals" style="font-family:var(--mono);font-size:12px">'
            f'<span style="color:var(--muted)">{pct(b)}</span> '
            '<span style="color:var(--faint)">&rarr;</span> '
            f'<strong style="color:var(--text)">{pct(a)}</strong> '
            f'<span style="color:{tone};font-weight:700">{delta:+.1f} pt</span>'
            '</span></div>'
            '<div class="track" style="height:6px;background:var(--border);border-radius:999px;overflow:hidden">'
            f'<div style="height:100%;width:{b*100:.1f}%;background:var(--panel-2);border-radius:999px"></div>'
            f'<div style="height:100%;width:{a*100:.1f}%;background:{tone};border-radius:999px"></div>'
            '</div></div>'
        )
    return "\n".join(rows) or '<p class="muted">No dimension scores available.</p>'


def hbar_chart(items: list[tuple[str, float, str]], max_label: int = 28) -> str:
    if not items:
        return '<p class="muted">No data</p>'
    peak = max((_clamp(v, 0.0, float("inf")) for _, v, _ in items), default=0.0) or 1.0
    rows: list[str] = []
    for label, value, color in items:
        text = "" if label is None else str(label)
        num = int(value) if isinstance(value, (int, float)) else 0
        width = max(1.0, _clamp(num / peak) * 100.0)
        fill = _safe_color(color, PALETTE["accent"])
        rows.append(
            '<div class="hbar-row">'
            f'<span class="hbar-lbl" title="{esc(text)}">{esc(text[:max_label])}{chr(8230) if len(text) > max_label else ""}</span>'
            '<div class="hbar-track">'
            f'<div class="hbar" style="width:{width:.1f}%;background:{fill}"></div>'
            '</div>'
            f'<span class="hbar-num">{num:,}</span>'
            '</div>'
        )
    return "\n".join(rows)


def heatmap(matrix: list[list[float]], columns: list[str], labels: list[str]) -> str:
    columns = list(columns or [])
    labels = list(labels or [])
    matrix = list(matrix or [])
    if not matrix or not columns or not any(row for row in matrix):
        return '<p class="muted">No heatmap data available.</p>'
    n_cols = len(columns)
    n_rows = len(matrix)
    parts = [
        f'<div class="heatmap" style="--hm-cols:{n_cols}" role="group" '
        'aria-label="Missingness heatmap">',
        '<div class="hm-axis hm-corner" aria-hidden="true"></div>',
    ]
    for j, col in enumerate(columns):
        tip = esc(str(col))
        col_cls = "hm-start" if j == 0 else ("hm-end" if j == n_cols - 1 else "")
        parts.append(
            f'<div class="hm-axis hm-col {col_cls}" title="{tip}" data-tip="{tip}">'
            f"{tip}</div>"
        )
    for i, row in enumerate(matrix):
        row = list(row or [])
        row_label = str(labels[i]) if i < len(labels) else f"row {i + 1}"
        safe_row = esc(row_label)
        parts.append(f'<div class="hm-axis hm-row" title="{safe_row}">{safe_row}</div>')
        for j in range(n_cols):
            raw = row[j] if j < len(row) else 0.0
            value = _clamp(raw)
            col_name = str(columns[j])
            tip = esc(f"{row_label} \u00b7 {col_name} \u00b7 {pct(value)}")
            color = _heat_color(value)
            fg = _heat_text(color)
            align = "hm-start" if j < 2 else ("hm-end" if j >= n_cols - 2 else "")
            parts.append(
                f'<div class="hm-cell {align}" style="--hm-color:{color};color:{fg}" '
                f'data-tip="{tip}" title="{tip}" tabindex="0" '
                f'role="img" aria-label="{tip}">{pct(value)}</div>'
            )
    parts.append("</div>")
    parts.append(
        '<div class="hm-scale"><span>0%</span><div class="hm-scale-bar"></div>'
        "<span>100%</span></div>"
    )
    return "".join(parts)


def model_bars(benchmark: dict) -> str:
    benchmark = benchmark or {}
    bars = [
        ("raw_naive", "Naive on raw CSV", PALETTE["danger"],
         "currency strings, mixed dates, duplicate rows, missing sentinels"),
        ("clean", "CleanForge pipeline", PALETTE["success"],
         "canonicalised, deduplicated, leakage-safe preprocessing"),
        ("leakage_demo", "Leakage column (trap)", PALETTE["warning"],
         "internal_risk_score caught & blocked by guard"),
    ]
    rows: list[str] = []
    for key, title, color, note in bars:
        score = _clamp((benchmark.get(key) or {}).get("roc_auc", 0.0))
        fill = _safe_color(color, PALETTE["accent"])
        rows.append(
            f'<div class="model-row">'
            '<div class="model-head">'
            f"<strong>{esc(title)}</strong>"
            f'<span class="model-score" style="color:{fill}">{score:.4f}</span>'
            "</div>"
            '<div class="model-track" role="img" '
            f'aria-label="{esc(title)} ROC-AUC {score:.4f}">'
            f'<div class="model-bar" style="width:{score * 100:.1f}%;background:{fill}"></div>'
            "</div>"
            f'<div class="model-note">{esc(note)}</div>'
            "</div>"
        )
    return "\n".join(rows)


def _heat_color(value: float) -> str:
    v = _clamp(value)
    if v <= 0.5:
        return _mix_hex("#0f172a", PALETTE["accent"], v / 0.5)
    return _mix_hex(PALETTE["accent"], PALETTE["warning"], (v - 0.5) / 0.5)


def _mix_hex(a: str, b: str, t: float) -> str:
    t = _clamp(t)
    ar, ag, ab = int(a[1:3], 16), int(a[3:5], 16), int(a[5:7], 16)
    br, bg, bb = int(b[1:3], 16), int(b[3:5], 16), int(b[5:7], 16)
    r = round(ar + (br - ar) * t)
    g = round(ag + (bg - ag) * t)
    bl = round(ab + (bb - ab) * t)
    return f"#{r:02x}{g:02x}{bl:02x}"


def _heat_text(hex_color: str) -> str:
    r, g, b = (int(hex_color[i:i+2], 16) / 255 for i in (1, 3, 5))
    lin = lambda c: c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    lum = 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)
    return "#0f172a" if lum > 0.179 else "#ffffff"
