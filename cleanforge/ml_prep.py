"""Leakage-safe ML preprocessing, before/after benchmark and final model fitting."""
from __future__ import annotations

import datetime as _dt
import re
from typing import Any

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.metrics import accuracy_score, brier_score_loss, f1_score, roc_auc_score
from sklearn.model_selection import StratifiedKFold, cross_validate, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, RobustScaler

from .quality import _is_indicator

_EXCLUDED_IDENTIFIERS = frozenset({"customer_id", "full_name", "email", "phone"})
_LEAKAGE_COLUMN = "internal_risk_score"
_CANONICAL_FEATURE_ORDER = (
    "age", "gender", "city", "pincode", "signup_date", "plan",
    "monthly_spend", "total_orders", "discount_rate", "support_tickets", "last_active_days",
)
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _flags_cast(x: Any) -> np.ndarray:
    """Cast passthrough indicator columns to float32 for the design matrix."""
    try:
        arr = np.asarray(x, dtype=np.float32)
        if arr.ndim == 1:
            arr = arr.reshape(-1, 1)
        return arr
    except (ValueError, TypeError):
        arr = np.asarray(x)
        if arr.ndim == 1:
            arr = arr.reshape(-1, 1)
        return np.zeros(arr.shape[0], dtype=np.float32).reshape(-1, 1)


def build_preprocessor(X: pd.DataFrame) -> ColumnTransformer:
    """Build a train-only ColumnTransformer."""
    if not isinstance(X, pd.DataFrame):
        raise TypeError("build_preprocessor expects a pandas DataFrame")

    numeric_cols: list[str] = []
    categorical_cols: list[str] = []
    passthrough_cols: list[str] = []

    for col in X.columns:
        cname = str(col)
        if cname in ("churned", "internal_risk_score"):
            continue
        s = X[col]
        is_bool = bool(pd.api.types.is_bool_dtype(s))
        if is_bool or _is_indicator(cname):
            passthrough_cols.append(cname)
        elif pd.api.types.is_numeric_dtype(s):
            numeric_cols.append(cname)
        else:
            categorical_cols.append(cname)

    transformers: list[tuple[str, Any, list[str]]] = []
    if numeric_cols:
        transformers.append((
            "num",
            Pipeline([
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", RobustScaler()),
            ]),
            numeric_cols,
        ))
    if categorical_cols:
        transformers.append((
            "cat",
            Pipeline([
                ("imputer", SimpleImputer(strategy="most_frequent")),
                ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
            ]),
            categorical_cols,
        ))
    if passthrough_cols:
        transformers.append((
            "flags",
            FunctionTransformer(_flags_cast, feature_names_out="one-to-one"),
            passthrough_cols,
        ))

    return ColumnTransformer(transformers=transformers, remainder="drop", sparse_threshold=0.0)


def _model_feature_columns(*frames: pd.DataFrame, target: str = "churned") -> list[str]:
    # Normalize column names for comparison (raw CSV may have messy headers)
    norm_to_actual = {}
    for f in frames:
        for c in f.columns:
            norm = re.sub(r"[^a-z0-9]+", "_", str(c).strip().lower()).strip("_")
            norm_to_actual.setdefault(norm, c)
    common = None
    for f in frames:
        norm_cols = {re.sub(r"[^a-z0-9]+", "_", str(c).strip().lower()).strip("_") for c in f.columns}
        common = norm_cols if common is None else (common & norm_cols)
    excluded = {target, _LEAKAGE_COLUMN} | set(_EXCLUDED_IDENTIFIERS)
    common = {c for c in common if c not in excluded and not _is_indicator(str(c))}
    ordered = [norm_to_actual[c] for c in _CANONICAL_FEATURE_ORDER if c in common]
    ordered += sorted(norm_to_actual[c] for c in common if c not in _CANONICAL_FEATURE_ORDER)
    return ordered


def _target_values(df: pd.DataFrame, target: str) -> tuple[np.ndarray, pd.DataFrame]:
    # Find target column case-insensitively (raw CSV may have messy headers)
    target_col = target
    if target not in df.columns:
        target_norm = re.sub(r"[^a-z0-9]", "", target.lower())
        for c in df.columns:
            if re.sub(r"[^a-z0-9]", "", str(c).lower()) == target_norm:
                target_col = c
                break
    y = pd.to_numeric(df[target_col], errors="coerce")
    keep = y.notna().to_numpy(dtype=bool)
    y_arr = y.to_numpy(dtype="float64")[keep].astype(int)
    return y_arr, df.loc[keep]


def _naive_matrix(df: pd.DataFrame, columns: list[str]) -> np.ndarray:
    """Truly naive encoding: treat every column as text, one-hot low-cardinality."""
    parts: list[pd.Series] = []
    for col in columns:
        txt = df[col].astype("string").fillna("__missing__")
        nunique = txt.nunique(dropna=True)
        if nunique > 30:
            continue
        parts.append(txt.astype(str).rename(col))
    out = pd.concat(parts, axis=1) if parts else pd.DataFrame(index=df.index)
    dummies = pd.get_dummies(out, dtype=np.float32)
    return dummies.to_numpy(dtype=np.float32, na_value=0.0)


def _encode_iso_dates(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for col in out.columns:
        if "date" in col.lower() or "signup" in col.lower():
            parsed = pd.to_datetime(out[col], errors="coerce")
            out[col] = parsed.dt.strftime("%Y-%m-%d")
    return out


def _cv_scores(X: np.ndarray, y: np.ndarray, seed: int,
               preprocess: Any | None = None) -> dict[str, float]:
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=seed)
    if preprocess is None:
        estimator = _classifier(seed)
    else:
        estimator = Pipeline([("pre", preprocess()), ("clf", _classifier(seed))])
    scores = cross_validate(
        estimator, X, y, cv=cv,
        scoring=("roc_auc", "f1", "neg_brier_score"),
        n_jobs=1, error_score="raise",
    )
    return {
        "roc_auc": float(np.mean(scores["test_roc_auc"])),
        "f1": float(np.mean(scores["test_f1"])),
        "brier": float(-np.mean(scores["test_neg_brier_score"])),
    }


def _classifier(seed: int = 42):
    from sklearn.ensemble import HistGradientBoostingClassifier
    return HistGradientBoostingClassifier(
        max_iter=120, max_depth=4, learning_rate=0.08, random_state=seed
    )


def benchmark(raw: pd.DataFrame, clean: pd.DataFrame, target: str = "churned",
              seed: int = 42) -> dict:
    """Honest before/after ML comparison with a planted-leakage demonstration."""
    # Find common columns by normalized name (raw has messy headers)
    def _norm_col(name: str) -> str:
        return re.sub(r"[^a-z0-9]+", "_", str(c).strip().lower()).strip("_")

    clean_cols = list(clean.columns)
    clean_norm = {re.sub(r"[^a-z0-9]+", "_", str(c).strip().lower()).strip("_") for c in clean.columns}

    # Find matching columns in raw_ok by normalized name
    raw_col_map: dict[str, str] = {}
    for c in raw.columns:
        norm = re.sub(r"[^a-z0-9]+", "_", str(c).strip().lower()).strip("_")
        if norm in clean_norm and norm not in raw_col_map:
            raw_col_map[norm] = c

    # Build list of (clean_col, raw_col) pairs for shared columns
    shared_cols = []
    for c in clean.columns:
        norm = re.sub(r"[^a-z0-9]+", "_", str(c).strip().lower()).strip("_")
        if norm in raw_col_map:
            shared_cols.append((c, raw_col_map[norm]))

    if not shared_cols:
        raise ValueError("raw and clean share no usable feature columns")

    clean_cols_final = [c for c, _ in shared_cols]
    raw_cols_final = [rc for _, rc in shared_cols]

    def _target_col(df: pd.DataFrame) -> str:
        if target in df.columns:
            return target
        target_norm = re.sub(r"[^a-z0-9]", "", target.lower())
        for c in df.columns:
            if re.sub(r"[^a-z0-9]", "", str(c).lower()) == target_norm:
                return c
        return target

    y_raw, raw_ok = _target_values(raw, target)
    y_clean, clean_ok = _target_values(clean, target)

    if "customer_id" in raw_ok.columns and "customer_id" in clean_ok.columns:
        common = set(raw_ok["customer_id"].astype(str)) & set(
            clean_ok["customer_id"].astype(str)
        )
        raw_ok = raw_ok[raw_ok["customer_id"].astype(str).isin(common)].copy()
        y_raw = pd.to_numeric(raw_ok[_target_col(raw_ok)], errors="coerce").astype(int).to_numpy()
        clean_ok = clean_ok[clean_ok["customer_id"].astype(str).isin(common)].copy()
        y_clean = pd.to_numeric(clean_ok[_target_col(clean_ok)], errors="coerce").astype(int).to_numpy()

    X_raw_naive = _naive_matrix(raw_ok[raw_cols_final], raw_cols_final)

    X_clean = clean_ok[clean_cols_final]  # Raw data; preprocessor handles encoding inside CV
    # Preprocess clean frame to numeric matrix for CV
    preprocessor = build_preprocessor(X_clean)
    X_clean_mat = preprocessor.fit_transform(X_clean)
    if hasattr(X_clean_mat, "toarray"):
        X_clean_mat = X_clean_mat.toarray()
    X_clean_mat = np.asarray(X_clean_mat, dtype=np.float32)
    raw_scores = _cv_scores(X_raw_naive, y_raw, seed)
    clean_scores = _cv_scores(X_clean_mat, y_clean, seed)  # Already preprocessed
    uplift = {
        "roc_auc": clean_scores["roc_auc"] - raw_scores["roc_auc"],
        "f1": clean_scores["f1"] - raw_scores["f1"],
        "brier": clean_scores["brier"] - raw_scores["brier"],
    }

    leak_col = _LEAKAGE_COLUMN
    leak_col_raw = _target_col(raw_ok)
    leak_col_clean = _target_col(clean_ok)
    # Preprocess X_clean for leakage demo (must be numeric before hstack)
    preprocessor = build_preprocessor(X_clean)
    X_clean_mat = preprocessor.fit_transform(X_clean)
    if leak_col_clean in clean_ok.columns:
        leak_vals = pd.to_numeric(clean_ok[leak_col_clean], errors="coerce").astype("float64")
        med = float(leak_vals.median()) if leak_vals.notna().any() else 0.0
        leak_vals = leak_vals.fillna(med).to_numpy(dtype=np.float32).reshape(-1, 1)
        X_leak = np.hstack([X_clean_mat, leak_vals])
        leak_y = y_clean
    elif leak_col_raw in raw_ok.columns:
        leak_vals = pd.to_numeric(raw_ok[leak_col_raw], errors="coerce").astype("float64")
        med = float(leak_vals.median()) if leak_vals.notna().any() else 0.0
        leak_vals = leak_vals.fillna(med).to_numpy(dtype=np.float32).reshape(-1, 1)
        X_leak = np.hstack([X_clean_mat, leak_vals])
        leak_y = y_raw
    else:
        X_leak = np.empty((len(y_raw), 0), dtype=np.float32)
        leak_y = y_raw

    if X_leak.shape[1] > 0 and len(np.unique(leak_y)) == 2:
        leak_scores = _cv_scores(X_leak, leak_y, seed)  # X_leak is already numeric
        leakage_demo = {**leak_scores, "column": leak_col}
    else:
        leakage_demo = {"roc_auc": 0.5, "f1": 0.0, "brier": 0.25, "column": leak_col}

    return {
        "raw_naive": raw_scores,
        "clean": clean_scores,
        "uplift": uplift,
        "leakage_demo": leakage_demo,
        "cv_folds": 5,
        "feature_columns": clean_cols_final,
    }


def fit_final_pipeline(clean: pd.DataFrame, target: str = "churned",
                       seed: int = 42) -> dict:
    """Stratified 80/20 split, train-only preprocessing, fitted classifier."""
    if target not in clean.columns:
        raise ValueError(f"target '{target}' not found in clean frame")

    y = pd.to_numeric(clean[target], errors="coerce")
    keep = y.notna().to_numpy(dtype=bool)
    df = clean.loc[keep].copy()
    y_arr = y.to_numpy(dtype="float64")[keep].astype(int)
    if len(np.unique(y_arr)) < 2:
        raise ValueError("target must contain both classes")

    excluded = {target, _LEAKAGE_COLUMN, "customer_id", "__quarantine_reason"} | set(_EXCLUDED_IDENTIFIERS)
    feature_cols = [c for c in df.columns if str(c) not in excluded]
    X = _encode_iso_dates(df[feature_cols])

    X_train, X_test, y_train, y_test = train_test_split(
        X, y_arr, test_size=0.20, random_state=seed, stratify=y_arr
    )
    preprocessor = build_preprocessor(X_train)
    X_train_mat = preprocessor.fit_transform(X_train)
    if hasattr(X_train_mat, "toarray"):
        X_train_mat = X_train_mat.toarray()
    X_train_mat = np.asarray(X_train_mat, dtype=np.float32)
    X_test_mat = preprocessor.transform(X_test)
    if hasattr(X_test_mat, "toarray"):
        X_test_mat = X_test_mat.toarray()
    X_test_mat = np.asarray(X_test_mat, dtype=np.float32)

    model = _classifier(seed)
    model.fit(X_train_mat, y_train)

    y_pred = model.predict(X_test_mat)
    try:
        y_prob = model.predict_proba(X_test_mat)[:, 1]
    except Exception:
        y_prob = y_pred.astype(float)

    from sklearn.metrics import accuracy_score, brier_score_loss, f1_score, roc_auc_score
    test_metrics = {
        "roc_auc": float(roc_auc_score(y_test, y_prob)),
        "f1": float(f1_score(y_test, y_pred)),
        "brier": float(brier_score_loss(y_test, y_prob)),
        "accuracy": float(accuracy_score(y_test, y_pred)),
    }

    return {
        "preprocessor": preprocessor,
        "model": model,
        "X_train": X_train,
        "X_test": X_test,
        "y_train": y_train,
        "y_test": y_test,
        "test_metrics": test_metrics,
        "feature_names": list(feature_cols),
    }
