"""Quality scorecard and ground-truth recovery measurement."""
from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd
from dateutil import parser as date_parser
from sklearn.linear_model import LogisticRegression

from .cleaning import CleanResult, _is_missing_value, _norm_key


def _is_boolish(s: pd.Series) -> bool:
    try:
        vals = set(s.dropna().unique())
        return vals.issubset({0, 1, 0.0, 1.0, True, False})
    except Exception:
        return False


def _is_indicator(col: str) -> bool:
    return col.endswith("__was_missing") or col.endswith("__was_outlier")


def _is_textual(s: pd.Series) -> bool:
    return not pd.api.types.is_numeric_dtype(s)


def _missing_mask(df: pd.DataFrame) -> pd.DataFrame:
    return df.map(lambda v: v is None or (isinstance(v, float) and math.isnan(v)) or pd.isna(v))


def _numeric_series(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s, errors="coerce")


def _plain_numeric_mask(s: pd.Series, missing: pd.Series) -> np.ndarray:
    num = pd.to_numeric(s, errors="coerce")
    return (~missing & num.notna()).to_numpy()


def _format_conforming(s: pd.Series, kind: str, missing: pd.Series) -> np.ndarray:
    num = pd.to_numeric(s, errors="coerce")
    if kind == "date":
        parsed = s.map(lambda v: _parse_date_any(v))
        ok = parsed.notna()
        return (~missing & ok).to_numpy()
    elif kind == "money":
        ok = num.notna()
        return (~missing & ok).to_numpy()
    elif kind == "phone":
        ok = s.map(lambda v: bool(re.fullmatch(r"\d{10}", str(v).strip())))
        return (~missing & ok).to_numpy()
    return (~missing & num.notna()).to_numpy()


def _parse_date_any(value: Any) -> Any:
    if _is_missing_value(value):
        return pd.NaT
    try:
        return date_parser.parse(str(value), fuzzy=False)
    except Exception:
        return pd.NaT


def _severity(score: float) -> str:
    if score < 0.5:
        return "critical"
    if score < 0.7:
        return "high"
    if score < 0.85:
        return "medium"
    return "low"


def score_dataframe(df: pd.DataFrame, target: str | None = "churned") -> dict:
    rows = int(len(df))
    cols = int(len(df.columns))
    if rows == 0 or cols == 0:
        return {"overall": 0.0, "dimensions": {}, "issues": [], "column_stats": {}}

    missing = _missing_mask(df)
    total_cells = rows * cols
    missing_cells = int(missing.sum().sum())
    completeness = 1.0 - (missing_cells / total_cells) if total_cells else 0.0

    try:
        exact_dupes = int(df.duplicated().sum())
    except Exception:
        exact_dupes = 0
    uniqueness = 1.0 - (exact_dupes / rows) if rows else 0.0

    format_scores = {}
    seen_cols = set()
    for c in df.columns:
        if c in seen_cols:
            continue
        seen_cols.add(c)
        s = df[c]
        if isinstance(s, pd.DataFrame):
            s = s.iloc[:, 0]
        m = missing[c]
        if isinstance(m, pd.DataFrame):
            m = m.iloc[:, 0]
        if m.all():
            format_scores[c] = 0.0
            continue
        nonmissing = s[~m]
        if len(nonmissing) == 0:
            format_scores[c] = 0.0
            continue
        kind = "date" if "date" in c.lower() or "signup" in c.lower() else (
            "money" if "spend" in c.lower() or "amount" in c.lower() else (
                "phone" if "phone" in c.lower() or "contact" in c.lower() else "text")
        )
        conforming = _format_conforming(nonmissing, kind, m.loc[nonmissing.index] if hasattr(m, 'loc') else m)
        format_scores[c] = float(conforming.mean()) if len(conforming) else 0.0
    format_consistency = float(np.mean(list(format_scores.values()))) if format_scores else 0.0

    validity_score = 1.0
    validity_issues = 0
    email_re = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
    if "email" in df.columns:
        for v in df["email"]:
            if not _is_missing_value(v) and not email_re.match(str(v).strip()):
                validity_issues += 1
    if "phone" in df.columns:
        for v in df["phone"]:
            if not _is_missing_value(v) and len(re.sub(r"\D", "", str(v))) != 10:
                validity_issues += 1
    if "pincode" in df.columns:
        for v in df["pincode"]:
            if not _is_missing_value(v) and not re.fullmatch(r"\d{6}", str(v).strip()):
                validity_issues += 1
    total_checked = sum(1 for c in df.columns for v in df[c] if not _is_missing_value(v))
    if total_checked > 0:
        validity_score = 1.0 - (validity_issues / total_checked)

    logical_score = 1.0
    logical_issues = 0
    if "age" in df.columns:
        ages = pd.to_numeric(df["age"], errors="coerce")
        logical_issues += int(((ages < 18) | (ages > 75)).sum())
    if "discount_rate" in df.columns:
        dr = pd.to_numeric(df["discount_rate"], errors="coerce")
        logical_issues += int(((dr < 0) | (dr > 1)).sum())
    logical_score = max(0.0, 1.0 - (logical_issues / max(rows, 1)))

    numeric_outliers = 0
    numeric_checked = 0
    for c in df.select_dtypes(include=[np.number]).columns:
        if c == target or c.endswith("__was_missing"):
            continue
        s = pd.to_numeric(df[c], errors="coerce").dropna()
        if len(s) < 8:
            continue
        q1 = s.quantile(0.25)
        q3 = s.quantile(0.75)
        iqr = q3 - q1
        if iqr <= 0:
            continue
        lo = q1 - 1.5 * iqr
        hi = q3 + 1.5 * iqr
        numeric_outliers += int(((s < lo) | (s > hi)).sum())
        numeric_checked += len(s)
    outlier_freedom = 1.0 - (numeric_outliers / numeric_checked) if numeric_checked else 1.0

    dimensions = {
        "completeness": completeness,
        "uniqueness": uniqueness,
        "format_consistency": format_consistency,
        "validity": validity_score,
        "logical_consistency": logical_score,
        "outlier_freedom": outlier_freedom,
    }
    weights = {
        "completeness": 0.20, "uniqueness": 0.15, "format_consistency": 0.15,
        "validity": 0.20, "logical_consistency": 0.15, "outlier_freedom": 0.15,
    }
    overall = sum(dimensions[k] * weights[k] for k in weights)

    issues = []
    for c in df.columns:
        if c in seen_cols:
            continue
        m = missing[c]
        if isinstance(m, pd.DataFrame):
            m = m.iloc[:, 0]
        count = int(m.sum())
        if count > 0:
            issues.append({
                "severity": _severity(count / rows),
                "dimension": "completeness",
                "column": c,
                "count": count,
                "message": f"{count} missing cells",
            })
    for c in df.columns:
        if c in seen_cols:
            continue
        if format_scores.get(c, 1.0) < 1.0:
            issues.append({
                "severity": "medium",
                "dimension": "format_consistency",
                "column": c,
                "count": int((1.0 - format_scores[c]) * rows),
                "message": f"format inconsistencies in {c}",
            })

    column_stats = {}
    for c in df.columns:
        if c in seen_cols:
            continue
        mc = missing[c]
        if isinstance(mc, pd.DataFrame):
            mc = mc.iloc[:, 0]
        column_stats[c] = {
            "missing": int(mc.sum()),
            "missing_pct": float(mc.mean()),
        }

    return {
        "overall": overall,
        "dimensions": dimensions,
        "issues": issues,
        "column_stats": column_stats,
    }


def _audit_imputed_cells(audit: Any) -> set[tuple[str, str]]:
    imputed: set[tuple[str, str]] = set()
    for e in audit.events:
        if e.stage == "missing" and e.action == "fixed" and e.column:
            imputed.add((e.column, str(e.row_id)))
    return imputed


def _cells_equal(a: Any, b: Any, column: str) -> bool:
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    if isinstance(a, float) and math.isnan(a) and isinstance(b, float) and math.isnan(b):
        return True
    if column in ("monthly_spend", "discount_rate"):
        try:
            return abs(float(a) - float(b)) < 1e-6
        except Exception:
            return str(a) == str(b)
    return str(a) == str(b)


def _logistic_signal_auc(frame: pd.DataFrame, truth: pd.DataFrame, y: np.ndarray, seed: int = 42) -> float:
    feature_cols = [c for c in frame.columns if c not in ("churned", "customer_id", "internal_risk_score")
                    and not c.endswith("__was_missing") and not c.endswith("__was_outlier")]
    X = frame[feature_cols].copy()
    for c in X.columns:
        X[c] = pd.to_numeric(X[c], errors="coerce")
    X = X.fillna(X.median(numeric_only=True)).fillna(0)
    if X.shape[1] == 0:
        return 0.5
    model = LogisticRegression(max_iter=1000, random_state=seed)
    try:
        model.fit(X, y)
    except Exception as e:
        print(f"DEBUG: X.shape={X.shape}, X.columns={list(X.columns)[:10]}, y.shape={y.shape}")
        raise
    try:
        from sklearn.metrics import roc_auc_score
        return float(roc_auc_score(y, model.predict_proba(X)[:, 1]))
    except Exception:
        return 0.5


def recovery_score(result: CleanResult, truth: pd.DataFrame, manifest: dict | None = None,
                   target: str | None = "churned") -> dict:
    clean = result.clean
    audit = result.audit
    manifest = manifest or {}

    truth_idx = {str(r["customer_id"]): i for i, r in truth.iterrows()}
    clean_ids = clean["customer_id"].astype(str).tolist() if "customer_id" in clean.columns else []

    matched = 0
    total_cells = 0
    matching_cells = 0
    for cid in clean_ids:
        if cid in truth_idx:
            matched += 1
            t_row = truth.iloc[truth_idx[cid]]
            c_row = clean[clean["customer_id"].astype(str) == cid].iloc[0]
            for c in truth.columns:
                if c == "customer_id":
                    continue
                if c not in clean.columns:
                    continue
                total_cells += 1
                tv = t_row[c]
                cv = c_row[c]
                if _cells_equal(tv, cv, c):
                    matching_cells += 1

    cell_recovery = matching_cells / total_cells if total_cells else 0.0
    row_recall = matched / len(truth) if len(truth) else 0.0
    row_precision = matched / len(clean) if len(clean) else 0.0

    y = pd.to_numeric(truth["churned"], errors="coerce").fillna(0).astype(int).to_numpy()
    truth_auc = _logistic_signal_auc(truth, truth, y)

    clean_for_scoring = clean.drop(columns=[c for c in clean.columns if c.endswith("__was_missing")
                                            or c.endswith("__was_outlier")], errors="ignore")
    clean_for_scoring = clean_for_scoring.drop(columns=["internal_risk_score"], errors="ignore")
    y_clean = pd.to_numeric(clean_for_scoring["churned"], errors="coerce").fillna(0).astype(int).to_numpy()
    clean_auc = _logistic_signal_auc(clean_for_scoring, truth, y_clean)

    signal_preservation = clean_auc / truth_auc if truth_auc > 0 else 0.0

    leakage_caught = "internal_risk_score" in result.dropped_columns

    return {
        "cell_recovery_rate": cell_recovery,
        "row_recall": row_recall,
        "row_precision": row_precision,
        "leakage_caught": leakage_caught,
        "signal_preservation": signal_preservation,
        "defect_counts_by_family": manifest.get("injected", {}),
    }
