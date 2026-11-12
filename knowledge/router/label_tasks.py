import argparse
import csv
from pathlib import Path
import sys
from typing import List


def label_tasks(input_csv: Path, output_csv: Path) -> None:
    if not input_csv.is_file():
        print(f"Input file not found: {input_csv}", file=sys.stderr)
        return

    reviewed_rows = []
    # If output_csv already exists, load existing reviewed rows
    if output_csv.is_file():
        with open(output_csv, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            reviewed_rows = list(reader)
        print(f"Loaded {len(reviewed_rows)} existing reviewed rows.")

    with open(input_csv, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        raw_rows = list(reader)

    print(f"Starting labeling session for {len(raw_rows)} tasks.")
    print("Commands: [Enter]=Accept weak label | 'e'=Easy | 'h'=Hard | 's'=Skip | 'q'=Save and quit\n")

    for i, row in enumerate(raw_rows, 1):
        task_text = row["task_text"]
        weak_label = row.get("weak_label", "easy")
        node = row.get("node", "developer")

        print(f"[{i}/{len(raw_rows)}] [{node}] {task_text}")
        print(f"  Weak label: [{weak_label}] -> ", end="", flush=True)

        try:
            choice = input().strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\nAborted.")
            break

        if choice == "q":
            break
        elif choice == "s":
            continue
        elif choice == "e":
            final_label = "easy"
        elif choice == "h":
            final_label = "hard"
        else:
            final_label = weak_label

        reviewed_rows.append({
            "task_text": task_text,
            "node": node,
            "num_files": row.get("num_files", 1),
            "has_new_api": row.get("has_new_api", 0),
            "label": final_label,
            "source": "git+reviewed",
        })

    output_csv.parent.mkdir(parents=True, exist_ok=True)
    with open(output_csv, "w", newline="", encoding="utf-8") as f:
        fieldnames = ["task_text", "node", "num_files", "has_new_api", "label", "source"]
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(reviewed_rows)

    print(f"\nSaved {len(reviewed_rows)} reviewed tasks to {output_csv}")


def main() -> None:
    p = argparse.ArgumentParser(description="Interactively label tasks.")
    p.add_argument("--src", type=Path, default=Path("knowledge/router/tasks_real_raw.csv"))
    p.add_argument("--out", type=Path, default=Path("knowledge/router/tasks_real.csv"))
    args = p.parse_args()
    label_tasks(args.src, args.out)


if __name__ == "__main__":
    main()
