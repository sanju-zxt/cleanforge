"""D2 — CleanForge forensic dashboard sections.

Every function returns an HTML fragment. All dynamic text is escaped.
No <script> or <style> tags here — JS lives in explorer.py.
"""
from __future__ import annotations

from datetime import datetime, timezone
import math
import re
from typing import Any

from .assets import donut, dimension_bars, hbar_chart, heatmap, model_bars, esc, pct, PALETTE

_STAGE_ORDER = [
    "sanitize", "headers", "coerce", "canonicalize", "validate",
    "missing", "dedupe", "outliers", "leakage_guard", "summary",
]

_STAGE_LABELS = {
    "sanitize": "Unicode sanitisation",
    "headers": "Header normalisation",
    "coerce": "Type coercion",
    "canonicalize": "Category canonicalisation",
    "validate": "Cross-field validation",
    "missing": "Missingness & imputation",
    "dedupe": "Deduplication & merge",
    "outliers": "Robust outlier control",
    "leakage_guard": "Leakage guard",
    "summary": "Chain-of-custody summary",
}

_FAMILY_LABELS = {
    "category_aliases": "Category aliases",
    "category_typos": "Category typos",
    "conflicting_duplicates": "Conflicting duplicates",
    "cross_field_inconsistency": "Cross-field inconsistency",
    "date_formats": "Mixed date formats",
    "email_noise": "Email noise",
    "exact_duplicates": "Exact duplicates",
    "messy_headers": "Messy headers",
    "missing_sentinels": "Missing sentinels",
    "money_formats": "Mixed money formats",
    "near_duplicates": "Near duplicates",
    "outliers": "Outliers & decimal shifts",
    "phone_formats": "Mixed phone formats",
    "unicode_whitespace": "Unicode & whitespace junk",
}

_ACTION_ORDER = ["fixed", "removed", "flagged", "quarantined", "dropped_column", "info"]


def _s(value: Any) -> str:
    if value is None:
        return ""
    try:
        if bool(value != value):
            return ""
    except (TypeError, ValueError):
        return ""
    try:
        return str(value)
    except Exception:
        return ""


def _esc(value: Any) -> str:
    return esc(_s(value))


def _attr(value: Any) -> str:
    return _esc(value).replace("\r", "").replace("\n", "&#10;")


def _num(value: Any, default: float = 0.0) -> float:
    text = _s(value).strip().replace(",", "").replace("%", "")
    if not text:
        return default
    try:
        number = float(text)
    except ValueError:
        return default
    return number if math.isfinite(number) else default


def _int(value: Any, default: int = 0) -> int:
    return int(round(_num(value, float(default))))


def _fmt_int(value: Any) -> str:
    return f"{_int(value):,}"


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    return []


def _frame_columns(frame: Any) -> list[str]:
    if frame is None:
        return []
    columns = getattr(frame, "columns", None)
    if columns is not None:
        try:
            return [str(c) for c in columns]
        except Exception:
            return []
    if isinstance(frame, dict):
        return [str(k) for k in frame.keys()]
    rows = _list(frame)
    if rows and isinstance(rows[0], dict):
        return [str(k) for k in rows[0].keys()]
    return []


def _frame_rows(frame: Any) -> list[dict[str, Any]]:
    if frame is None:
        return []
    if hasattr(frame, "to_dict") and hasattr(frame, "columns"):
        try:
            return [dict(r) for r in frame.to_dict("records")]
        except Exception:
            pass
    if isinstance(frame, dict):
        return [dict(frame)]
    return [dict(r) for r in _list(frame) if isinstance(r, dict)]


def _frame_len(frame: Any) -> int:
    if frame is None:
        return 0
    shape = getattr(frame, "shape", None)
    if isinstance(shape, tuple) and len(shape) >= 1:
        try:
            return max(0, int(shape[0]))
        except (TypeError, ValueError):
            pass
    if hasattr(frame, "__len__"):
        try:
            return len(frame)
        except TypeError:
            return 0
    return 0


def _norm_col(name: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", _s(name).strip().lower()).strip("_")


def _norm_id(value: Any) -> str:
    return _s(value).strip().casefold()


def _pretty(text: Any, mapping: dict[str, str] | None = None) -> str:
    name = _s(text)
    if mapping and name in mapping:
        return mapping[name]
    return name.replace("_", " ").strip().capitalize() or "Unnamed"


def _stage_order(stage_counts: dict[str, Any], events: list[dict]) -> list[str]:
    keys = list(stage_counts.keys())
    keys += [_s(e.get("stage")) for e in events if _s(e.get("stage"))]
    known = [s for s in _STAGE_ORDER if s in keys]
    extra: list[str] = []
    for k in keys:
        if k and k not in known and k not in extra:
            extra.append(k)
    return known + extra


def _timestamp(data: dict) -> str:
    text = _s(data.get("generated_at")) or _s(data.get("timestamp")) or _s(data.get("created_at"))
    if text:
        return text[:40]
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _quality(data: dict, which: str) -> dict[str, Any]:
    return _dict(data.get(which))


def _overall(data: dict, which: str) -> float:
    return _num(_quality(data, which).get("overall"))


def _metric(benchmark: dict, group: str, key: str) -> float:
    return _num(_dict(benchmark.get(group)).get(key))


def _quarantined_count(data: dict) -> int:
    q = data.get("quarantine")
    if q is not None and _frame_len(q):
        return _frame_len(q)
    if data.get("quarantined") is not None:
        return _int(data.get("quarantined"))
    events = _list(data.get("audit_events"))
    return sum(1 for e in events if isinstance(e, dict) and _s(e.get("action")) == "quarantined")


def _leakage_column(data: dict) -> str:
    manifest = _dict(data.get("manifest"))
    candidate = _s(manifest.get("leakage_column"))
    if candidate:
        return candidate
    recovery = _dict(data.get("recovery"))
    caught = recovery.get("leakage_caught")
    if isinstance(caught, str) and caught.strip():
        return caught
    dropped = _dict(data.get("dropped_columns"))
    for col, reason in dropped.items():
        if "leak" in _s(col).lower() or "leak" in _s(reason).lower():
            return _s(col)
    demo = _dict(_dict(data.get("benchmark")).get("leakage_demo"))
    return _s(demo.get("column"))


def _kpi(label: str, final_text: str, sub: str, color: str,
         raw: str | float | int, prefix: str = "", suffix: str = "", decimals: int = 0) -> str:
    return (
        f'<div class="kpi" style="--kpi-color:{color}">'
        f'<div class="kpi-label">{_esc(label)}</div>'
        f'<div class="kpi-value" data-count="{_esc(raw)}" '
        f'data-prefix="{_attr(prefix)}" data-suffix="{_attr(suffix)}" '
        f'data-decimals="{int(decimals)}">{_esc(final_text)}</div>'
        f'<div class="kpi-sub">{sub}</div>'
        "</div>"
    )


def render_topbar(data: dict) -> str:
    sha = _s(data.get("sha256")).strip()
    sha_short = sha[:12].upper() if sha else "—"
    stamp = _timestamp(data)
    sun = (
        '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" '
        'stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">'
        '<circle cx="12" cy="12" r="4"/>'
        '<path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41'
        'M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41"/>'
        "</svg>"
    )
    return (
        '<header class="topbar">'
        '<div class="brand"><span class="mark" aria-hidden="true">CF</span>'
        "<span>CLEANFORGE / FORENSIC LAB</span></div>"
        '<div class="topbar-meta">'
        f'<span class="badge" title="SHA-256 of the source CSV: {_attr(sha or "unavailable")}">'
        f'SHA-256 {_esc(sha_short)}</span>'
        f'<span class="badge" title="Report generated at {_attr(stamp)}">{_esc(stamp)}</span>'
        '<span class="badge offline">100% OFFLINE</span>'
        '<button id="btnTheme" class="theme-btn" type="button" '
        'aria-label="Switch to light theme">' + sun + "<span>Theme</span></button>"
        "</div></header>"
    )


def render_hero(data: dict) -> str:
    rows_before = _fmt_int(data.get("rows_before"))
    rows_after = _fmt_int(data.get("rows_after"))
    q_before, q_after = _overall(data, "quality_before"), _overall(data, "quality_after")
    q_delta = (q_after - q_before) * 100.0
    benchmark = _dict(data.get("benchmark"))
    auc_raw = _metric(benchmark, "raw_naive", "roc_auc")
    auc_clean = _metric(benchmark, "clean", "roc_auc")
    auc_delta = auc_clean - auc_raw
    quarantine = _quarantined_count(data)
    leak_col = _leakage_column(data)
    recovery = _dict(data.get("recovery"))
    cell_rate = _num(recovery.get("cell_recovery_rate"))
    stages = len(_stage_order(_dict(data.get("stage_counts")), _list(data.get("audit_events"))))

    leak_phrase = (
        f'leakage guard caught <b>{_esc(leak_col)}</b>'
        if leak_col else "leakage guard found no planted target proxy"
    )
    verdict = (
        "<strong>VERDICT</strong> &nbsp;"
        f"<b>{rows_before}</b> corrupted rows entered, <b>{rows_after}</b> survived audit; "
        f"quality <b>{pct(q_before)}</b> → <b>{pct(q_after)}</b> "
        f'(<b>{q_delta:+.1f} pt</b>); '
        f"5-fold CV ROC-AUC <b>{auc_raw:.4f}</b> → <b>{auc_clean:.4f}</b> "
        f"(<b>{auc_delta:+.4f}</b>); "
        f"<b>{quarantine:,}</b> rows quarantined; {leak_phrase}."
    )
    if cell_rate > 0:
        verdict += f" Ground-truth cell recovery: <b>{pct(cell_rate)}</b> across {stages} forensic stages."

    return (
        '<section class="hero" aria-label="Forensic verdict">'
        "<h1>Every repair leaves a trace — <span class=\"grad\">with receipts.</span></h1>"
        '<p class="subtitle">A corrupted customer CSV enters the lab; a cell-level audit log, '
        "ground-truth recovery measurement and leakage-safe model benchmark come out. "
        "No black-box cleanup, no silent imputation — every mutation is staged, scored and reversible in the record.</p>"
        f'<div class="verdict" role="status">{verdict}</div>'
        "</section>"
    )


def render_kpis(data: dict) -> str:
    rows_before = _int(data.get("rows_before"))
    rows_after = _int(data.get("rows_after"))
    removed = max(0, rows_before - rows_after)
    q_before, q_after = _overall(data, "quality_before"), _overall(data, "quality_after")
    q_delta = (q_after - q_before) * 100.0
    benchmark = _dict(data.get("benchmark"))
    auc_raw = _metric(benchmark, "raw_naive", "roc_auc")
    auc_clean = _metric(benchmark, "clean", "roc_auc")
    auc_delta = auc_clean - auc_raw
    recovery = _dict(data.get("recovery"))
    cell_rate = _num(recovery.get("cell_recovery_rate")) * 100.0
    row_recall = _num(recovery.get("row_recall")) * 100.0
    audit_events = _list(data.get("audit_events"))
    audit_total = max(_int(data.get("audit_total"), len(audit_events)), len(audit_events))
    stage_count = len(_stage_order(_dict(data.get("stage_counts")), audit_events))
    dropped = _dict(data.get("dropped_columns"))
    leak_col = _leakage_column(data)
    leak_demo = _dict(benchmark.get("leakage_demo")) if isinstance(benchmark.get("leakage_demo"), dict) else {}
    leak_auc = _num(leak_demo.get("roc_auc"))
    guard_count = len(dropped) or (1 if leak_col else 0)

    leak_sub = (
        f"caught <b>{_esc(leak_col)}</b> · fake AUC {leak_auc:.4f} neutralised"
        if leak_col else "no high-correlation target proxy survived"
    )
    cards = [
        _kpi("ROWS IN → OUT", _fmt_int(rows_after),
             f"from {_fmt_int(rows_before)} raw · {removed:,} removed or deduplicated",
             PALETTE["cyan"], rows_after),
        _kpi("QUALITY SCORE", f"{q_after * 100:.1f}%",
             f"from {pct(q_before)} raw · {q_delta:+.1f} pt across 6 dimensions",
             PALETTE["emerald"], f"{q_after * 100:.1f}", suffix="%", decimals=1),
        _kpi("MODEL ROC-AUC", f"{auc_clean:.4f}",
             f"{auc_delta:+.4f} vs naive raw ({auc_raw:.4f}) · {_int(benchmark.get('cv_folds'), 5)}-fold CV",
             PALETTE["violet"], f"{auc_clean:.4f}", decimals=4),
        _kpi("CELL RECOVERY", f"{cell_rate:.1f}%",
             f"matched to ground truth · row recall {row_recall:.1f}%",
             PALETTE["blue"], f"{cell_rate:.1f}", suffix="%", decimals=1),
        _kpi("AUDIT EVENTS", _fmt_int(audit_total),
             f"{stage_count} chain-of-custody stages · cell-level receipts",
             PALETTE["amber"], audit_total),
        _kpi("LEAKAGE GUARD", f"{guard_count} BLOCKED",
             leak_sub, PALETTE["rose"], guard_count, suffix=" BLOCKED"),
    ]
    return '<section class="kpis" aria-label="Key forensic metrics">' + "".join(cards) + "</section>"


def render_quality(data: dict) -> str:
    q_before, q_after = _quality(data, "quality_before"), _quality(data, "quality_after")
    b_issues = [i for i in _list(q_before.get("issues")) if isinstance(i, dict)]
    a_issues = [i for i in _list(q_after.get("issues")) if isinstance(i, dict)]
    b_total = sum(_int(i.get("count")) for i in b_issues)
    a_total = sum(_int(i.get("count")) for i in a_issues)
    delta = (_overall(data, "quality_after") - _overall(data, "quality_before")) * 100.0

    legend = [
        '<div><span class="key" style="background:' + PALETTE["rose"] + '"></span>'
        f'<b>Raw CSV</b> · {pct(_num(q_before.get("overall")))} · {b_total:,} flagged issues</div>',
        '<div><span class="key" style="background:' + PALETTE["emerald"] + '"></span>'
        f'<b>Clean frame</b> · {pct(_num(q_after.get("overall")))} · {a_total:,} residual issues</div>',
        '<div class="muted">Six scored dimensions: completeness, uniqueness, format consistency, '
        'validity, logical consistency and outlier freedom.</div>',
    ]
    top = b_issues[:4]
    if top:
        rows = []
        for issue in top:
            sev = _s(issue.get("severity")).lower().strip() or "low"
            sev_cls = re.sub(r"[^a-z]", "", sev)
            dim = _pretty(issue.get("dimension"))
            col = _s(issue.get("column"))
            label = f"{dim}" + (f" · {col}" if col else "")
            desc = _s(issue.get("message"))
            rows.append(
                f'<div class="issue-row sev-{_esc(sev_cls)}">'
                f'<span>{_esc(label)} · <span class="muted">{_esc(desc[:90])}</span></span>'
                f'<span class="tag {"bad" if sev in ("critical", "high") else "warn"}">'
                f'{_esc(sev)}</span>'
                f'<span class="issue-count">{_fmt_int(issue.get("count"))}</span>'
                "</div>"
            )
        issue_block = (
            '<div style="margin-top:16px"><div class="map-title">Top raw defects</div>'
            + "".join(rows) + "</div>"
        )
    else:
        issue_block = ''

    return (
        '<section class="card" aria-label="Data quality audit">'
        '<h2><span class="dot"></span>Quality scorecard <span class="tag ok">' + f"{delta:+.1f} pt" + "</span></h2>"
        '<p class="cap">Independent six-dimension quality scoring before and after the pipeline — '
        "every repair must move a measurable dimension, not just look tidier.</p>"
        '<div class="score-head">'
        + donut(_num(q_before.get("overall")), "raw", PALETTE["rose"])
        + donut(_num(q_after.get("overall")), "clean", PALETTE["emerald"])
        + '<div class="score-legend">' + "".join(legend) + "</div>"
        "</div>"
        + dimension_bars(q_before, q_after)
        + issue_block
        + "</section>"
    )


def render_corruption(data: dict) -> str:
    manifest = _dict(data.get("manifest"))
    injected = _dict(manifest.get("injected"))
    items: list[tuple[str, float, str]] = []
    for family, count in sorted(injected.items(), key=lambda kv: -_num(kv[1])):
        name = _s(family)
        color = PALETTE["cyan"]
        for hint, tone in {
            "duplicate": PALETTE["rose"], "conflicting": PALETTE["rose"],
            "inconsistency": PALETTE["rose"], "outlier": PALETTE["rose"],
            "alias": PALETTE["violet"], "typo": PALETTE["violet"],
            "unicode": PALETTE["violet"], "header": PALETTE["violet"],
            "missing": PALETTE["cyan"], "format": PALETTE["amber"],
            "noise": PALETTE["blue"],
        }.items():
            if hint in name.lower():
                color = tone
                break
        items.append((_pretty(name, _FAMILY_LABELS), _num(count), color))
    total = sum(int(v) for _, v, _ in items)
    note = (
        f'<div class="note">Known planted defects: <b>{total:,}</b> across <b>{len(items)}</b> families · '
        f'seed {_esc(manifest.get("seed", "—"))} · '
        f'truth {_fmt_int(manifest.get("truth_rows"))} rows → raw {_fmt_int(manifest.get("raw_rows"))} rows. '
        "Because the corruption is part of the ground truth, recovery is measured — not guessed.</div>"
    )
    return (
        '<section class="card" aria-label="Injected corruption">'
        '<h2><span class="dot"></span>Injected corruption fingerprint</h2>'
        '<p class="cap">Exact counts from the generator manifest: the known damage the forensic '
        "pipeline had to locate, coerce, canonicalise or quarantine.</p>"
        + hbar_chart(items, max_label=30)
        + note
        + "</section>"
    )


def render_model_proof(data: dict) -> str:
    benchmark = _dict(data.get("benchmark"))
    manifest = _dict(data.get("manifest"))
    leak_col = _leakage_column(data)
    recovery = _dict(data.get("recovery"))
    cv_folds = _int(benchmark.get("cv_folds"), 5)
    raw = _metric(benchmark, "raw_naive", "roc_auc")
    clean = _metric(benchmark, "clean", "roc_auc")
    leak = _metric(benchmark, "leakage_demo", "roc_auc")
    uplift = _dict(benchmark.get("uplift"))
    auc_gain = _num(uplift.get("roc_auc"), clean - raw)
    f1_gain = _num(uplift.get("f1"), _metric(benchmark, "clean", "f1") - _metric(benchmark, "raw_naive", "f1"))

    leak_name = leak_col or "the planted leakage column"
    signal_pres = _num(recovery.get("signal_preservation"))
    signal_note = (
        f" Signal preservation vs ground-truth logistic AUC: <b>{pct(signal_pres)}</b>."
        if signal_pres > 0 else ""
    )
    callout = (
        '<div class="callout"><strong>Controlled experiment.</strong> '
        f"The same estimator, hyperparameters and <b>{cv_folds}-fold stratified CV</b> are used for both "
        "the naive raw frame and the CleanForge frame, with the planted proxy excluded from both. "
        "Data quality is the only variable, so the measured uplift is attributable to the cleaning itself."
        f" The third bar is the trap: <b>{_esc(leak_name)}</b> is a target-derived proxy that inflates "
        f"ROC-AUC to <b>{leak:.4f}</b> — a number that would collapse on unseen data. "
        f"The leakage guard detected it by target correlation and dropped it before modelling.{signal_note}</div>"
    )

    def _triplet(group: str) -> str:
        return (
            f"AUC {_metric(benchmark, group, 'roc_auc'):.4f} · "
            f"F1 {_metric(benchmark, group, 'f1'):.4f} · "
            f"Brier {_metric(benchmark, group, 'brier'):.4f}"
        )

    note = (
        '<div class="note">'
        f"<b>raw_naive:</b> {_triplet('raw_naive')} &nbsp;|&nbsp; "
        f"<b>clean:</b> {_triplet('clean')} &nbsp;|&nbsp; "
        f"<b>leakage_demo:</b> {_triplet('leakage_demo')}<br>"
        f"Measured uplift: <b>{auc_gain:+.4f}</b> ROC-AUC, <b>{f1_gain:+.4f}</b> F1 "
        f"(lower Brier is better) · leakage column: <b>{_esc(manifest.get('leakage_column') or leak_col or '—')}</b>"
        "</div>"
    )
    return (
        '<section class="card" aria-label="Model proof">'
        '<h2><span class="dot"></span>Measurable model uplift <span class="tag info">same estimator · same folds</span></h2>'
        '<p class="cap">ROC-AUC under identical cross-validation: what data quality alone buys, '
        "and what a leaked column falsely promises.</p>"
        + model_bars(benchmark)
        + callout
        + note
        + "</section>"
    )


def render_missingness(data: dict) -> str:
    report = _dict(data.get("missing_report"))
    rows: list[str] = []
    for col, entry in report.items():
        info = _dict(entry)
        likelihood = _s(info.get("mnar_likelihood")).strip()
        low = likelihood.lower()
        tone = "bad" if "mnar" in low else ("warn" if "mar" in low else "ok")
        label = likelihood or "unknown"
        pct_text = ""
        if info.get("pct") is not None:
            pct_text = f' <span class="muted">({pct(_num(info.get("pct")))})</span>'
        rows.append(
            "<tr>"
            f'<td class="mono" title="{_attr(col)}">{_esc(col)}</td>'
            f'<td class="mono">{_fmt_int(info.get("count"))}{pct_text}</td>'
            f'<td><span class="tag {tone}">{_esc(label)}</span></td>'
            f'<td class="mono" title="{_attr(info.get("strategy"))}">{_esc(info.get("strategy") or "—")}</td>'
            "</tr>"
        )
    table = (
        '<div class="table-scroll"><table class="data-table compact">'
        "<thead><tr><th>Column</th><th>Missing</th><th>MNAR evidence</th><th>Imputation strategy</th></tr></thead>"
        "<tbody>" + "".join(rows) + "</tbody></table></div>"
        if rows else '<p class="muted">No missing-sentinel findings were logged.</p>'
    )
    return (
        '<section class="card" aria-label="Missingness forensics">'
        '<h2><span class="dot"></span>Missingness forensics</h2>'
        '<p class="cap">Eight mixed sentinel strings (<span class="mono">NA, N/A, null, ?, -</span> …) '
        "mapped to true missingness; MNAR likelihood is tested against the target before imputation.</p>"
        + heatmap(
            _list(data.get("missing_matrix", [])),
            [_s(c) for c in _list(data.get("missing_columns", []))],
            [_s(c) for c in _list(data.get("missing_labels", []))],
        )
        + '<div style="margin-top:16px"><div class="map-title">Detection &amp; repair ledger</div>'
        + table + "</div></section>"
    )


def render_canonicalisation(data: dict) -> str:
    maps = _dict(data.get("canonical_maps"))
    blocks: list[str] = []
    total_shown = 0
    total_variants = 0
    for col, mapping in maps.items():
        variants = _dict(mapping)
        pairs = []
        for raw_value, canonical in variants.items():
            raw_s, canon_s = _s(raw_value), _s(canonical)
            if not raw_s or not canon_s:
                continue
            if raw_s.strip().casefold() == canon_s.strip().casefold():
                continue
            pairs.append((raw_s, canon_s))
        if not pairs:
            continue
        total_variants += len(pairs)
        shown = pairs[:12]
        total_shown += len(shown)
        chips = "".join(
            '<span class="map-item" title="' + _attr(f"{raw_v} → {canon_v}") + '">'
            f'<span class="map-raw">{_esc(raw_v)}</span>'
            '<span class="map-arrow">→</span>'
            f'<span class="map-canon">{_esc(canon_v)}</span></span>'
            for raw_v, canon_v in shown
        )
        more = f' <span class="muted">+{len(pairs) - len(shown)} more</span>' if len(pairs) > len(shown) else ""
        blocks.append(
            '<div class="map-col">'
            f'<div class="map-title">{_esc(col)} · {len(pairs)} variants mapped{more}</div>'
            f'<div class="map-items">{chips}</div>'
            "</div>"
        )
    body = "".join(blocks) if blocks else '<p class="muted">No alias or typo variants required canonicalisation.</p>'
    cap = (
        f"Alias dictionary + difflib fuzzy matching collapsed {total_variants:,} non-identity variants "
        f"({total_shown:,} shown) into canonical categories with logged confidence scores."
        if blocks else
        "Alias dictionary + difflib fuzzy matching; identity mappings are omitted."
    )
    return (
        '<section class="card" aria-label="Canonicalisation">'
        '<h2><span class="dot"></span>Canonicalisation ledger</h2>'
        f'<p class="cap">{_esc(cap)}</p>'
        + body + "</section>"
    )


def render_stages(data: dict) -> str:
    counts = {_s(k): _int(v) for k, v in _dict(data.get("stage_counts")).items() if _s(k)}
    events = [e for e in _list(data.get("audit_events")) if isinstance(e, dict)]
    order = _stage_order(counts, events)
    for e in events:
        st = _s(e.get("stage"))
        if st and st not in counts:
            counts[st] = 0
    total = sum(counts.values())
    stage_cards = []
    for index, stage in enumerate(order, start=1):
        stage_cards.append(
            '<div class="stage">'
            f'<div class="stage-n">STAGE {index:02d}</div>'
            f'<div class="stage-t" title="{_attr(stage)}">{_esc(_pretty(stage, _STAGE_LABELS))}</div>'
            f'<div class="stage-c">{counts.get(stage, 0):,}</div>'
            "</div>"
        )
    body = "".join(stage_cards) if stage_cards else '<p class="muted">No stage events recorded.</p>'
    return (
        '<section class="card" aria-label="Chain of custody">'
        '<h2><span class="dot"></span>Chain of custody <span class="tag info">'
        f'{len(order)} deterministic stages</span></h2>'
        '<p class="cap">Every stage runs in a fixed order and writes structured events — '
        "the audit trail is the proof that no value changed without a rule, a column and a reason.</p>"
        f'<div class="stage-grid">{body}</div>'
        f'<div class="note">{total:,} stage-attributed events · actions: fixed, removed, flagged, '
        "quarantined, dropped_column, info.</div>"
        "</section>"
    )


def render_audit_explorer(data: dict) -> str:
    events = [e for e in _list(data.get("audit_events")) if isinstance(e, dict)]
    audit_total = max(_int(data.get("audit_total"), len(events)), len(events))
    displayed = len(events)
    stage_counts = _dict(data.get("stage_counts"))
    stages = [s for s in _stage_order(stage_counts, events) if s]
    if not stages:
        stages = sorted({_s(e.get("stage")) for e in events if _s(e.get("stage"))})

    stage_opts = '<option value="">All stages</option>' + "".join(
        f'<option value="{_attr(s)}">{_esc(_pretty(s, _STAGE_LABELS))} ({_int(stage_counts.get(s)):,})</option>'
        for s in stages
    )
    action_opts = '<option value="">All actions</option>' + "".join(
        f'<option value="{_esc(a)}">{_esc(a.replace("_", " ").title())}</option>' for a in _ACTION_ORDER
    )

    def _preview_rows(limit: int = 25) -> str:
        out = []
        for e in events[:limit]:
            action = _s(e.get("action")) or "info"
            cls = "action-pill action-" + re.sub(r"[^a-z_]", "", action.lower())
            conf = _num(e.get("confidence"), 1.0)
            out.append(
                f'<tr title="{_attr(e.get("detail"))}">'
                f'<td class="mono">{_esc(_s(e.get("stage"))[:18])}</td>'
                f'<td>{_esc(_s(e.get("rule"))[:28])}</td>'
                f'<td class="mono">{_esc(_s(e.get("column"))[:26])}</td>'
                f'<td class="mono">{_esc(_s(e.get("row_id"))[:20])}</td>'
                f'<td class="muted">{_esc(_s(e.get("before"))[:34])}</td>'
                f'<td>{_esc(_s(e.get("after"))[:34])}</td>'
                f'<td class="mono">{conf:.2f}</td>'
                f'<td><span class="{_esc(cls)}">{_esc(action[:18])}</span></td>'
                "</tr>"
            )
        return "".join(out) or '<tr><td colspan="8" class="muted">No audit events embedded</td></tr>'

    cap_text = (
        f"{displayed:,} of {audit_total:,} logged events embedded for interactive search "
        "(the full chain of custody is written to audit_log.csv). Press / to focus search."
        if audit_total > displayed else
        f"{displayed:,} logged events ready for interactive search. Press / to focus search."
    )
    return (
        '<section class="card" aria-label="Audit explorer">'
        '<h2><span class="dot"></span>Audit explorer <span class="tag warn">cell-level receipts</span></h2>'
        f'<p class="cap">{_esc(cap_text)}</p>'
        '<div class="controls">'
        '<input id="q" type="search" placeholder="Search rule, column, row ID, before → after…" '
        'aria-label="Search audit events" autocomplete="off">'
        f'<select id="stage" aria-label="Filter by stage">{stage_opts}</select>'
        f'<select id="action" aria-label="Filter by action">{action_opts}</select>'
        "</div>"
        '<div class="table-wrap"><table class="data-table compact">'
        "<thead><tr><th>Stage</th><th>Rule</th><th>Column</th><th>Row ID</th>"
        "<th>Before</th><th>After</th><th>Conf.</th><th>Action</th></tr></thead>"
        f'<tbody id="auditBody">{_preview_rows()}</tbody>'
        "</table></div>"
        '<div class="pager">'
        f'<span id="pageInfo">1–{min(25, displayed)} of {displayed:,} embedded events</span>'
        '<span><button id="prev" type="button" disabled>← Prev</button> '
        f'<button id="next" type="button" {"disabled" if displayed <= 25 else ""}>Next →</button></span>'
        "</div></section>"
    )


def render_diff(data: dict) -> str:
    raw_rows = _frame_rows(data.get("raw_sample"))
    clean_rows = _frame_rows(data.get("clean_sample"))
    if not raw_rows and not clean_rows:
        return (
            '<section class="card" aria-label="Before and after sample">'
            '<h2><span class="dot"></span>Before / after cell diff</h2>'
            '<p class="cap">Aligned raw and clean sample rows.</p>'
            '<p class="muted">No sample rows available for comparison.</p></section>'
        )

    renames = {
        _s(e.get("before")): _s(e.get("after"))
        for e in _list(data.get("audit_events"))
        if isinstance(e, dict) and _s(e.get("rule")) == "rename_header"
        and _s(e.get("before")) and _s(e.get("after"))
    }
    clean_cols = _frame_columns(data.get("clean_sample"))
    clean_norm = {_norm_col(c): c for c in clean_cols}
    if not clean_cols and clean_rows:
        clean_cols = list(clean_rows[0].keys())
        clean_norm = {_norm_col(c): c for c in clean_cols}

    def _align_row(row: dict) -> dict:
        out: dict[str, Any] = {}
        for key, value in row.items():
            target = renames.get(_s(key)) or clean_norm.get(_norm_col(key)) or _s(key)
            out[target] = value
        return out

    raw_rows = [_align_row(r) for r in raw_rows]
    clean_rows = [{_s(k): v for k, v in r.items()} for r in clean_rows]

    cid_key = next((c for c in clean_cols if _norm_col(c) == "customer_id"), None)
    raw_cid = next((c for c in (raw_rows[0].keys() if raw_rows else []) if _norm_col(c) == "customer_id"), None)
    limit = 12
    if cid_key and raw_cid:
        by_id: dict[str, dict] = {}
        for r in raw_rows:
            key = _norm_id(r.get(raw_cid))
            if key:
                by_id[key] = r
        clean_head = clean_rows[:limit]
        aligned_raw = [by_id.get(_norm_id(r.get(cid_key)), {}) for r in clean_head]
    else:
        clean_head = clean_rows[:limit]
        aligned_raw = raw_rows[:limit]
    n_rows = min(len(clean_head), len(aligned_raw)) or max(len(clean_head), len(aligned_raw))
    clean_head = clean_head[:n_rows]
    aligned_raw = aligned_raw[:n_rows]

    raw_cols = set()
    for r in aligned_raw:
        raw_cols.update(str(k) for k in r.keys())
    shared = [c for c in clean_cols if c in raw_cols]
    priority = ["customer_id", "full_name", "email", "phone", "age", "city", "signup_date",
                "plan", "monthly_spend", "total_orders", "discount_rate", "churned"]
    shared.sort(key=lambda c: (priority.index(c) if c in priority else len(priority)))
    shared = shared[:9]

    changed = 0
    body_rows: list[str] = []
    for i in range(n_rows):
        r_raw, r_clean = aligned_raw[i] if i < len(aligned_raw) else {}, clean_head[i] if i < len(clean_head) else {}
        label = _s(r_clean.get(cid_key) or r_raw.get(raw_cid)) if (cid_key or raw_cid) else str(i + 1)
        cells = [f'<td class="mono muted">{_esc(label or str(i + 1))}</td>']
        for col in shared:
            before = _s(r_raw.get(col))
            after = _s(r_clean.get(col))
            short_raw = before[:26] + ("…" if len(before) > 26 else "")
            short_clean = after[:26] + ("…" if len(after) > 26 else "")
            if before == after:
                cells.append(f'<td title="{_attr(col)}">{_esc(short_clean or "—")}</td>')
            else:
                changed += 1
                tip = f"RAW: {before or '∅'}\nCLEAN: {after or '∅'}"
                cells.append(
                    f'<td class="diff" title="{_attr(tip)}">'
                    f'<span class="muted">{_esc(short_raw or "—")}</span> → '
                    f"<strong>{_esc(short_clean or '—')}</strong></td>"
                )
        body_rows.append("<tr>" + "".join(cells) + "</tr>")

    head = '<th>Row</th>' + "".join(f'<th title="{_attr(c)}">{_esc(c)}</th>' for c in shared)
    table = (
        '<div class="table-wrap"><table class="data-table compact">'
        f"<thead><tr>{head}</thead><tbody>{''.join(body_rows)}</tbody></table></div>"
        if body_rows else '<p class="muted">No aligned sample rows available.</p>'
    )
    return (
        '<section class="card" aria-label="Before and after diff">'
        '<h2><span class="dot"></span>Before / after cell diff</h2>'
        f'<p class="cap">Up to {limit} rows aligned by <span class="mono">customer_id</span> with '
        "header renames applied. Each cell reads <b>RAW → CLEAN</b>; hover for untruncated values.</p>"
        + table
        + f'<p class="legend"><span class="chip-diff"></span>{changed:,} repaired cells across '
        f"{n_rows} rows · {len(shared)} shared columns aligned.</p>"
        "</section>"
    )


def render_quarantine(data: dict) -> str:
    q_frame = data.get("quarantine")
    rows = _frame_rows(q_frame)
    if not rows:
        return (
            '<section class="card" aria-label="Quarantine ledger">'
            '<h2><span class="dot"></span>Quarantine ledger <span class="tag ok">0 rows</span></h2>'
            '<p class="cap">Records that fail cross-field validation are isolated here rather than '
            "silently repaired or imputed into training data.</p>"
            '<div class="empty-good">✓ Zero rows quarantined — every record passed the validation gate.</div>'
            "</section>"
        )

    columns = []
    for r in rows:
        for k in r.keys():
            if str(k) not in columns:
                columns.append(str(k))
    preferred = ["customer_id", "full_name", "email", "__quarantine_reason"]
    chosen = [c for c in preferred if c in columns]
    if len(chosen) < 2:
        chosen = columns[:5]
    elif len(chosen) < len(preferred):
        for c in columns:
            if c not in chosen and len(chosen) < 5:
                chosen.append(c)

    shown = rows[:40]
    body = []
    for r in shown:
        cells = []
        for col in chosen:
            val = _s(r.get(col))
            if col == "__quarantine_reason":
                cells.append(f'<td><span class="tag bad" title="{_attr(val)}">{_esc(val[:70])}</span></td>')
            else:
                cells.append(f'<td title="{_attr(val)}">{_esc(val[:60])}</td>')
        body.append("<tr>" + "".join(cells) + "</tr>")
    head = "".join(f"<th>{_esc(c.replace('__', '').replace('_', ' ').title())}</th>" for c in chosen)
    more = (
        f'<div class="note">Showing first {len(shown):,} of {len(rows):,} quarantined rows. '
        "Full ledger is exported to quarantine.csv.</div>"
        if len(rows) > len(shown) else ""
    )
    return (
        '<section class="card" aria-label="Quarantine ledger">'
        '<h2><span class="dot"></span>Quarantine ledger '
        f'<span class="tag bad">{len(rows):,} isolated</span></h2>'
        '<p class="cap">Unresolvable cross-field conflicts held out of the clean frame — '
        "no fabricated repairs, every reason recorded.</p>"
        '<div class="table-wrap"><table class="data-table compact">'
        f"<thead><tr>{head}</thead><tbody>{''.join(body)}</tbody></table></div>"
        + more + "</section>"
    )


def render_footer(data: dict) -> str:
    features = len(_list(data.get("feature_columns")))
    dropped = _dict(data.get("dropped_columns"))
    dropped_names = ", ".join(_s(k) for k in dropped.keys()) or "none"
    sha = _s(data.get("sha256"))[:12].upper() or "—"
    return (
        "<footer>"
        f"<span><b>{features:,}</b> model features · <b>{len(dropped):,}</b> dropped columns "
        f"(<span class=\"mono\">{_esc(dropped_names)}</span>) · SHA-256 <span class=\"mono\">{_esc(sha)}</span></span>"
        f"<span>Generated {_esc(_timestamp(data))} · CleanForge forensic audit · 100% offline</span>"
        "</footer>"
    )


def render_cleaning_app(data: dict) -> str:
    """Client-side CSV cleaner HTML section."""
    return (
        '<section class="card" aria-label="Live CSV cleaner">'
        '<div class="section-title">CleanForge Live Cleaner <span class="tag info">in-browser · offline</span></div>'
        '<p class="caption">Upload a messy CSV, run the forensic cleaning pipeline in your browser, '
        'compare before → after, and download the result. Nothing leaves your machine.</p>'

        '<div class="dropzone" id="dropzone">'
        '<div class="dz-icon">&#8636;</div>'
        '<div class="dz-title">Drag &amp; drop your CSV here</div>'
        '<div class="dz-sub">or click to browse · accepts .csv · processed entirely offline</div>'
        '<input type="file" id="appFile" accept=".csv" style="display:none" aria-label="Choose CSV">'
        '</div>'
        '<div id="appFileInfo" class="fileinfo" style="display:none">'
        '<span id="appFileName" class="fileinfo-name"></span>'
        '<span id="appFileSize" class="fileinfo-size"></span>'
        '<button id="appFileRemove" class="btn">Remove</button>'
        '</div>'

        '<button id="appClean" class="btn btn-primary" disabled>'
        '<span>Run forensic cleaning</span>'
        '<span id="appCleanSpinner" style="display:none"></span>'
        '</button>'
        '<div id="appProgress" class="app-progress" style="display:none;margin-top:12px">'
        '<div class="app-progress-track"><div class="app-progress-bar" id="appProgressBar"></div></div>'
        '<span id="appProgressText" class="app-progress-text">Initializing…</span>'
        '</div>'

        '<div id="appResults" style="display:none;margin-top:24px">'
        '<div class="section-title">Before → After</div>'
        '<div class="grid2">'
        '<div class="card">'
        '<div class="card-inner">'
        '<div class="small-title">RAW (before)</div>'
        '<div id="appRawStats" class="stat-card"></div>'
        '</div></div>'
        '<div class="card">'
        '<div class="card-inner">'
        '<div class="small-title">CLEAN (after)</div>'
        '<div id="appCleanStats" class="stat-card"></div>'
        '</div></div>'
        '</div>'
        '<div class="charts" style="margin-top:16px">'
        '<div class="chart-card">'
        '<div class="chart-title">Missingness by column (before → after)</div>'
        '<div id="appMissingChart" class="bar-chart"></div>'
        '</div>'
        '<div class="chart-card">'
        '<div class="chart-title">Column data types</div>'
        '<div id="appTypeChart" class="bar-chart"></div>'
        '</div>'
        '</div>'
        '<div style="margin-top:16px">'
        '<div class="small-title">Preview — RAW → CLEAN (first 8 rows)</div>'
        '<div class="table-wrap" id="appPreviewWrap"></div>'
        '</div>'
        '<div style="margin-top:20px;display:flex;gap:10px">'
        '<button id="appDownload" class="btn btn-primary" disabled><span>Download cleaned CSV</span></button>'
        '<button id="appReset" class="btn">Start over</button>'
        '</div>'
        '</div>'
        '</section>'
    )


def render_all_sections(data: dict) -> str:
    data = data if isinstance(data, dict) else {}
    return (
        '<div class="wrap">'
        + render_topbar(data)
        + render_hero(data)
        + render_kpis(data)
        + render_cleaning_app(data)
        + '<div class="grid2">' + render_quality(data) + render_corruption(data) + "</div>"
        + render_model_proof(data)
        + '<div class="grid2">' + render_missingness(data) + render_canonicalisation(data) + "</div>"
        + render_stages(data)
        + render_audit_explorer(data)
        + '<div class="grid2">' + render_diff(data) + render_quarantine(data) + "</div>"
        + render_footer(data)
        + "</div>"
    )
