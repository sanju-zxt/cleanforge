"""Paths and constants shared across the CleanForge pipeline."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("CLEANFORGE_DATA_DIR", ROOT / "data"))
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
REPORTS_DIR = DATA_DIR / "reports"

RAW_CSV = RAW_DIR / "messy_customers.csv"
TRUTH_CSV = RAW_DIR / "ground_truth.csv"
MANIFEST_JSON = RAW_DIR / "corruption_manifest.json"

CLEAN_CSV = PROCESSED_DIR / "clean_customers.csv"
QUARANTINE_CSV = PROCESSED_DIR / "quarantine.csv"
AUDIT_CSV = PROCESSED_DIR / "audit_log.csv"
MODEL_JOBLIB = PROCESSED_DIR / "model_pipeline.joblib"

REPORT_HTML = REPORTS_DIR / "forensic_report.html"
SUMMARY_JSON = REPORTS_DIR / "summary.json"

TARGET = "churned"
LEAKAGE_COLUMN = "internal_risk_score"
SEED = 2026

CANONICAL_CITIES = (
    "Bengaluru", "Mumbai", "Delhi", "Hyderabad",
    "Chennai", "Pune", "Kolkata", "Ahmedabad",
)
CANONICAL_GENDERS = ("Male", "Female", "Other")
CANONICAL_PLANS = ("Basic", "Standard", "Premium")

MISSING_SENTINELS = frozenset({
    "", "na", "n/a", "null", "none", "?", "-", "unknown", "nan", "nil", "<na>",
})


def ensure_dirs() -> None:
    """Create all output directories (idempotent)."""
    for directory in (RAW_DIR, PROCESSED_DIR, REPORTS_DIR):
        directory.mkdir(parents=True, exist_ok=True)
