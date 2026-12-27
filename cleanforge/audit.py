"""Audit trail — every cell-level change is logged with rule, column, and reason."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import pandas as pd


def _jsonable(value: Any) -> Any:
    """Convert pandas/numpy scalars and containers to plain Python for JSON/CSV."""
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        return str(value)
    if isinstance(value, float):
        if value != value:  # NaN
            return None
        return float(value)
    if hasattr(value, "item"):
        try:
            return _jsonable(value.item())
        except Exception:
            pass
    if isinstance(value, (bytes, bytearray)):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(v) for v in value]
    if hasattr(value, "isoformat"):
        try:
            return value.isoformat()
        except Exception:
            pass
    return str(value)


@dataclass
class Event:
    stage: str
    rule: str
    column: str | None = None
    row_id: str | None = None
    before: Any = None
    after: Any = None
    confidence: float = 1.0
    detail: str = ""
    action: str = "fixed"  # fixed|removed|flagged|quarantined|dropped_column|info

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        for k in ("before", "after", "confidence"):
            d[k] = _jsonable(d[k])
        if d["confidence"] is None:
            d["confidence"] = 1.0
        return d


class AuditTrail:
    def __init__(self, events: list[Event] | None = None):
        self.events: list[Event] = list(events or [])

    def log(
        self,
        stage: str,
        rule: str,
        column: str | None = None,
        row_id: str | None = None,
        before: Any = None,
        after: Any = None,
        confidence: float = 1.0,
        detail: str = "",
        action: str = "fixed",
    ) -> Event:
        ev = Event(
            stage=stage,
            rule=rule,
            column=column,
            row_id=None if row_id is None else str(row_id),
            before=_jsonable(before),
            after=_jsonable(after),
            confidence=float(confidence),
            detail=detail,
            action=action,
        )
        self.events.append(ev)
        return ev

    def extend(self, events: list[Event]) -> None:
        for e in events:
            self.events.append(e)

    def to_frame(self) -> pd.DataFrame:
        rows = [e.to_dict() for e in self.events]
        cols = [
            "stage", "rule", "column", "row_id", "before", "after",
            "confidence", "detail", "action",
        ]
        if not rows:
            return pd.DataFrame(columns=cols)
        return pd.DataFrame(rows, columns=cols)

    def counts_by_rule(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for e in self.events:
            out[e.rule] = out.get(e.rule, 0) + 1
        return dict(sorted(out.items()))

    def by_action(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for e in self.events:
            out[e.action] = out.get(e.action, 0) + 1
        return dict(sorted(out.items()))

    def __len__(self) -> int:
        return len(self.events)
