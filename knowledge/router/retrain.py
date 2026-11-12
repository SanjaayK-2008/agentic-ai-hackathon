"""Deterministic retrain gate built from recorded route outcomes."""
from __future__ import annotations

import csv
import logging
from pathlib import Path
from typing import Any

from knowledge import config
from knowledge.router.outcomes import fetch_outcomes, label_outcome

logger = logging.getLogger("knowledge.retrain")

DATASET_PATH = Path(__file__).resolve().parent / "retrain_dataset.csv"
FIELDNAMES = ["task_text", "node", "label", "num_files", "has_new_api", "source"]


def to_training_row(outcome: dict[str, Any]) -> dict[str, Any] | None:
    """Map one outcome to a router dataset row; drop empty task text."""
    text = str(outcome.get("task_text") or "").strip()
    if not text:
        return None
    return {
        "task_text": text,
        "node": str(outcome.get("node") or "developer"),
        "label": label_outcome(outcome),
        "num_files": 1,
        "has_new_api": 0,
        "source": "outcome",
    }


def build_training_rows(outcomes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for outcome in outcomes or []:
        row = to_training_row(outcome)
        if row is not None:
            rows.append(row)
    return rows


def should_retrain(
    rows: list[dict[str, Any]], min_rows: int = config.RETRAIN_MIN_ROWS
) -> dict[str, Any]:
    """Retrain only with enough labelled rows covering both classes."""
    count = len(rows or [])
    if count < min_rows:
        return {"retrain": False, "reason": f"need {min_rows} rows, have {count}", "rows": count}
    labels = {row.get("label") for row in rows}
    if labels != {"hard", "easy"}:
        return {"retrain": False, "reason": "need both hard and easy labels", "rows": count}
    return {"retrain": True, "reason": "enough labelled outcomes", "rows": count}


def write_dataset(rows: list[dict[str, Any]], path: Path | None = None) -> int:
    """Write the retrain CSV; returns rows written."""
    target = Path(path or DATASET_PATH)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=FIELDNAMES)
            writer.writeheader()
            writer.writerows(rows)
        return len(rows)
    except OSError as exc:
        logger.warning("write_dataset failed (%s)", exc)
        return 0


def retrain(
    outcomes: list[dict[str, Any]] | None = None,
    out_path: Path | None = None,
    dry_run: bool = True,
    min_rows: int = config.RETRAIN_MIN_ROWS,
) -> dict[str, Any]:
    """Decide and optionally train; dry_run only writes the dataset. Never raises."""
    target = Path(out_path or DATASET_PATH)
    try:
        rows = build_training_rows(outcomes if outcomes is not None else fetch_outcomes(limit=2000))
        decision = should_retrain(rows, min_rows=min_rows)
        if not decision["retrain"]:
            return {**decision, "written": 0, "trained": False, "path": None}
        written = write_dataset(rows, target)
        if dry_run:
            return {**decision, "written": written, "trained": False, "path": str(target)}
        from knowledge.router.train import train_router

        metrics = train_router()
        return {**decision, "written": written, "trained": True, "path": str(target), "metrics": metrics}
    except Exception as exc:
        logger.warning("retrain failed (%s)", exc)
        return {
            "retrain": False,
            "reason": f"retrain failed: {exc}",
            "rows": 0,
            "written": 0,
            "trained": False,
            "path": None,
        }
