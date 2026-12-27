"""End-to-end orchestration: generate → clean → score → benchmark → report."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import pandas as pd

from .cleaning import CleanConfig, clean_dataframe
from .config import (
    AUDIT_CSV, CLEAN_CSV, LEAKAGE_COLUMN, MANIFEST_JSON, MISSING_SENTINELS,
    MODEL_JOBLIB, QUARANTINE_CSV, RAW_CSV, REPORT_HTML, SUMMARY_JSON,
    TARGET, TRUTH_CSV, ensure_dirs,
)
from .generator import generate_dataset
from .ml_prep import benchmark, fit_final_pipeline
from .quality import recovery_score, score_dataframe
from .report import build_report


def _events_to_dicts(audit: Any) -> list[dict[str, Any]]:
    if hasattr(audit, "events"):
        events = audit.events
    elif isinstance(audit, pd.DataFrame):
        events = audit.to_dict("records")
    else:
        events = list(audit)

    out: list[dict[str, Any]] = []
    for e in events:
        if hasattr(e, "__dict__"):
            row = dict(e.__dict__)
        else:
            row = dict(e)
        clean_row: dict[str, Any] = {}
        for k, v in row.items():
            if hasattr(v, "item"):
                try:
                    v = v.item()
                except (ValueError, AttributeError):
                    v = str(v)
            elif not isinstance(v, (list, dict, tuple, set)) and pd.isna(v):
                v = None
            clean_row[str(k)] = v
        out.append(clean_row)
    return out


def _raw_header_aligned(raw: pd.DataFrame, events: list[dict]) -> pd.DataFrame:
    renames = {
        e.get("before"): e.get("after")
        for e in events
        if e.get("rule") == "rename_header" and e.get("before") and e.get("after")
    }
    return raw.rename(columns={k: v for k, v in renames.items() if k in raw.columns})


def _aligned_sample(raw_view: pd.DataFrame, clean: pd.DataFrame, limit: int = 12) -> pd.DataFrame:
    if "customer_id" not in raw_view.columns or "customer_id" not in clean.columns:
        return raw_view.head(limit).reset_index(drop=True)
    ids = clean["customer_id"].astype(str).str.strip().str.upper().head(limit).tolist()
    key = raw_view["customer_id"].astype(str).str.strip().str.upper()
    picked = raw_view.loc[key.isin(ids)]
    order = {cid: i for i, cid in enumerate(ids)}
    picked = picked.assign(__order=picked["customer_id"].astype(str).str.strip().str.upper().map(order))
    return picked.sort_values("__order").drop(columns="__order").head(limit).reset_index(drop=True)


def _missing_heatmap(raw: pd.DataFrame, rows: int = 20, cols: int = 16) -> tuple[list[list[float]], list[str], list[str]]:
    sub = raw.head(rows)
    if sub.empty:
        return [], [], []

    def _is_missing(series: pd.Series) -> pd.Series:
        return series.astype(str).str.strip().str.lower().isin(MISSING_SENTINELS)

    col_stats: list[tuple[int, str, float]] = []
    for pos in range(sub.shape[1]):
        c = str(sub.columns[pos])
        mask = _is_missing(sub.iloc[:, pos])
        col_stats.append((pos, c, float(mask.mean())))
    ranked = sorted(col_stats, key=lambda kv: -kv[2])[:cols]
    matrix = []
    for i in range(len(sub)):
        row_vals = []
        for pos, c, _ in ranked:
            row_vals.append(1.0 if _is_missing(sub.iloc[:, pos]).iloc[i] else 0.0)
        matrix.append(row_vals)
    return matrix, [c for _, c, _ in ranked], [str(i + 1) for i in range(len(sub))]


def run_pipeline(input_csv: str | Path | None = None, generate: bool = True,
                 seed: int = 2026, config: CleanConfig | None = None) -> dict[str, Any]:
    """Run the complete CleanForge pipeline and write all deliverables."""
    ensure_dirs()
    cfg = config or CleanConfig()

    if generate or input_csv is None:
        gen = generate_dataset()
        raw = gen["raw"]
        truth = gen["truth"]
        manifest = gen["manifest"]
    else:
        input_csv = Path(input_csv)
        raw = pd.read_csv(input_csv, dtype=str, keep_default_na=False)
        truth = pd.read_csv(TRUTH_CSV) if TRUTH_CSV.exists() else pd.DataFrame()
        manifest = json.loads(MANIFEST_JSON.read_text(encoding="utf-8")) if MANIFEST_JSON.exists() else {"injected": {}}

    sha256 = hashlib.sha256()
    raw_path = Path(input_csv) if (input_csv and Path(input_csv).exists()) else RAW_CSV
    if raw_path.exists():
        sha256.update(raw_path.read_bytes())
    fingerprint = sha256.hexdigest()

    result = clean_dataframe(raw, cfg, target=TARGET)
    clean = result.clean

    q_before = score_dataframe(raw, target=TARGET)
    q_after = score_dataframe(clean, target=TARGET)
    recovery = recovery_score(result, truth, manifest) if not truth.empty else {}
    bm = benchmark(raw, clean, target=TARGET)
    final = fit_final_pipeline(clean, target=TARGET)

    events = _events_to_dicts(result.audit)
    stage_counts: dict[str, int] = {}
    for e in events:
        stage_counts[e["stage"]] = stage_counts.get(e["stage"], 0) + 1

    clean.to_csv(CLEAN_CSV, index=False)
    result.quarantine.to_csv(QUARANTINE_CSV, index=False)
    pd.DataFrame(events).to_csv(AUDIT_CSV, index=False)
    joblib.dump({
        "preprocessor": final["preprocessor"],
        "model": final["model"],
        "feature_names": final["feature_names"],
        "target": TARGET,
        "test_metrics": final["test_metrics"],
        "created_at": datetime.now(timezone.utc).isoformat(),
    }, MODEL_JOBLIB)

    raw_view = _raw_header_aligned(raw, events)
    hm_matrix, hm_cols, hm_labels = _missing_heatmap(raw)
    report_data = {
        "sha256": fingerprint,
        "rows_before": len(raw),
        "rows_after": len(clean),
        "quality_before": q_before,
        "quality_after": q_after,
        "recovery": recovery,
        "benchmark": bm,
        "manifest": manifest,
        "audit_events": events[:2000],
        "audit_total": len(events),
        "missing_matrix": hm_matrix,
        "missing_columns": hm_cols,
        "missing_labels": hm_labels,
        "stage_counts": stage_counts,
        "missing_report": result.missing_report,
        "canonical_maps": result.canonical_maps,
        "duplicate_report": result.duplicate_report,
        "dropped_columns": result.dropped_columns,
        "quarantine": result.quarantine,
        "feature_columns": final["feature_names"],
        "raw_sample": _aligned_sample(raw_view, clean),
        "clean_sample": clean.head(12),
    }
    build_report(report_data, REPORT_HTML)

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "sha256": fingerprint,
        "rows_before": len(raw),
        "rows_after": len(clean),
        "quarantined": len(result.quarantine),
        "quality_before": q_before["overall"],
        "quality_after": q_after["overall"],
        "quality_delta": q_after["overall"] - q_before["overall"],
        "quality_dimensions_before": q_before["dimensions"],
        "quality_dimensions_after": q_after["dimensions"],
        "benchmark": bm,
        "test_metrics": final["test_metrics"],
        "recovery": recovery,
        "audit_events": len(events),
        "stage_counts": stage_counts,
        "dropped_columns": result.dropped_columns,
        "duplicate_report": result.duplicate_report,
        "feature_count": len(final["feature_names"]),
        "outputs": {
            "clean_csv": str(CLEAN_CSV),
            "quarantine_csv": str(QUARANTINE_CSV),
            "audit_csv": str(AUDIT_CSV),
            "model": str(MODEL_JOBLIB),
            "report_html": str(REPORT_HTML),
        },
    }
    SUMMARY_JSON.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    return summary
