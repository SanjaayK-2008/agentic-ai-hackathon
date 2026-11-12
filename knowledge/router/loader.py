import csv
from pathlib import Path
from typing import Any, Dict, List, Union

REQUIRED_COLUMNS = {"task_text", "node", "num_files", "has_new_api", "label"}
VALID_NODES = {"pm", "architect", "developer", "qa", "security", "devops"}
VALID_LABELS = {"easy", "hard"}


def load_dataset(paths: Union[str, Path, List[Union[str, Path]]]) -> List[Dict[str, Any]]:
    if isinstance(paths, (str, Path)):
        paths = [paths]

    combined_rows: List[Dict[str, Any]] = []

    for path in paths:
        p = Path(path)
        if not p.is_file():
            continue

        with open(p, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            if not reader.fieldnames:
                raise ValueError(f"Empty or corrupted CSV: {p}")

            missing = REQUIRED_COLUMNS - set(reader.fieldnames)
            if missing:
                raise ValueError(f"Missing required columns in {p}: {missing}")

            for line_idx, row in enumerate(reader, start=2):
                task_text = (row.get("task_text") or "").strip()
                if not task_text:
                    raise ValueError(f"Invalid task_text at line {line_idx} in {p}")

                node = (row.get("node") or "").strip().lower()
                if node not in VALID_NODES:
                    raise ValueError(f"Invalid node '{node}' at line {line_idx} in {p}. Must be one of {VALID_NODES}")

                try:
                    num_files = int(row.get("num_files", 1))
                except (ValueError, TypeError):
                    raise ValueError(f"Invalid num_files at line {line_idx} in {p}")

                try:
                    has_new_api = int(row.get("has_new_api", 0))
                except (ValueError, TypeError):
                    raise ValueError(f"Invalid has_new_api at line {line_idx} in {p}")

                label = (row.get("label") or "").strip().lower()
                if label not in VALID_LABELS:
                    raise ValueError(f"Invalid label '{label}' at line {line_idx} in {p}. Must be one of {VALID_LABELS}")

                source = (row.get("source") or "").strip() or "synthetic"

                combined_rows.append({
                    "task_text": task_text,
                    "node": node,
                    "num_files": num_files,
                    "has_new_api": has_new_api,
                    "label": label,
                    "source": source,
                })

    return combined_rows
