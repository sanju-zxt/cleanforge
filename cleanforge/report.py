"""Payload adapter for the CleanForge dashboard (assembly lives in dashboard/)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .dashboard import render_dashboard


def build_report(data: dict[str, Any], path: str | Path) -> Path:
    """Normalise the runner payload and write the standalone forensic dashboard."""
    payload = dict(data)
    payload.setdefault("audit_total", len(payload.get("audit_events", [])))
    payload.setdefault("missing_matrix", [])
    payload.setdefault("missing_columns", [])
    payload.setdefault("missing_labels", [])
    payload.setdefault("audit_events", [])
    payload.setdefault("stage_counts", {})
    payload.setdefault("missing_report", {})
    payload.setdefault("canonical_maps", {})
    payload.setdefault("duplicate_report", {})
    payload.setdefault("dropped_columns", {})
    payload.setdefault("feature_columns", [])
    payload.setdefault("manifest", {"injected": {}})
    return render_dashboard(payload, path)
