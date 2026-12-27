"""Forensic, deterministic 9-stage cleaning pipeline."""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from difflib import SequenceMatcher, get_close_matches
from typing import Any

import numpy as np
import pandas as pd
from dateutil import parser as date_parser

from .audit import AuditTrail


MISSING_SENTINELS = {"", "na", "n/a", "null", "none", "?", "-", "unknown", "nan", "nil"}
ZERO_WIDTH = {"\u200b", "\ufeff", "\u200c", "\u200d", "\u200e", "\u200f", "\u2060"}
SMART_QUOTES = {
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
    "\u2013": "-", "\u2014": "-", "\u2212": "-", "\xa0": " ",
}

CITY_CANONICAL = {
    "Bengaluru": ["bangalore", "bengalooru", "banglore", "bengaluru", "blr"],
    "Mumbai": ["bombay", "mumbai", "mum"],
    "Delhi": ["new delhi", "delhi", "ncr", "dilli"],
    "Hyderabad": ["hyderabad", "hyd", "hydrabad", "secunderabad"],
    "Chennai": ["chennai", "madras"],
    "Pune": ["pune", "poona"],
    "Kolkata": ["kolkata", "calcutta"],
    "Ahmedabad": ["ahmedabad", "amdavad", "ahmadabad"],
}
GENDER_CANONICAL = {
    "Male": ["m", "male", "man", "boy"],
    "Female": ["f", "female", "woman", "girl"],
    "Other": ["o", "other", "others", "non-binary", "nonbinary", "nb"],
}
PLAN_CANONICAL = {
    "Basic": ["basic", "bas", "bsc", "basic plan"],
    "Standard": ["standard", "std", "standrd", "standard plan"],
    "Premium": ["premium", "prm", "prem", "premium plan", "premimum"],
}

DEFAULT_CITY_PINCODE = {
    "Bengaluru": "560001", "Mumbai": "400001", "Delhi": "110001",
    "Hyderabad": "500001", "Chennai": "600001", "Pune": "411001",
    "Kolkata": "700001", "Ahmedabad": "380001",
}
DEFAULT_PINCODE_TO_CITY = {v: k for k, v in DEFAULT_CITY_PINCODE.items()}

NUMERIC_INT_COLS = ["age", "total_orders", "support_tickets", "last_active_days"]
NUMERIC_FLOAT_COLS = ["monthly_spend", "discount_rate"]
TEXT_COLS = ["full_name", "email", "customer_id"]
REFERENCE_DATE = datetime(2026, 12, 27).date()


@dataclass
class CleanConfig:
    fuzzy_threshold: float = 0.88
    outlier_method: str = "iqr"
    outlier_action: str = "winsorize"
    duplicate_policy: str = "merge"
    impute_missing: bool = True
    add_missing_indicators: bool = True
    quarantine_invalid: bool = True


@dataclass
class CleanResult:
    clean: pd.DataFrame
    quarantine: pd.DataFrame
    audit: AuditTrail
    profile_before: dict
    profile_after: dict
    canonical_maps: dict
    missing_report: dict
    duplicate_report: dict
    dropped_columns: dict
    row_lineage: pd.DataFrame


def _unique_labels(cols: Any) -> list[str]:
    seen: Counter = Counter()
    out: list[str] = []
    for c in cols:
        key = str(c)
        seen[key] += 1
        out.append(key if seen[key] == 1 else f"{key}__{seen[key]}")
    return out


def _is_missing_value(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    if isinstance(value, (pd.Timestamp, datetime)):
        return pd.isna(value)
    if isinstance(value, str):
        s = value.strip().lower()
        if s in MISSING_SENTINELS:
            return True
        return bool(re.fullmatch(r"(?:n/a|na|none)\s*\([^)]{1,30}\)", s))
    try:
        if pd.isna(value):
            return True
    except Exception:
        pass
    return False


def _norm_key(value: Any) -> str:
    if _is_missing_value(value):
        return ""
    return re.sub(r"\s+", " ", str(value).strip().lower())


def _row_id_for(df: pd.DataFrame, idx: Any) -> str:
    if "customer_id" in df.columns:
        v = df.at[idx, "customer_id"]
        if not _is_missing_value(v):
            s = str(v).strip()
            if s:
                return s
    raw = df.at[idx, "__cf_raw_index__"] if "__cf_raw_index__" in df.columns else idx
    return str(raw)


def _snake_case(name: str) -> str:
    s = unicodedata.normalize("NFKC", str(name))
    s = s.replace("\xa0", " ")
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r"\[[^\]]*\]", " ", s)
    s = s.replace("₹", " ").replace("$", " ").replace("€", " ")
    s = s.strip().lower()
    s = re.sub(r"[^a-z0-9]+", "_", s)
    s = re.sub(r"_+", "_", s).strip("_")
    return s or "col"


def _profile(df: pd.DataFrame, target: str | None = "churned") -> dict:
    rows = int(len(df))
    cols = int(len(df.columns))
    missing_cells = int(df.isna().sum().sum()) if cols else 0
    total_cells = rows * cols
    try:
        exact_dupes = int(df.duplicated().sum())
    except Exception:
        exact_dupes = 0
    dtypes = {c: str(df[c].dtype) for c in df.columns}
    numeric_outliers = 0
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
    invalid_formats = 0
    if "email" in df.columns:
        email_re = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
        for v in df["email"]:
            if not _is_missing_value(v) and not email_re.match(str(v).strip()):
                invalid_formats += 1
    if "phone" in df.columns:
        for v in df["phone"]:
            if not _is_missing_value(v) and len(re.sub(r"\D", "", str(v))) != 10:
                invalid_formats += 1
    if "pincode" in df.columns:
        for v in df["pincode"]:
            if not _is_missing_value(v) and not re.fullmatch(r"\d{6}", str(v).strip()):
                invalid_formats += 1
    return {
        "rows": rows, "columns": cols, "missing_cells": missing_cells,
        "missing_pct": float(missing_cells / total_cells) if total_cells else 0.0,
        "exact_duplicates": exact_dupes, "column_dtypes": dtypes,
        "numeric_outliers": numeric_outliers, "invalid_formats": invalid_formats,
    }


def _log_change(audit, counters, cap, *, stage, rule, column=None, row_id=None,
                before=None, after=None, confidence=1.0, detail="", action="fixed"):
    key = (stage, rule, column or "")
    n = counters.get(key, 0)
    counters[key] = n + 1
    if n < cap:
        audit.log(stage=stage, rule=rule, column=column, row_id=row_id,
                  before=before, after=after, confidence=confidence,
                  detail=detail, action=action)


def _emit_summary(audit, counters, cap, stage, rule, column, action="info", extra=""):
    n = counters.get((stage, rule, column), 0)
    if n == 0:
        return
    detail = f"total_changes={n}; logged_individual={min(n, cap)}"
    if extra:
        detail += f"; {extra}"
    audit.log(stage=stage, rule=rule, column=column, row_id=None,
              before=None, after=None, confidence=1.0, detail=detail, action=action)


def _sanitize_value(value: Any) -> tuple[Any, bool, str]:
    if not isinstance(value, str):
        return value, False, ""
    original = value
    s = unicodedata.normalize("NFKC", value)
    bits = []
    if s != value:
        bits.append("nfkc")
    s2 = "".join(ch for ch in s if ch not in ZERO_WIDTH)
    if s2 != s:
        bits.append("zero_width")
    s = s2
    s2 = "".join(SMART_QUOTES.get(ch, ch) for ch in s)
    if s2 != s:
        bits.append("smart_chars")
    s = s2
    s2 = re.sub(r"\s+", " ", s).strip()
    if s2 != s:
        bits.append("whitespace")
    s = s2
    if len(s) >= 2 and s[0] == s[-1] and s[0] in {"'", '"'}:
        s = s[1:-1].strip()
        bits.append("quote_trim")
    return s, (s != original), ",".join(bits)


def _build_alias_map(canonical: dict[str, list[str]]) -> dict[str, str]:
    out: dict[str, str] = {}
    for canon, aliases in canonical.items():
        out[_norm_key(canon)] = canon
        for a in aliases:
            out[_norm_key(a)] = canon
    return out


GENDER_ALIAS = _build_alias_map(GENDER_CANONICAL)
PLAN_ALIAS = _build_alias_map(PLAN_CANONICAL)
CITY_ALIAS = _build_alias_map(CITY_CANONICAL)
CANONICAL_SETS = {
    "gender": list(GENDER_CANONICAL.keys()),
    "plan": list(PLAN_CANONICAL.keys()),
    "city": list(CITY_CANONICAL.keys()),
}
ALIAS_MAPS = {"gender": GENDER_ALIAS, "plan": PLAN_ALIAS, "city": CITY_ALIAS}


def _parse_date_value(value: Any) -> tuple[str | None, str | None]:
    if _is_missing_value(value):
        return None, "missing"
    if isinstance(value, datetime):
        dt = value
        chosen = "datetime"
    elif isinstance(value, pd.Timestamp):
        if pd.isna(value):
            return None, "missing"
        dt = value.to_pydatetime()
        chosen = "timestamp"
    elif hasattr(value, "year") and hasattr(value, "month") and hasattr(value, "day") and not isinstance(value, str):
        dt = datetime(value.year, value.month, value.day)
        chosen = "date"
    elif isinstance(value, (int, float, np.integer, np.floating)) and not isinstance(value, bool):
        num = float(value)
        if 30000 <= num <= 60000:
            dt = datetime(1899, 12, 30) + pd.Timedelta(days=num)
            return dt.date().isoformat(), "excel_serial"
        if 20000101 <= num <= 20391231 and float(num).is_integer():
            try:
                return datetime.strptime(str(int(num)), "%Y%m%d").date().isoformat(), "yyyymmdd"
            except Exception:
                pass
        return None, "numeric_unparseable"
    else:
        s = str(value).strip()
        if _is_missing_value(s):
            return None, "missing"
        if re.fullmatch(r"\d{5}(?:\.0+)?", s):
            num = float(s)
            if 30000 <= num <= 60000:
                dt = datetime(1899, 12, 30) + pd.Timedelta(days=num)
                return dt.date().isoformat(), "excel_serial_str"
        if re.fullmatch(r"\d{8}", s):
            try:
                return datetime.strptime(s, "%Y%m%d").date().isoformat(), "yyyymmdd"
            except Exception:
                pass
        fmts = [
            "%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%d-%m-%Y", "%m-%d-%Y", "%m/%d/%Y",
            "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y", "%b %d %Y", "%B %d %Y",
            "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%d/%m/%y", "%m/%d/%y",
        ]
        dt = None
        chosen = None
        for fmt in fmts:
            try:
                dt = datetime.strptime(s, fmt)
                chosen = fmt
                break
            except Exception:
                continue
        if dt is None:
            dayfirst = True
            m = re.match(r"^\s*(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})", s)
            if m:
                first, second = int(m.group(1)), int(m.group(2))
                if first > 12 and second <= 12:
                    dayfirst = True
                elif second > 12 and first <= 12:
                    dayfirst = False
            try:
                dt = date_parser.parse(s, dayfirst=dayfirst, fuzzy=False)
                chosen = "dateutil"
            except Exception:
                try:
                    dt = date_parser.parse(s, dayfirst=not dayfirst, fuzzy=False)
                    chosen = "dateutil_alt"
                except Exception:
                    return None, "unparseable"
    if isinstance(dt, pd.Timestamp):
        dt = dt.to_pydatetime()
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    if dt.year < 1990 or dt.year > 2035:
        return None, f"out_of_range_year:{dt.year}"
    if dt.date() > datetime(2026, 12, 31).date():
        return None, f"future_date:{dt.date().isoformat()}"
    return dt.date().isoformat(), (chosen or "parsed")


def _parse_money(value: Any) -> tuple[float | None, str | None]:
    if _is_missing_value(value):
        return None, "missing"
    if isinstance(value, (int, float, np.integer, np.floating)) and not isinstance(value, bool):
        if isinstance(value, float) and math.isnan(value):
            return None, "missing"
        return round(float(value), 2), "numeric"
    raw = str(value).strip()
    if _is_missing_value(raw):
        return None, "missing"
    cleaned = raw
    for token in ("₹", "Rs.", "INR", "rs.", "$", "€", "£"):
        cleaned = cleaned.replace(token, "")
    cleaned = re.sub(r"\s+", "", cleaned)
    m = re.fullmatch(r"([+-]?\d+(?:\.\d+)?)([km])", cleaned.lower())
    if m:
        mult = 1000.0 if m.group(2) == "k" else 1000000.0
        return round(float(m.group(1)) * mult, 2), "compact"
    num_s = re.sub(r"[^0-9,.\-+]", "", cleaned)
    if num_s in {"", "-", "+", ".", ",", "-.", "+."}:
        return None, "unparseable"
    if "," in num_s and "." in num_s:
        if num_s.rfind(",") > num_s.rfind("."):
            num_s = num_s.replace(".", "").replace(",", ".")
        else:
            num_s = num_s.replace(",", "")
    elif "," in num_s:
        parts = num_s.split(",")
        if len(parts) == 2 and len(parts[1]) in (1, 2):
            num_s = num_s.replace(",", ".")
        else:
            num_s = num_s.replace(",", "")
    try:
        num = float(num_s)
    except Exception:
        return None, "unparseable"
    if not math.isfinite(num):
        return None, "nonfinite"
    return round(num, 2), "parsed"


def _parse_discount(value: Any) -> tuple[float | None, str | None]:
    if _is_missing_value(value):
        return None, "missing"
    if isinstance(value, (int, float, np.integer, np.floating)) and not isinstance(value, bool):
        num = float(value)
        if math.isnan(num):
            return None, "missing"
        if num > 1:
            return None, "out_of_range"
        return round(num, 3), "numeric"
    s = str(value).strip()
    if _is_missing_value(s):
        return None, "missing"
    pct = "%" in s
    s2 = s.replace("%", "").strip()
    try:
        num = float(s2.replace(",", "."))
    except Exception:
        return None, "unparseable"
    if pct:
        if num > 100:
            return None, "out_of_range"
        num = num / 100.0
    elif num > 1:
        return None, "out_of_range"
    return round(num, 3), "percent" if pct else "numeric"


def _parse_phone(value: Any) -> tuple[str | None, str | None]:
    if _is_missing_value(value):
        return None, "missing"
    s = str(value).strip()
    if _is_missing_value(s):
        return None, "missing"
    digits = re.sub(r"\D", "", s)
    if not digits:
        return None, "no_digits"
    if digits.startswith("0091"):
        digits = digits[4:]
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    elif len(digits) > 10 and digits.startswith("91"):
        digits = digits[-10:]
    if len(digits) != 10:
        return None, f"bad_length:{len(digits)}"
    if digits[0] not in "6789":
        return None, "bad_prefix"
    return digits, "normalized"


def _parse_int(value: Any) -> tuple[int | None, str | None]:
    if _is_missing_value(value):
        return None, "missing"
    if isinstance(value, bool):
        return int(value), "bool"
    if isinstance(value, (int, np.integer)):
        return int(value), "int"
    if isinstance(value, (float, np.floating)):
        f = float(value)
        if math.isnan(f):
            return None, "missing"
        return int(round(f)), "float"
    s = str(value).strip().replace(",", "").replace(" ", "")
    if _is_missing_value(s):
        return None, "missing"
    if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", s):
        return int(round(float(s))), "parsed"
    return None, "unparseable"


def _add_quarantine(q_rows: dict[int, list[str]], pos: int, reason: str) -> None:
    lst = q_rows.setdefault(pos, [])
    if reason not in lst:
        lst.append(reason)


def _stage_sanitize(work, audit, counters, cap):
    for col in list(work.columns):
        if col.startswith("__cf_"):
            continue
        if not (pd.api.types.is_object_dtype(work[col]) or pd.api.types.is_string_dtype(work[col])):
            continue
        for i in range(len(work)):
            val = work.at[i, col]
            new, changed, bits = _sanitize_value(val)
            if changed:
                work.loc[i, col] = new
                _log_change(audit, counters, cap, stage="sanitize", rule="unicode_sanitize",
                            column=col, row_id=_row_id_for(work, i), before=val, after=new,
                            confidence=1.0, detail=bits, action="fixed")
        _emit_summary(audit, counters, cap, "sanitize", "unicode_sanitize", col)


def _stage_headers(work, audit):
    used: set[str] = set()
    rename_map: dict[str, str] = {}
    for col in list(work.columns):
        if col.startswith("__cf_"):
            used.add(col)
            continue
        base = HEADER_ALIASES.get(_snake_case(col), _snake_case(col))
        name = base
        n = 2
        while name in used or (name in work.columns and name != col):
            name = f"{base}_{n}"
            n += 1
        used.add(name)
        if name != col:
            rename_map[col] = name
            audit.log(stage="headers", rule="rename_header", column=col,
                      row_id=None, before=col, after=name, confidence=1.0,
                      detail="canonical_snake_case", action="fixed")
    if rename_map:
        work.rename(columns=rename_map, inplace=True)


HEADER_ALIASES = {
    "plan_type": "plan",
    "risk_score": "internal_risk_score",
    "churned": "churned",
    "signup_date": "signup_date",
}


def _is_phone_like(v: Any) -> bool:
    s = str(v).strip()
    if "@" in s or "." in s or any(ch in s for ch in "₹$€£"):
        return False
    if not re.fullmatch(r"[+\d\s().-]+", s):
        return False
    digits = re.sub(r"\D", "", s)
    return 10 <= len(digits) <= 13


def _resolve_ambiguous_headers(work, audit):
    groups: dict[str, list[str]] = {}
    for col in work.columns:
        if col.startswith("__cf_"):
            continue
        base = re.sub(r"(?:__|[._])\d+$", "", col)
        groups.setdefault(base, []).append(col)
    ambiguous = [c for base, cols in groups.items()
                 if len(cols) > 1 or base in {"amount", "contact_info"} for c in cols]
    if not ambiguous:
        return
    role_finders = {
        "email": lambda v: "@" in str(v),
        "phone": _is_phone_like,
        "monthly_spend": lambda v: (_parse_money(v)[0] or 0) > 100 and not _is_phone_like(v),
        "discount_rate": lambda v: (
            "%" in str(v)
            or ((lambda d: d is not None and 0.0 <= d <= 1.0)(_parse_discount(v)[0])
                and (_parse_money(v)[0] or 0) <= 100)
        ),
    }
    priority = {"email": 0, "phone": 1, "monthly_spend": 2, "discount_rate": 3}
    scores: dict[tuple[str, str], float] = {}
    for col in ambiguous:
        vals = [v for v in work[col].tolist() if not _is_missing_value(v)]
        if not vals:
            continue
        for role, fn in role_finders.items():
            scores[(col, role)] = sum(1 for v in vals if fn(v)) / len(vals)
    ranked = sorted(
        ((score, -priority[role], col, role) for (col, role), score in scores.items()),
        reverse=True,
    )
    used_cols: set[str] = set()
    used_roles: set[str] = set()
    rename_map: dict[str, str] = {}
    for score, _, col, role in ranked:
        if score < 0.55 or col in used_cols or role in used_roles:
            continue
        if role in work.columns:
            continue
        used_cols.add(col)
        used_roles.add(role)
        if col != role:
            rename_map[col] = role
            audit.log(stage="headers", rule="infer_header_role", column=col,
                      row_id=None, before=col, after=role, confidence=round(score, 4),
                      detail="content_based_role_detection", action="fixed")
    if rename_map:
        work.rename(columns=rename_map, inplace=True)


def _coerce_single(col, value):
    if col == "customer_id":
        s = re.sub(r"\s+", "", str(value).strip().upper())
        m = re.search(r"(\d+)", s)
        if "CUST" in s and m:
            return f"CUST-{m.group(1).zfill(5)}", "customer_id_key"
        return s, "uppercase_strip"
    if col == "pincode":
        s = str(value).strip()
        digits = re.sub(r"\D", "", s)
        if 0 < len(digits) <= 6:
            return digits.zfill(6), "zero_pad"
        return None, "bad_pincode"
    if col == "churned":
        if isinstance(value, bool):
            return int(value), "bool"
        if isinstance(value, (int, np.integer)) and int(value) in (0, 1):
            return int(value), "int"
        if isinstance(value, (float, np.floating)) and float(value) in (0.0, 1.0):
            return int(value), "float"
        if isinstance(value, str):
            s = value.strip().lower()
            if s in {"0", "false", "no", "n", "f"}:
                return 0, "bool_str"
            if s in {"1", "true", "yes", "y", "t"}:
                return 1, "bool_str"
        return None, "invalid_target"
    if col == "signup_date":
        return _parse_date_value(value)
    if col == "monthly_spend":
        return _parse_money(value)
    if col == "discount_rate":
        return _parse_discount(value)
    if col == "phone":
        return _parse_phone(value)
    if col in NUMERIC_INT_COLS:
        return _parse_int(value)
    return None, "no_parser"


def _stage_coerce(work, audit, counters, cap, invalid_rows):
    for col in list(work.columns):
        if col.startswith("__cf_"):
            continue
        for i in range(len(work)):
            val = work.at[i, col]
            if isinstance(val, str) and _is_missing_value(val):
                work.loc[i, col] = np.nan
                _log_change(audit, counters, cap, stage="coerce", rule="missing_sentinel",
                            column=col, row_id=_row_id_for(work, i), before=val, after=None,
                            confidence=1.0, detail="normalized_to_nan", action="fixed")
        _emit_summary(audit, counters, cap, "coerce", "missing_sentinel", col)

    rules = {
        "signup_date": "coerce_date", "monthly_spend": "coerce_money",
        "discount_rate": "coerce_discount", "phone": "coerce_phone",
        "customer_id": "coerce_customer_id", "pincode": "coerce_pincode",
        "churned": "coerce_target",
    }
    for col in NUMERIC_INT_COLS:
        rules[col] = "coerce_int"

    for col, rule in rules.items():
        if col not in work.columns:
            continue
        changed = 0
        flagged = 0
        for i in range(len(work)):
            val = work.at[i, col]
            if _is_missing_value(val):
                continue
            row_id = _row_id_for(work, i)
            new, how = _coerce_single(col, val)
            if new is None:
                _log_change(audit, counters, cap, stage="coerce", rule=rule,
                            column=col, row_id=row_id, before=val, after=None,
                            confidence=0.0, detail=f"unparseable:{how}", action="flagged")
                flagged += 1
                if col == "signup_date":
                    _add_quarantine(invalid_rows, i, "invalid_signup_date")
                elif col == "phone":
                    _add_quarantine(invalid_rows, i, "invalid_phone")
                elif col == "churned":
                    _add_quarantine(invalid_rows, i, "invalid_target")
                elif col == "discount_rate":
                    _add_quarantine(invalid_rows, i, "invalid_discount")
                continue
            cast = str(new) if col in {"signup_date", "phone", "pincode", "customer_id"} else new
            if str(cast) != str(val) or type(cast) is not type(val):
                work.loc[i, col] = cast
                changed += 1
                _log_change(audit, counters, cap, stage="coerce", rule=rule,
                            column=col, row_id=row_id, before=val, after=cast,
                            confidence=1.0, detail=f"format:{how}", action="fixed")
        _emit_summary(audit, counters, cap, "coerce", rule, col,
                      extra=f"changed={changed}; flagged={flagged}")

    if "email" in work.columns:
        changed = 0
        for i in range(len(work)):
            val = work.at[i, "email"]
            if _is_missing_value(val) or "@" not in str(val):
                continue
            new = re.sub(r"\s*@\s*", "@", str(val).strip()).lower()
            if new != str(val):
                work.loc[i, "email"] = new
                changed += 1
                _log_change(audit, counters, cap, stage="coerce", rule="coerce_email",
                            column="email", row_id=_row_id_for(work, i), before=val,
                            after=new, confidence=1.0, detail="whitespace_at_sign",
                            action="fixed")
        _emit_summary(audit, counters, cap, "coerce", "coerce_email", "email",
                      extra=f"changed={changed}")


def _stage_canonicalize(work, audit, counters, cap, config, canonical_maps):
    for col in ("gender", "plan", "city"):
        if col not in work.columns:
            continue
        alias = ALIAS_MAPS[col]
        canon_list = CANONICAL_SETS[col]
        canon_keys = [_norm_key(c) for c in canon_list]
        variant_map: dict[str, str] = {}
        for i in range(len(work)):
            val = work.at[i, col]
            if _is_missing_value(val):
                continue
            key = _norm_key(val)
            if key in alias:
                canon, conf, rule = alias[key], 1.0, "canonicalize_alias"
            else:
                matches = get_close_matches(key, canon_keys, n=1, cutoff=config.fuzzy_threshold)
                if not matches:
                    _log_change(audit, counters, cap, stage="canonicalize",
                                rule="canonicalize_unmatched", column=col,
                                row_id=_row_id_for(work, i), before=val, after=None,
                                confidence=0.0, detail="no_canonical_match", action="flagged")
                    continue
                match = matches[0]
                canon = canon_list[canon_keys.index(match)]
                conf = float(SequenceMatcher(None, key, match).ratio())
                rule = "canonicalize_fuzzy"
            variant_map[str(val)] = canon
            if canon != str(val):
                work.loc[i, col] = canon
                _log_change(audit, counters, cap, stage="canonicalize", rule=rule,
                            column=col, row_id=_row_id_for(work, i), before=val,
                            after=canon, confidence=conf,
                            detail="alias" if rule.endswith("alias") else "fuzzy_match",
                            action="fixed")
        canonical_maps[col] = variant_map
        _emit_summary(audit, counters, cap, "canonicalize", "canonicalize_alias", col)
        _emit_summary(audit, counters, cap, "canonicalize", "canonicalize_fuzzy", col)
        _emit_summary(audit, counters, cap, "canonicalize", "canonicalize_unmatched", col,
                      action="flagged")


def _derive_city_pincode(work) -> tuple[dict[str, str], dict[str, str]]:
    pairs: dict[tuple[str, str], int] = {}
    for i in range(len(work)):
        city = work.at[i, "city"] if "city" in work.columns else None
        pin = work.at[i, "pincode"] if "pincode" in work.columns else None
        if _is_missing_value(city) or _is_missing_value(pin):
            continue
        city_s, pin_s = str(city), str(pin)
        if city_s not in CANONICAL_SETS["city"] or not re.fullmatch(r"\d{6}", pin_s):
            continue
        if DEFAULT_CITY_PINCODE.get(city_s) != pin_s and DEFAULT_PINCODE_TO_CITY.get(pin_s) != city_s:
            continue
        pairs[(city_s, pin_s)] = pairs.get((city_s, pin_s), 0) + 1
    city_counts: dict[str, dict[str, int]] = {}
    pin_counts: dict[str, dict[str, int]] = {}
    for (city, pin), cnt in pairs.items():
        city_counts.setdefault(city, {})[pin] = cnt
        pin_counts.setdefault(pin, {})[city] = cnt
    city_to_pin: dict[str, str] = {}
    for city, d in city_counts.items():
        total = sum(d.values())
        pin, cnt = max(d.items(), key=lambda kv: (kv[1], kv[0]))
        if cnt / total >= 0.5:
            city_to_pin[city] = pin
    pin_to_city: dict[str, str] = {}
    for pin, d in pin_counts.items():
        total = sum(d.values())
        city, cnt = max(d.items(), key=lambda kv: (kv[1], kv[0]))
        if cnt / total >= 0.5:
            pin_to_city[pin] = city
    for city, pin in DEFAULT_CITY_PINCODE.items():
        city_to_pin.setdefault(city, pin)
        pin_to_city.setdefault(pin, city)
    return city_to_pin, pin_to_city


def _stage_validate(work, audit, counters, cap, config, invalid_rows, target):
    city_to_pin, pin_to_city = _derive_city_pincode(work)
    email_re = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")

    for i in range(len(work)):
        row_id = _row_id_for(work, i)
        city = work.at[i, "city"] if "city" in work.columns else None
        pin = work.at[i, "pincode"] if "pincode" in work.columns else None
        city_ok = not _is_missing_value(city) and str(city) in CANONICAL_SETS["city"]
        pin_ok = not _is_missing_value(pin) and bool(re.fullmatch(r"\d{6}", str(pin)))
        if city_ok and not pin_ok and city_to_pin.get(str(city)):
            new = city_to_pin[str(city)]
            work.loc[i, "pincode"] = new
            _log_change(audit, counters, cap, stage="validate",
                        rule="repair_pincode_from_city", column="pincode",
                        row_id=row_id, before=pin, after=new, confidence=0.95,
                        detail=f"majority_map_for:{city}", action="fixed")
            pin_ok, pin = True, new
        if pin_ok and not city_ok and pin_to_city.get(str(pin)):
            new = pin_to_city[str(pin)]
            work.loc[i, "city"] = new
            _log_change(audit, counters, cap, stage="validate",
                        rule="repair_city_from_pincode", column="city",
                        row_id=row_id, before=city, after=new, confidence=0.95,
                        detail=f"majority_map_for:{pin}", action="fixed")
            city_ok, city = True, new
        if city_ok and pin_ok and str(pin) != city_to_pin.get(str(city)):
            expected = city_to_pin.get(str(city))
            if expected is not None:
                work.loc[i, "pincode"] = expected
                _log_change(audit, counters, cap, stage="validate",
                            rule="repair_pincode_from_city", column="pincode",
                            row_id=row_id, before=pin, after=expected,
                            confidence=0.95, detail=f"resolved_conflict;majority_map_for:{city}",
                            action="fixed")
            else:
                _add_quarantine(invalid_rows, i, "city_pincode_conflict")

    for i in range(len(work)):
        row_id = _row_id_for(work, i)
        if "age" in work.columns:
            v = work.at[i, "age"]
            if not _is_missing_value(v):
                try:
                    f = float(v)
                    if f < 18 or f > 75:
                        _add_quarantine(invalid_rows, i, "invalid_age")
                except Exception:
                    _add_quarantine(invalid_rows, i, "invalid_age")
        if "discount_rate" in work.columns:
            v = work.at[i, "discount_rate"]
            if not _is_missing_value(v):
                try:
                    f = float(v)
                    if f < 0 or f > 1:
                        _add_quarantine(invalid_rows, i, "invalid_discount")
                except Exception:
                    _add_quarantine(invalid_rows, i, "invalid_discount")
        for col in ("monthly_spend", "total_orders", "support_tickets", "last_active_days"):
            if col not in work.columns:
                continue
            v = work.at[i, col]
            if not _is_missing_value(v):
                try:
                    if float(v) < 0:
                        _add_quarantine(invalid_rows, i, f"negative_{col}")
                except Exception:
                    _add_quarantine(invalid_rows, i, f"invalid_{col}")
        if "email" in work.columns:
            v = work.at[i, "email"]
            if not _is_missing_value(v) and not email_re.match(str(v).strip()):
                _add_quarantine(invalid_rows, i, "invalid_email")
        if "signup_date" in work.columns and "last_active_days" in work.columns:
            d = work.at[i, "signup_date"]
            lad = work.at[i, "last_active_days"]
            if not _is_missing_value(d) and not _is_missing_value(lad):
                try:
                    signed = datetime.strptime(str(d), "%Y-%m-%d").date()
                    days = (REFERENCE_DATE - signed).days
                    if float(lad) > days:
                        _add_quarantine(invalid_rows, i, "last_active_exceeds_tenure")
                except Exception:
                    pass
        if target and target in work.columns and _is_missing_value(work.at[i, target]):
            _add_quarantine(invalid_rows, i, "missing_target")

    q_positions = {p for p, reasons in invalid_rows.items() if reasons and config.quarantine_invalid}
    q_df = work.loc[work["__cf_pos__"].isin(q_positions)].copy() if q_positions else work.iloc[0:0].copy()
    if len(q_df):
        q_df["__quarantine_reason"] = [
            "; ".join(invalid_rows[int(pos)]) for pos in q_df["__cf_pos__"]
        ]
        for _, qrow in q_df.iterrows():
            pos = int(qrow["__cf_pos__"])
            for reason in invalid_rows[pos]:
                audit.log(stage="validate", rule=f"quarantine_{reason}", column=None,
                          row_id=str(qrow["__cf_raw_index__"]), before=None, after=None,
                          confidence=1.0, detail=reason, action="quarantined")
    kept = work.loc[~work["__cf_pos__"].isin(q_positions)].copy().reset_index(drop=True)
    return q_df, kept


def _stage_missing(work, audit, counters, cap, config, missing_report, target):
    public_cols = [c for c in work.columns if not c.startswith("__cf_") and not c.endswith("__was_missing")]
    y = None
    if target and target in work.columns:
        ys = pd.to_numeric(work[target], errors="coerce")
        if set(ys.dropna().unique()).issubset({0, 1}) and ys.notna().sum() > 0:
            y = ys

    indicators: dict[str, pd.Series] = {}
    for col in public_cols:
        if col == target:
            continue
        mask = work[col].map(_is_missing_value)
        count = int(mask.sum())
        if count == 0:
            continue
        if config.add_missing_indicators:
            flag_col = f"{col}__was_missing"
            indicators[flag_col] = mask.astype(int)
            audit.log(stage="missing", rule="missing_indicator", column=flag_col,
                      row_id=None, before=None, after=count, confidence=1.0,
                      detail=f"1=missing in {col} before imputation", action="info")
        entry: dict[str, Any] = {
            "count": count,
            "pct": float(count / len(work)) if len(work) else 0.0,
            "strategy": "none",
            "mnar_likelihood": "MCAR-like",
            "mnar_score": 0.0,
            "target_corr": None,
            "top_feature_corr": None,
            "top_feature": None,
        }
        if count >= 5 and len(work) > count:
            ind = mask.astype(float)
            t_corr = 0.0
            if y is not None:
                try:
                    both = pd.concat([ind, y], axis=1).dropna()
                    if len(both) >= 5 and both.iloc[:, 0].std() > 0 and both.iloc[:, 1].std() > 0:
                        t_corr = float(both.iloc[:, 0].corr(both.iloc[:, 1]))
                except Exception:
                    t_corr = 0.0
            best_feat, best_r = None, 0.0
            for num_col in public_cols:
                if num_col in {col, target} or num_col.endswith("__was_missing"):
                    continue
                if not pd.api.types.is_numeric_dtype(work[num_col]):
                    continue
                try:
                    both = pd.concat([ind, work[num_col].astype(float)], axis=1).dropna()
                    if len(both) < 5 or both.iloc[:, 0].std() == 0 or both.iloc[:, 1].std() == 0:
                        continue
                    r = float(both.iloc[:, 0].corr(both.iloc[:, 1]))
                    if abs(r) > abs(best_r):
                        best_feat, best_r = num_col, r
                except Exception:
                    continue
            entry["target_corr"] = round(t_corr, 4)
            entry["top_feature_corr"] = round(best_r, 4) if best_feat else None
            entry["top_feature"] = best_feat
            entry["mnar_score"] = round(abs(t_corr), 4)
            if abs(t_corr) > 0.15:
                entry["mnar_likelihood"] = "MNAR-like"
            elif best_feat is not None and abs(best_r) > 0.15:
                entry["mnar_likelihood"] = "MAR-like"
            else:
                entry["mnar_likelihood"] = "MCAR-like"
        missing_report[col] = entry

    for flag_col, series in indicators.items():
        work[flag_col] = series

    if not config.impute_missing:
        return

    for col in public_cols:
        if col == target:
            continue
        mask = work[col].map(_is_missing_value)
        if not mask.any():
            continue
        if pd.api.types.is_numeric_dtype(work[col]):
            num = pd.to_numeric(work[col], errors="coerce")
            global_med = float(num.median()) if num.notna().any() else 0.0
            filled = pd.Series(np.nan, index=work.index, dtype=float)
            for group_col in ("plan", "city"):
                if group_col in work.columns:
                    group_med = num.groupby(work[group_col], dropna=False).transform("median")
                    filled = filled.where(~(filled.isna() & num.isna() & group_med.notna()), group_med)
            filled = filled.fillna(global_med)
            strategy = "group_median(plan,city)->global_median"
        elif col == "signup_date":
            valid = work.loc[~mask, col].dropna()
            mode = str(valid.mode().iloc[0]) if len(valid) else "2024-01-01"
            filled = pd.Series(mode, index=work.index, dtype=object)
            strategy = "mode_date"
        elif col == "pincode":
            if "city" in work.columns:
                modes = work.loc[~mask].groupby("city")["pincode"].agg(
                    lambda s: s.mode().iloc[0] if len(s.mode()) else None
                ).to_dict()
                fallback = str(work.loc[~mask, col].mode().iloc[0]) if (~mask).any() else "000000"
                filled = work[col].where(~mask, work["city"].map(modes).fillna(fallback))
            else:
                fallback = str(work.loc[~mask, col].mode().iloc[0]) if (~mask).any() else "000000"
                filled = work[col].where(~mask, fallback)
            strategy = "mode_pincode_by_city"
        elif col in ("gender", "plan", "city"):
            valid = work.loc[~mask, col].dropna()
            mode = str(valid.mode().iloc[0]) if len(valid) else "Unknown"
            filled = work[col].where(~mask, mode)
            strategy = "mode"
        else:
            missing_report[col]["strategy"] = "deferred_to_dedupe"
            continue
        for i in work.index[mask]:
            before = work.at[i, col]
            after = filled.at[i]
            if col in NUMERIC_INT_COLS:
                after = int(round(float(after)))
            elif col in NUMERIC_FLOAT_COLS:
                after = round(float(after), 3 if col == "discount_rate" else 2)
            elif pd.api.types.is_numeric_dtype(work[col]):
                after = float(after)
            work.loc[i, col] = after
            _log_change(audit, counters, cap,
                        stage="missing",
                        rule="impute_" + strategy.split("(")[0].split("->")[0],
                        column=col, row_id=_row_id_for(work, i), before=before, after=after,
                        confidence=0.6, detail=strategy, action="fixed")
        missing_report[col]["strategy"] = strategy
        _emit_summary(audit, counters, cap, "missing",
                      "impute_" + strategy.split("(")[0].split("->")[0], col)


def _cell_key(value: Any) -> str:
    if _is_missing_value(value):
        return "\x00"
    if isinstance(value, (int, float, np.integer, np.floating)) and not isinstance(value, bool):
        f = float(value)
        return f"{f:.6f}".rstrip("0").rstrip(".") if math.isfinite(f) else "\x00"
    return _norm_key(value)


def _completeness(row: pd.Series, cols: list[str]) -> int:
    return sum(0 if _is_missing_value(row[c]) else 1 for c in cols)


def _stage_dedupe(work, audit, counters, cap, config, duplicate_report, disposition):
    public_cols = [c for c in work.columns if not c.startswith("__cf_")]
    biz_cols = [c for c in public_cols if not c.endswith("__was_missing")]
    n = len(work)
    alive = set(range(n))
    pos_of = [int(p) for p in work["__cf_pos__"]]
    key_rows: dict[tuple[str, ...], list[int]] = {}
    for i in range(n):
        k = tuple(_cell_key(work.at[i, c]) for c in biz_cols)
        key_rows.setdefault(k, []).append(i)

    exact_count = 0
    for group in key_rows.values():
        for pos in group[1:]:
            disposition[pos_of[pos]] = "removed_duplicate"
            alive.discard(pos)
            exact_count += 1
            _log_change(audit, counters, cap, stage="dedupe", rule="dedupe_exact",
                        column=None, row_id=str(work.at[pos, "__cf_raw_index__"]),
                        before=group[0], after=group[0], confidence=1.0,
                        detail=f"identical_business_key_to_pos:{group[0]}", action="removed")
    _emit_summary(audit, counters, cap, "dedupe", "dedupe_exact", "row",
                  action="info", extra=f"removed={exact_count}")

    conflicts: list[dict[str, Any]] = []

    def merge_into(survivor, dup, rule, confidence, detail):
        for col in biz_cols:
            sv = work.at[survivor, col]
            dv = work.at[dup, col]
            s_miss = _is_missing_value(sv)
            d_miss = _is_missing_value(dv)
            if s_miss and not d_miss:
                work.loc[survivor, col] = dv
                _log_change(audit, counters, cap, stage="dedupe", rule="merge_fill",
                            column=col, row_id=str(work.at[survivor, "__cf_raw_index__"]),
                            before=sv, after=dv, confidence=confidence,
                            detail=f"filled_from_raw_index:{work.at[dup, '__cf_raw_index__']}",
                            action="fixed")
            elif not s_miss and d_miss:
                _log_change(audit, counters, cap, stage="dedupe", rule="merge_fill",
                            column=col, row_id=str(work.at[survivor, "__cf_raw_index__"]),
                            before=sv, after=sv, confidence=confidence,
                            detail=f"survivor_value_kept;dup_missing_from_raw_index:{work.at[dup, '__cf_raw_index__']}",
                            action="fixed")
            elif not s_miss and not d_miss and str(sv) != str(dv):
                conflicts.append({
                    "raw_index": str(work.at[dup, "__cf_raw_index__"]),
                    "survivor_raw_index": str(work.at[survivor, "__cf_raw_index__"]),
                    "column": col, "before": sv, "after": dv, "kept": sv, "rule": rule,
                })
                _log_change(audit, counters, cap, stage="dedupe", rule="duplicate_conflict",
                            column=col, row_id=str(work.at[survivor, "__cf_raw_index__"]),
                            before=dv, after=sv, confidence=confidence,
                            detail=f"conflict_with_raw_index:{work.at[dup, '__cf_raw_index__']}",
                            action="info")
        for col in public_cols:
            if col.endswith("__was_missing") and col[:-len("__was_missing")] in biz_cols:
                sv = int(work.at[survivor, col] or 0)
                dv = int(work.at[dup, col] or 0)
                work.loc[survivor, col] = max(sv, dv)
        disposition[pos_of[dup]] = "merged" if config.duplicate_policy == "merge" else "removed_duplicate"
        alive.discard(dup)
        _log_change(audit, counters, cap, stage="dedupe", rule=rule, column=None,
                    row_id=str(work.at[dup, "__cf_raw_index__"]),
                    before=str(work.at[dup, "__cf_raw_index__"]),
                    after=str(work.at[survivor, "__cf_raw_index__"]),
                    confidence=confidence, detail=detail,
                    action="removed" if disposition[pos_of[dup]] == "removed_duplicate" else "fixed")

    def cid_key(v: Any) -> str:
        if _is_missing_value(v):
            return ""
        s = re.sub(r"[^A-Z0-9]", "", str(v).upper())
        return "" if s.startswith("UNKNOWN") else s

    key_count = 0
    if "customer_id" in work.columns:
        groups: dict[str, list[int]] = {}
        for i in sorted(alive):
            k = cid_key(work.at[i, "customer_id"])
            if k:
                groups.setdefault(k, []).append(i)
        for k, group in groups.items():
            if len(group) < 2:
                continue
            group.sort(key=lambda p: (-_completeness(work.loc[p], biz_cols), p))
            survivor = group[0]
            for dup in group[1:]:
                if dup not in alive:
                    continue
                merge_into(survivor, dup, "dedupe_key", 1.0, f"same_customer_id:{k}")
                key_count += 1
    _emit_summary(audit, counters, cap, "dedupe", "dedupe_key", "customer_id",
                  action="info", extra=f"merged={key_count}")

    fuzzy_count = 0
    buckets: dict[str, set[int]] = {}

    def add_bucket(key, pos):
        if not key:
            return
        buckets.setdefault(key, set()).add(pos)

    for i in sorted(alive):
        email = _norm_key(work.at[i, "email"]) if "email" in work.columns else ""
        phone = _norm_key(work.at[i, "phone"]) if "phone" in work.columns else ""
        cid = cid_key(work.at[i, "customer_id"]) if "customer_id" in work.columns else ""
        add_bucket(email, i)
        add_bucket(phone, i)
        add_bucket(cid, i)

    parent = {i: i for i in range(n)}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    def signature(pos):
        parts = []
        for c in ("full_name", "email", "phone"):
            if c in work.columns:
                parts.append(_norm_key(work.at[pos, c]))
        return "|".join(parts)

    seen_pairs: set[tuple[int, int]] = set()
    for bkey, members in sorted(buckets.items()):
        if len(members) < 2 or len(members) > 60:
            continue
        ordered = sorted(members)
        for a_idx in range(len(ordered)):
            a = ordered[a_idx]
            if a not in alive:
                continue
            sig_a = signature(a)
            for b in ordered[a_idx + 1:]:
                if b not in alive or find(a) == find(b):
                    continue
                pair = (min(a, b), max(a, b))
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                ratio = SequenceMatcher(None, sig_a, signature(b)).ratio()
                if ratio >= max(config.fuzzy_threshold, 0.88):
                    union(a, b)
                    _log_change(audit, counters, cap, stage="dedupe", rule="dedupe_fuzzy",
                                column=None, row_id=str(work.at[b, "__cf_raw_index__"]),
                                before=str(work.at[a, "__cf_raw_index__"]),
                                after=str(work.at[b, "__cf_raw_index__"]),
                                confidence=round(ratio, 4),
                                detail=f"block:{bkey};combined_similarity", action="info")
    groups: dict[int, list[int]] = {}
    for i in sorted(alive):
        groups.setdefault(find(i), []).append(i)
    for group in groups.values():
        if len(group) < 2:
            continue
        group.sort(key=lambda p: (-_completeness(work.loc[p], biz_cols), p))
        survivor = group[0]
        for dup in group[1:]:
            if dup not in alive:
                continue
            merge_into(survivor, dup, "dedupe_fuzzy", config.fuzzy_threshold,
                       "fuzzy_similarity_above_threshold")
            fuzzy_count += 1
    _emit_summary(audit, counters, cap, "dedupe", "dedupe_fuzzy", "row",
                  action="info", extra=f"merged={fuzzy_count}")

    duplicate_report.update({
        "exact": exact_count, "key": key_count, "fuzzy": fuzzy_count,
        "merged": sum(1 for p, d in disposition.items() if d == "merged"),
        "conflicts": conflicts,
    })
    return work.loc[sorted(alive)].copy().reset_index(drop=True)


def _stage_outliers(work, audit, counters, cap, config, target):
    protected = {target, "age", "discount_rate", "pincode", "customer_id", "phone"}
    for col in list(work.columns):
        if col.startswith("__cf_") or col.endswith("__was_missing") or col.endswith("__was_outlier"):
            continue
        if col in protected or col is None:
            continue
        if not pd.api.types.is_numeric_dtype(work[col]):
            continue
        s = pd.to_numeric(work[col], errors="coerce")
        valid = s.dropna()
        if len(valid) < 8:
            continue
        if config.outlier_method == "mad":
            med = float(valid.median())
            mad = float((valid - med).abs().median())
            if mad <= 0:
                continue
            scale = 1.4826 * mad
            lo, hi = med - 3.5 * scale, med + 3.5 * scale
        else:
            q1 = float(valid.quantile(0.25))
            q3 = float(valid.quantile(0.75))
            iqr = q3 - q1
            if iqr <= 0:
                continue
            lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        out_mask = (s < lo) | (s > hi)
        count = int(out_mask.fillna(False).sum())
        if count == 0:
            continue
        if config.outlier_action == "flag":
            flag = f"{col}__was_outlier"
            work[flag] = out_mask.fillna(False).astype(int)
            audit.log(stage="outliers", rule="outlier_flag", column=col, row_id=None,
                      before=None, after=count, confidence=1.0,
                      detail=f"method={config.outlier_method};bounds=({lo:.4f},{hi:.4f});flagged={count}",
                      action="flagged")
            continue
        clipped = s.clip(lo, hi)
        for i in work.index[out_mask.fillna(False)]:
            before = s.at[i]
            after = float(clipped.at[i])
            if col in NUMERIC_INT_COLS:
                after = int(round(after))
            work.loc[i, col] = after
            _log_change(audit, counters, cap, stage="outliers", rule="winsorize",
                        column=col, row_id=_row_id_for(work, i), before=before,
                        after=after, confidence=0.9, detail=f"bounds=({lo:.4f},{hi:.4f})",
                        action="fixed")
        audit.log(stage="outliers", rule="winsorize_bounds", column=col, row_id=None,
                  before=None, after=None, confidence=1.0,
                  detail=f"method={config.outlier_method};lower={lo:.4f};upper={hi:.4f};clipped={count};logged_individual={min(count, cap)}",
                  action="info")


def _stage_leakage_guard(work, audit, dropped_columns, target):
    drop: list[str] = []
    reasons: dict[str, str] = {}
    n = len(work)
    y = None
    if target and target in work.columns:
        ys = pd.to_numeric(work[target], errors="coerce")
        if set(ys.dropna().unique()).issubset({0, 1}) and ys.notna().sum() > 0:
            y = ys
    protected = {"customer_id", "phone", "email", "full_name", "pincode", "signup_date",
                 "city", "gender", "plan", target}
    if y is not None:
        for col in list(work.columns):
            if col.startswith("__cf_") or col.endswith("__was_missing") or col.endswith("__was_outlier"):
                continue
            if col in protected or not pd.api.types.is_numeric_dtype(work[col]):
                continue
            r = float(pd.to_numeric(work[col], errors="coerce").corr(y))
            if math.isfinite(r) and abs(r) > 0.85:
                drop.append(col)
                reasons[col] = f"target_leakage:|pearson_r|={abs(r):.4f}>0.85"

    id_like_tokens = ("_id", "uuid", "guid", "token", "hash", "secret", "key")
    for col in list(work.columns):
        if col.startswith("__cf_") or col in protected or col in drop:
            continue
        if col.endswith("__was_missing") or col.endswith("__was_outlier"):
            continue
        nunique = int(work[col].nunique(dropna=True))
        uniqueness = nunique / n if n else 0.0
        name_hint = any(tok in col.lower() for tok in id_like_tokens)
        if name_hint and uniqueness > 0.90:
            drop.append(col)
            reasons[col] = f"near_unique_id_like:uniqueness={uniqueness:.4f}"
        elif n >= 50 and uniqueness > 0.98 and not pd.api.types.is_bool_dtype(work[col]):
            drop.append(col)
            reasons[col] = f"near_unique_id_like:uniqueness={uniqueness:.4f}"

    for col in dict.fromkeys(drop):
        dropped_columns[col] = reasons[col]
        audit.log(stage="leakage_guard", rule="drop_leakage", column=col,
                  row_id=None, before=None, after=None, confidence=1.0,
                  detail=reasons[col], action="dropped_column")
    if drop:
        work.drop(columns=list(dict.fromkeys(drop)), inplace=True)


def clean_dataframe(df, config: CleanConfig | None = None, target: str | None = "churned") -> CleanResult:
    """Forensic, deterministic 9-stage cleaning pipeline."""
    config = config or CleanConfig()
    cap = 200
    audit = AuditTrail()
    counters: dict[tuple[str, str, str], int] = {}
    before_frame = df.copy()
    before_frame.columns = _unique_labels(before_frame.columns)
    profile_before = _profile(before_frame, target)
    canonical_maps: dict[str, dict[str, str]] = {}
    missing_report: dict[str, dict[str, Any]] = {}
    duplicate_report: dict[str, Any] = {"exact": 0, "key": 0, "fuzzy": 0, "merged": 0, "conflicts": []}
    dropped_columns: dict[str, str] = {}
    invalid_rows: dict[int, list[str]] = {}

    work = df.reset_index(drop=True).copy()
    work.columns = _unique_labels(work.columns)
    text_like = {"pincode", "phone", "customer_id", "signup_date", "email",
                 "full_name", "city", "gender", "plan"}
    for col in work.columns:
        if not pd.api.types.is_numeric_dtype(work[col]) or col in text_like:
            work[col] = work[col].astype(object)
    raw_indices = list(df.index)
    work["__cf_pos__"] = list(range(len(work)))
    work["__cf_raw_index__"] = [str(x) for x in raw_indices]
    disposition: dict[int, str] = {i: "kept" for i in range(len(work))}

    _stage_sanitize(work, audit, counters, cap)
    _stage_headers(work, audit)
    _resolve_ambiguous_headers(work, audit)
    _stage_coerce(work, audit, counters, cap, invalid_rows)
    done = set(NUMERIC_INT_COLS + NUMERIC_FLOAT_COLS + ([target] if target else []))
    for col in NUMERIC_INT_COLS + NUMERIC_FLOAT_COLS + ([target] if target else []):
        if col in work.columns:
            work[col] = pd.to_numeric(work[col], errors="coerce")
    non_numeric = set(TEXT_COLS) | {"customer_id", "phone", "pincode", "signup_date"}
    for col in list(work.columns):
        if col.startswith("__cf_") or col in done or col in non_numeric:
            continue
        vals = [v for v in work[col].tolist() if not _is_missing_value(v)]
        if not vals:
            continue
        frac = sum(1 for v in vals if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", str(v).strip())) / len(vals)
        if frac >= 0.8:
            work[col] = pd.to_numeric(work[col], errors="coerce")
    _stage_canonicalize(work, audit, counters, cap, config, canonical_maps)
    quarantine, work = _stage_validate(work, audit, counters, cap, config, invalid_rows, target)
    for pos in quarantine["__cf_pos__"]:
        disposition[int(pos)] = "quarantined"
    _stage_missing(work, audit, counters, cap, config, missing_report, target)
    work = _stage_dedupe(work, audit, counters, cap, config, duplicate_report, disposition)
    _stage_outliers(work, audit, counters, cap, config, target)
    _stage_leakage_guard(work, audit, dropped_columns, target)

    for col, placeholder, rule in (
        ("email", "unknown@example.invalid", "impute_email_placeholder"),
        ("full_name", "Unknown", "impute_name_placeholder"),
        ("customer_id", None, "impute_customer_id_placeholder"),
        ("phone", "0000000000", "impute_phone_placeholder"),
    ):
        if col not in work.columns:
            continue
        for i in range(len(work)):
            if not _is_missing_value(work.at[i, col]):
                continue
            val = f"UNKNOWN-{int(work.at[i, '__cf_pos__']):05d}" if placeholder is None else placeholder
            work.loc[i, col] = val
            audit.log(stage="missing", rule=rule, column=col,
                      row_id=str(work.at[i, "__cf_raw_index__"]), before=None, after=val,
                      confidence=0.0, detail="unrecoverable_after_dedupe", action="flagged")

    for col in NUMERIC_INT_COLS:
        if col in work.columns:
            s = pd.to_numeric(work[col], errors="coerce").round()
            if s.notna().all():
                work[col] = s.astype("int64")
            else:
                work[col] = s
    if target and target in work.columns:
        s = pd.to_numeric(work[target], errors="coerce").round()
        if s.notna().all():
            work[target] = s.astype("int64")
        else:
            work[target] = s
    if "pincode" in work.columns:
        work["pincode"] = work["pincode"].map(lambda v: str(v) if not _is_missing_value(v) else "000000").astype(object)
    if "signup_date" in work.columns:
        work["signup_date"] = work["signup_date"].map(lambda v: str(v) if not _is_missing_value(v) else "2024-01-01").astype(object)

    clean = work.drop(columns=["__cf_pos__", "__cf_raw_index__"]).reset_index(drop=True)
    quarantine = quarantine.drop(columns=["__cf_pos__", "__cf_raw_index__"]).reset_index(drop=True)
    profile_after = _profile(clean, target)

    pos_to_clean = {int(work.at[i, "__cf_pos__"]): i for i in range(len(work))}
    lineage_rows = []
    for pos, raw_idx in enumerate(raw_indices):
        disp = disposition.get(pos, "kept")
        cidx = pos_to_clean.get(pos, None) if disp == "kept" else None
        lineage_rows.append({"raw_index": raw_idx, "clean_index": cidx, "disposition": disp})
    row_lineage = pd.DataFrame(lineage_rows, columns=["raw_index", "clean_index", "disposition"])

    audit.log(stage="summary", rule="pipeline_complete", column=None, row_id=None,
              before=profile_before["rows"], after=profile_after["rows"], confidence=1.0,
              detail=(f"quarantined={len(quarantine)};events={len(audit)};"
                      f"dropped={len(dropped_columns)}"), action="info")
    return CleanResult(
        clean=clean, quarantine=quarantine, audit=audit,
        profile_before=profile_before, profile_after=profile_after,
        canonical_maps=canonical_maps, missing_report=missing_report,
        duplicate_report=duplicate_report, dropped_columns=dropped_columns,
        row_lineage=row_lineage,
    )
