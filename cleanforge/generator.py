"""Deterministic ground-truth + forensically messy CSV generator for CleanForge.

The clean table follows the frozen 17-column schema in CONTRACT.md. A copy of
that table is then corrupted with 14 independent defect families. Every
transformation is driven by a single numpy Generator seeded from cfg.seed so
repeated calls with the same seed are byte-for-byte identical.
"""
from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

__all__ = ["generate_dataset", "CITIES", "CITY_TO_PINCODE", "CANONICAL_COLUMNS"]

PROJECT_ROOT = Path(__file__).resolve().parent.parent

CANONICAL_COLUMNS: list[str] = [
    "customer_id", "full_name", "email", "phone", "age", "gender", "city",
    "pincode", "signup_date", "plan", "monthly_spend", "total_orders",
    "discount_rate", "support_tickets", "last_active_days", "internal_risk_score",
    "churned",
]

CITIES: list[str] = [
    "Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune", "Kolkata",
    "Ahmedabad",
]

CITY_TO_PINCODE: dict[str, str] = {
    "Bengaluru": "560001", "Mumbai": "400001", "Delhi": "110001",
    "Hyderabad": "500001", "Chennai": "600001", "Pune": "411001",
    "Kolkata": "700001", "Ahmedabad": "380001",
}
PINCODE_TO_CITY: dict[str, str] = {v: k for k, v in CITY_TO_PINCODE.items()}

GENDER_ALIASES: dict[str, str] = {
    "M": "Male", "F": "Female", "Male": "Male", "Female": "Female",
    "male": "Male", "MALE": "Male", "Man": "Male", "Woman": "Female",
    "O": "Other", "Other": "Other", "other": "Other",
}
PLAN_ALIASES: dict[str, str] = {
    "basic": "Basic", "Basic": "Basic", "STD": "Standard",
    "Standard": "Standard", "Premium": "Premium", "premium": "Premium",
    "PRM": "Premium",
}
CITY_ALIASES: dict[str, str] = {
    "Bangalore": "Bengaluru", "Bengalooru": "Bengaluru", "Bengaluru": "Bengaluru",
    "Bombay": "Mumbai", "Mumbai": "Mumbai", "Delhi": "Delhi",
    "New Delhi": "Delhi", "Hyderabad": "Hyderabad", "Chennai": "Chennai",
    "Pune": "Pune", "Kolkata": "Kolkata", "Calcutta": "Kolkata",
    "Ahmedabad": "Ahmedabad",
}

CITY_TYPOS: dict[str, list[str]] = {
    "Bengaluru": ["Bengalru", "Bangaluru"],
    "Mumbai": ["Mumbi", "Mumbaii"],
    "Delhi": ["Dellhi", "Delh"],
    "Hyderabad": ["Hyderbad", "Hyderabed"],
    "Chennai": ["Chenni", "Chennaii"],
    "Pune": ["Punee", "Paune"],
    "Kolkata": ["Kolkatah", "Kolkatae"],
    "Ahmedabad": ["Ahmedbad", "Ahmedabed"],
}
PLAN_TYPOS: dict[str, list[str]] = {
    "Basic": ["Basc", "Basi"],
    "Standard": ["Standrd", "Standar"],
    "Premium": ["Preium", "Pemium"],
}
GENDER_TYPOS: dict[str, list[str]] = {
    "Male": ["Malee", "Maale"],
    "Female": ["Femalle", "Femal"],
    "Other": ["Othe", "Othr"],
}

MESSY_HEADERS: dict[str, str] = {
    "full_name": "Full Name", "email": "Contact Info", "phone": "Contact Info",
    "signup_date": "Signup Date", "monthly_spend": "Amount",
    "discount_rate": "Amount", "plan": "Plan Type", "churned": "Churned?",
    "internal_risk_score": "Risk Score",
}

MISSING_SENTINELS: list[str] = ["", "NA", "N/A", "null", "None", "?", "-", "unknown", "   "]
SIGNUP_MIN = date(2022, 1, 1)
SIGNUP_MAX = date(2025, 6, 30)
REFERENCE_DATE = date(2026, 12, 27)
EXCEL_EPOCH = date(1899, 12, 30)

FIRST_NAMES = [
    "Aarav", "Abhishek", "Aditya", "Aisha", "Akash", "Amit", "Ananya", "Anirudh",
    "Anjali", "Arjun", "Arpita", "Ayush", "Bhavna", "Charan", "Devika", "Dhruv",
    "Divya", "Gaurav", "Harsh", "Ishita", "Kabir", "Kavya", "Kiran", "Kritika",
    "Lakshmi", "Lohith", "Madhav", "Meera", "Nikhil", "Nisha", "Pooja", "Pranav",
    "Priya", "Rahul", "Rhea", "Rohan", "Saanvi", "Sahana", "Samarth", "Sanya",
    "Saurabh", "Shreya", "Siddharth", "Sneha", "Soham", "Tanvi", "Varun", "Veda",
    "Vikram", "Yash", "Zoya",
]
LAST_NAMES = [
    "Agarwal", "Bhat", "Chandra", "Desai", "Gowda", "Gupta", "Hegde", "Iyer",
    "Joshi", "Kapoor", "Kulkarni", "Kumar", "Mehta", "Menon", "Nair", "Patel",
    "Rao", "Reddy", "Shah", "Sharma", "Shetty", "Singh", "Srinivasan", "Verma",
]
EMAIL_DOMAINS = ["example.com", "mail.in", "proton.me", "outlook.com", "gmail.com"]


def _cfg_get(cfg: Any, name: str, default: Any) -> Any:
    if cfg is None:
        return default
    if isinstance(cfg, dict):
        return cfg.get(name, default)
    return getattr(cfg, name, default)


def _raw_dir(cfg: Any) -> Path:
    root = PROJECT_ROOT.resolve()
    candidate = _cfg_get(cfg, "raw_dir", None) or _cfg_get(cfg, "data_raw_dir", None)
    if candidate is not None:
        path = Path(candidate)
        if not path.is_absolute():
            path = root / path
    else:
        data_dir = Path(_cfg_get(cfg, "data_dir", "data"))
        if not data_dir.is_absolute():
            data_dir = root / data_dir
        path = data_dir / "raw" if data_dir.name != "raw" else data_dir
    path = path.resolve()
    if not path.is_relative_to(root):
        path = root / "data" / "raw"
    return path


def _standardize(x: np.ndarray) -> np.ndarray:
    return (x - x.mean()) / (x.std() + 1e-9)


def _generate_truth(n_rows: int, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = np.arange(n_rows)

    age = rng.integers(18, 76, n_rows)
    gender = rng.choice(["Male", "Female", "Other"], n_rows, p=[0.48, 0.48, 0.04])
    city = rng.choice(CITIES, n_rows, p=[0.22, 0.18, 0.15, 0.12, 0.10, 0.09, 0.08, 0.06])
    pincode = np.array([CITY_TO_PINCODE[c] for c in city], dtype=object)
    plan = rng.choice(["Basic", "Standard", "Premium"], n_rows, p=[0.45, 0.35, 0.20])

    signup_offsets = rng.integers(0, (SIGNUP_MAX - SIGNUP_MIN).days + 1, n_rows)
    signup_dates = [SIGNUP_MIN + timedelta(days=int(o)) for o in signup_offsets]
    days_since_signup = np.array([(REFERENCE_DATE - d).days for d in signup_dates])

    spend_base = np.select(
        [plan == "Basic", plan == "Standard"],
        [1450.0, 3800.0], default=7300.0,
    )
    monthly_spend = np.round(np.clip(rng.normal(spend_base, spend_base * 0.26), 499.0, 9999.0), 2)
    order_lambda = 8.0 + 22.0 * (monthly_spend - 499.0) / (9999.0 - 499.0)
    total_orders = np.clip(rng.poisson(order_lambda), 0, 60)
    discount_rate = np.round(np.clip(rng.beta(2.0, 8.0, n_rows), 0.0, 0.40), 3)
    support_tickets = np.clip(rng.poisson(2.0 + 0.15 * np.sqrt(total_orders)), 0, 12)
    raw_active = np.clip(rng.exponential(45.0, n_rows), 0, 180).astype(int)
    last_active_days = np.minimum(raw_active, np.maximum(days_since_signup, 0))

    plan_effect = np.select([plan == "Basic", plan == "Standard"], [-0.40, 0.05], default=0.45)
    city_effect = np.array(
        [{"Bengaluru": -0.06, "Mumbai": 0.08, "Delhi": 0.14, "Hyderabad": -0.12,
          "Chennai": -0.04, "Pune": -0.10, "Kolkata": 0.12, "Ahmedabad": 0.02}[c]
         for c in city]
    )
    logit = (
        -0.55
        + 0.62 * _standardize(monthly_spend)
        + 0.42 * _standardize(total_orders.astype(float))
        + 0.66 * _standardize(support_tickets.astype(float))
        + 0.78 * _standardize(last_active_days.astype(float))
        - 0.34 * _standardize(discount_rate)
        + 0.18 * _standardize(age.astype(float))
        + plan_effect
        + city_effect
        + rng.normal(0.0, 0.70, n_rows)
    )
    churn_prob = 1.0 / (1.0 + np.exp(-np.clip(logit, -30, 30)))
    churned = (rng.random(n_rows) < churn_prob).astype(int)

    internal_risk_score = np.round(
        np.clip(0.06 + 0.88 * churned + rng.normal(0.0, 0.26, n_rows), 0.0, 1.0), 3
    )

    customer_ids = [f"CUST-{i + 1:05d}" for i in idx]
    used_names: set[str] = set()
    names: list[str] = []
    emails: list[str] = []
    for i in range(n_rows):
        for _ in range(200):
            words = [str(rng.choice(FIRST_NAMES)), str(rng.choice(LAST_NAMES))]
            if rng.random() < 0.25:
                words.insert(1, str(rng.choice(LAST_NAMES)))
            full_name = " ".join(words)
            if full_name not in used_names:
                used_names.add(full_name)
                break
        else:
            full_name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)} {i + 1}"
            used_names.add(full_name)
        names.append(full_name)
        handle = full_name.lower().replace(" ", ".")
        emails.append(f"{handle}{i + 1}@{EMAIL_DOMAINS[i % len(EMAIL_DOMAINS)]}")

    phones: list[str] = []
    seen_phones: set[str] = set()
    for _ in range(n_rows):
        p = str(int(rng.integers(6000000000, 10000000000)))
        if p not in seen_phones:
            seen_phones.add(p)
            phones.append(p)

    return pd.DataFrame(
        {
            "customer_id": customer_ids, "full_name": names, "email": emails,
            "phone": phones, "age": age, "gender": gender, "city": city,
            "pincode": pincode, "signup_date": [d.isoformat() for d in signup_dates],
            "plan": plan, "monthly_spend": monthly_spend, "total_orders": total_orders,
            "discount_rate": discount_rate, "support_tickets": support_tickets,
            "last_active_days": last_active_days, "internal_risk_score": internal_risk_score,
            "churned": churned,
        },
        columns=CANONICAL_COLUMNS,
    )


def _format_date(d: date, style: str) -> str:
    if style == "iso":
        return d.isoformat()
    if style == "dmy_slash":
        return d.strftime("%d/%m/%Y")
    if style == "mdy_dash":
        return d.strftime("%m-%d-%Y")
    if style == "d_mon_y":
        return d.strftime("%d %b %Y")
    if style == "mon_d_y":
        return d.strftime("%b %d, %Y")
    if style == "excel":
        return str((d - EXCEL_EPOCH).days)
    raise ValueError(f"unknown date style: {style}")


def _format_money(value: float, style: str) -> str:
    if style == "indian":
        s = f"{abs(value):,.2f}"
        if "," in s:
            head, tail = s.rsplit(",", 1)
            parts = head.split(",")
            if len(parts) >= 2:
                s = ",".join(parts[:-1]) + "," + parts[-1] + "," + tail
        return ("-" if value < 0 else "") + "₹" + s
    if style == "usd":
        return ("-" if value < 0 else "") + "$" + f"{abs(value):,.2f}"
    if style == "european":
        s = f"{abs(value):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        return ("-" if value < 0 else "") + s
    if style == "k":
        return ("-" if value < 0 else "") + f"{abs(value) / 1000.0:.6f}".rstrip("0").rstrip(".") + "k"
    if style == "m":
        return ("-" if value < 0 else "") + f"{abs(value) / 1_000_000.0:.8f}".rstrip("0").rstrip(".") + "M"
    if style == "spaced_plain":
        return f"  {value:.2f}  "
    return f"{value:.2f}"


def _format_phone(p: str, style: str) -> str:
    if style == "e164":
        return f"+91 {p[:5]} {p[5:]}"
    if style == "plain":
        return p
    if style == "paren":
        return f"({p[:3]}) {p[3:6]}-{p[6:]}"
    if style == "leading_zero":
        return "0" + p
    if style == "dash":
        return f"{p[:5]}-{p[5:]}"
    return p


class _Corruptor:
    def __init__(self, truth: pd.DataFrame, rng: np.random.Generator):
        self.truth = truth
        self.rng = rng
        self.rows: list[dict[str, Any]] = []
        self.truth_indices: list[int | None] = []
        self.claimed: set[tuple[int, str]] = set()
        self.injected: Counter[str] = Counter()
        self._last_excel_date = (SIGNUP_MAX - EXCEL_EPOCH).days

        for rec in truth.to_dict("records"):
            row = {col: str(rec[col]) for col in CANONICAL_COLUMNS}
            row["age"] = str(int(rec["age"]))
            row["monthly_spend"] = f"{rec['monthly_spend']:.2f}"
            row["discount_rate"] = f"{rec['discount_rate']:.3f}"
            row["internal_risk_score"] = f"{rec['internal_risk_score']:.3f}"
            row["total_orders"] = str(int(rec["total_orders"]))
            row["support_tickets"] = str(int(rec["support_tickets"]))
            row["last_active_days"] = str(int(rec["last_active_days"]))
            row["churned"] = str(int(rec["churned"]))
            self.rows.append(row)
        self.truth_indices = list(range(len(truth)))
        self.n = len(truth)

    def _claim(self, i: int, col: str) -> bool:
        key = (i, col)
        if key in self.claimed:
            return False
        self.claimed.add(key)
        return True

    def _pick(self, cols: list[str], rate: float, family: str) -> list[tuple[int, str]]:
        chosen: list[tuple[int, str]] = []
        for col in cols:
            candidates = [i for i in range(self.n) if (i, col) not in self.claimed]
            k = int(round(len(candidates) * rate))
            if k <= 0:
                continue
            chosen.extend((int(i), col) for i in self.rng.choice(candidates, size=k, replace=False))
        self.injected[family] += len(chosen)
        return chosen

    def missing_sentinels(self) -> None:
        cols = ["full_name", "age", "city", "signup_date", "plan",
                "monthly_spend", "total_orders", "support_tickets"]
        for i, col in self._pick(cols, 0.09, "missing_sentinels"):
            if not self._claim(i, col):
                self.injected["missing_sentinels"] -= 1
                continue
            if self.rng.random() < 0.18:
                self.rows[i][col] = np.nan
            else:
                self.rows[i][col] = str(self.rng.choice(MISSING_SENTINELS))

    def date_formats(self) -> None:
        styles = ["dmy_slash", "mdy_dash", "d_mon_y", "mon_d_y", "excel", "impossible"]
        weights = [0.28, 0.19, 0.16, 0.16, 0.18, 0.03]
        cells = self._pick(["signup_date"], 0.38, "date_formats")
        n_impossible = max(2, int(round(0.03 * len(cells))))
        for pos, (i, col) in enumerate(cells):
            if not self._claim(i, col):
                self.injected["date_formats"] -= 1
                continue
            style = "impossible" if pos < n_impossible else str(self.rng.choice(styles, p=weights))
            if style == "impossible":
                self.rows[i][col] = "31/02/2023"
            else:
                d = date.fromisoformat(str(self.truth.at[i, "signup_date"]))
                if style == "mdy_dash" and d.day > 12:
                    style = "dmy_slash"
                self.rows[i][col] = _format_date(d, style)

    def money_formats(self) -> None:
        styles = ["indian", "usd", "european", "k", "m", "spaced_plain"]
        weights = [0.22, 0.20, 0.20, 0.18, 0.08, 0.12]
        cells = self._pick(["monthly_spend"], 0.42, "money_formats")
        for i, col in cells:
            if not self._claim(i, col):
                self.injected["money_formats"] -= 1
                continue
            style = str(self.rng.choice(styles, p=weights))
            self.rows[i][col] = _format_money(float(self.truth.at[i, col]), style)

    def phone_formats(self) -> None:
        styles = ["e164", "plain", "paren", "leading_zero", "dash", "junk"]
        weights = [0.26, 0.22, 0.18, 0.14, 0.16, 0.04]
        cells = self._pick(["phone"], 0.42, "phone_formats")
        n_junk = max(3, int(round(0.04 * len(cells))))
        for pos, (i, col) in enumerate(cells):
            if not self._claim(i, col):
                self.injected["phone_formats"] -= 1
                continue
            style = "junk" if pos < n_junk else str(self.rng.choice(styles, p=weights))
            if style == "junk":
                self.rows[i][col] = "Call me" if pos < 2 else str(
                    self.rng.choice(["Call me", "landline", "N/A (work)"]))
            else:
                self.rows[i][col] = _format_phone(str(self.truth.at[i, col]), style)

    def category_aliases(self) -> None:
        alias_map = {"gender": GENDER_ALIASES, "plan": PLAN_ALIASES, "city": CITY_ALIASES}
        for col, mapping in alias_map.items():
            by_canon: dict[str, list[str]] = {}
            for variant, canonical in mapping.items():
                if variant != canonical:
                    by_canon.setdefault(canonical, []).append(variant)
            cells = self._pick([col], 0.32, "category_aliases")
            for i, c in cells:
                if not self._claim(i, c):
                    self.injected["category_aliases"] -= 1
                    continue
                canonical = str(self.truth.at[i, c])
                options = by_canon.get(canonical)
                if options:
                    self.rows[i][c] = str(self.rng.choice(options))

    def category_typos(self) -> None:
        typo_maps = {"city": CITY_TYPOS, "plan": PLAN_TYPOS, "gender": GENDER_TYPOS}
        for col, mapping in typo_maps.items():
            cells = self._pick([col], 0.045, "category_typos")
            for i, c in cells:
                if not self._claim(i, c):
                    self.injected["category_typos"] -= 1
                    continue
                canonical = str(self.truth.at[i, c])
                self.rows[i][c] = str(self.rng.choice(mapping[canonical]))

    def unicode_whitespace(self) -> None:
        cols = ["full_name", "city", "plan", "gender"]
        styles = ["nbsp", "zwsp", "smart_quotes", "double_space", "pad"]
        cells = self._pick(cols, 0.14, "unicode_whitespace")
        for i, col in cells:
            if not self._claim(i, col):
                self.injected["unicode_whitespace"] -= 1
                continue
            value = self.rows[i][col]
            if isinstance(value, float) and np.isnan(value):
                continue
            style = str(self.rng.choice(styles))
            if style == "nbsp":
                self.rows[i][col] = f"\u00a0{value}\u00a0"
            elif style == "zwsp" and len(value) > 2:
                self.rows[i][col] = value[:1] + "\u200b" + value[1:]
            elif style == "smart_quotes":
                self.rows[i][col] = f"\u201c{value}\u201d" if self.rng.random() < 0.5 else f"\u2018{value}\u2019"
            elif style == "double_space":
                self.rows[i][col] = value.replace(" ", "  ") if " " in value else f"  {value}  "
            else:
                self.rows[i][col] = f"   {value}   "

    def email_noise(self) -> None:
        styles = ["upper", "space_before_at", "space_after_at", "malformed"]
        weights = [0.45, 0.25, 0.18, 0.12]
        cells = self._pick(["email"], 0.11, "email_noise")
        n_malformed = max(4, int(round(0.12 * len(cells))))
        for pos, (i, col) in enumerate(cells):
            if not self._claim(i, col):
                self.injected["email_noise"] -= 1
                continue
            value = str(self.truth.at[i, col])
            style = "malformed" if pos < n_malformed else str(self.rng.choice(styles, p=weights))
            if style == "upper":
                self.rows[i][col] = value.upper()
            elif style == "space_before_at":
                self.rows[i][col] = value.replace("@", " @")
            elif style == "space_after_at":
                self.rows[i][col] = value.replace("@", "@ ")
            else:
                self.rows[i][col] = str(self.rng.choice([value.split("@")[0] + "@", "no-at-sign"]))

    def outliers(self, scale: float) -> None:
        plans = [
            ("monthly_spend", 10 * scale, "decimal_shift"),
            ("total_orders", 8 * scale, "decimal_shift"),
            ("age", 6 * scale, "impossible_age"),
            ("monthly_spend", 6 * scale, "negative_money"),
            ("discount_rate", 8 * scale, "discount_gt_one"),
        ]
        for col, count, kind in plans:
            candidates = [i for i in range(self.n) if (i, col) not in self.claimed]
            if not candidates or count <= 0:
                continue
            chosen = [int(i) for i in self.rng.choice(candidates, size=min(int(round(count)), len(candidates)), replace=False)]
            added = 0
            for i in chosen:
                if not self._claim(i, col):
                    continue
                truth_val = self.truth.at[i, col]
                if kind == "decimal_shift":
                    factor = 100.0 if self.rng.random() < 0.5 else 0.01
                    if col == "total_orders":
                        self.rows[i][col] = str(int(round(float(truth_val) * factor)))
                    else:
                        self.rows[i][col] = f"{float(truth_val) * factor:.2f}"
                elif kind == "impossible_age":
                    self.rows[i][col] = str(int(self.rng.choice([250, -5, 300])))
                elif kind == "negative_money":
                    self.rows[i][col] = f"{-abs(float(truth_val)):.2f}"
                elif kind == "discount_gt_one":
                    self.rows[i][col] = str(self.rng.choice([4.5, 2.75, 1.35]))
                added += 1
            self.injected["outliers"] += added

    def cross_field_inconsistency(self, scale: float) -> None:
        specs = [
            ("signup_date", 10 * scale, "future_signup"),
            ("last_active_days", 12 * scale, "active_before_signup"),
            ("pincode", 14 * scale, "pincode_mismatch"),
            ("customer_id", 10 * scale, "id_variant"),
        ]
        for col, count, kind in specs:
            candidates = [i for i in range(self.n) if (i, col) not in self.claimed]
            if not candidates or count <= 0:
                continue
            chosen = [int(i) for i in self.rng.choice(candidates, size=min(int(round(count)), len(candidates)), replace=False)]
            added = 0
            for i in chosen:
                if not self._claim(i, col):
                    continue
                if kind == "future_signup":
                    future = REFERENCE_DATE + timedelta(days=int(self.rng.integers(30, 400)))
                    self.rows[i][col] = future.isoformat()
                elif kind == "active_before_signup":
                    d = date.fromisoformat(str(self.truth.at[i, "signup_date"]))
                    since = max(0, (REFERENCE_DATE - d).days)
                    self.rows[i][col] = str(since + int(self.rng.integers(50, 250)))
                elif kind == "pincode_mismatch":
                    true_city = str(self.truth.at[i, "city"])
                    other = [c for c in CITIES if c != true_city]
                    self.rows[i][col] = CITY_TO_PINCODE[str(self.rng.choice(other))]
                elif kind == "id_variant":
                    cid = str(self.truth.at[i, "customer_id"])
                    self.rows[i][col] = str(self.rng.choice([
                        f"  {cid} ", cid.lower(), cid.replace("-", " "), f" {cid.lower()} "
                    ]))
                added += 1
            self.injected["cross_field_inconsistency"] += added

    def duplicates(self, scale: float) -> None:
        genuine = list(range(self.n))
        n_exact = int(round(25 * scale))
        exact_picks = [int(i) for i in self.rng.choice(genuine, size=n_exact, replace=True)]
        for i in exact_picks:
            self.rows.append(dict(self.rows[i]))
            self.truth_indices.append(None)
        self.injected["exact_duplicates"] += len(exact_picks)

        n_near = int(round(15 * scale))
        near_picks = [int(i) for i in self.rng.choice(genuine, size=n_near, replace=True)]
        for i in near_picks:
            dup = dict(self.rows[i])
            name = dup["full_name"]
            if isinstance(name, str) and len(name) > 4 and name.isascii():
                k = int(self.rng.integers(1, len(name) - 1))
                dup["full_name"] = name[:k] + name[k + 1:]
            phone = dup["phone"]
            if isinstance(phone, str) and phone.isdigit() and len(phone) == 10:
                dup["phone"] = f"+91 {phone[:5]} {phone[5:]}"
            dup[str(self.rng.choice(["city", "plan", "support_tickets"]))] = ""
            self.rows.append(dup)
            self.truth_indices.append(None)
        self.injected["near_duplicates"] += len(near_picks)

        pool = genuine
        n_conflict = min(int(round(8 * scale)), len(pool))
        conflict_picks = [int(i) for i in self.rng.choice(pool, size=n_conflict, replace=False)]
        for i in conflict_picks:
            dup = dict(self.rows[i])
            dup["monthly_spend"] = f"{float(self.truth.at[i, 'monthly_spend']) * 10:.2f}"
            self.rows.append(dup)
            self.truth_indices.append(None)
        self.injected["conflicting_duplicates"] += len(conflict_picks)

    def build(self, scale: float) -> tuple[list[dict[str, Any]], list[int | None], dict[str, int]]:
        self.missing_sentinels()
        self.date_formats()
        self.money_formats()
        self.phone_formats()
        self.category_aliases()
        self.category_typos()
        self.unicode_whitespace()
        self.email_noise()
        self.outliers(scale)
        self.cross_field_inconsistency(scale)
        self.duplicates(scale)
        return self.rows, self.truth_indices, dict(self.injected)


def generate_dataset(cfg: Any = None) -> dict[str, Any]:
    seed = int(_cfg_get(cfg, "seed", 2026))
    n_rows = int(_cfg_get(cfg, "n_rows", 1200))
    scale = n_rows / 1200.0
    rng = np.random.default_rng(seed)

    truth = _generate_truth(n_rows, seed)
    corruptor = _Corruptor(truth, rng)
    rows, truth_indices, injected = corruptor.build(scale)
    injected["messy_headers"] = len(MESSY_HEADERS)

    col_order = [CANONICAL_COLUMNS[i] for i in rng.permutation(len(CANONICAL_COLUMNS))]
    raw = pd.DataFrame(rows, columns=CANONICAL_COLUMNS)[col_order]
    raw.columns = [MESSY_HEADERS.get(c, c) for c in col_order]
    injected = dict(sorted(injected.items()))

    order = rng.permutation(len(raw))
    raw = raw.iloc[order].reset_index(drop=True)
    row_map: list[int | None] = [truth_indices[int(i)] for i in order]

    out_dir = _raw_dir(cfg)
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_path = out_dir / "messy_customers.csv"
    truth_path = out_dir / "ground_truth.csv"
    manifest_path = out_dir / "corruption_manifest.json"

    raw.to_csv(raw_path, index=False, quoting=csv.QUOTE_MINIMAL)
    truth.to_csv(truth_path, index=False)

    manifest: dict[str, Any] = {
        "seed": seed,
        "truth_rows": int(len(truth)),
        "raw_rows": int(len(raw)),
        "leakage_column": "internal_risk_score",
        "target": "churned",
        "injected": injected,
        "row_map": row_map,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    return {
        "raw_path": str(raw_path),
        "truth_path": str(truth_path),
        "manifest_path": str(manifest_path),
        "raw": raw,
        "truth": truth,
        "manifest": manifest,
    }
