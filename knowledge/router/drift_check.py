import argparse
import csv
import json
from pathlib import Path
import sys

from knowledge.config import SMALL_MODEL
from knowledge.router.router import DifficultyRouter

METRICS_PATH = Path(__file__).resolve().parent / "metrics.json"


def check_drift(recent_csv: Path) -> None:
    if not recent_csv.is_file():
        print(f"Recent tasks CSV not found: {recent_csv}", file=sys.stderr)
        return

    training_share = 0.50
    if METRICS_PATH.is_file():
        try:
            m = json.loads(METRICS_PATH.read_text(encoding="utf-8"))
            training_share = float(m.get("pct_routed_small", 0.50))
        except Exception:
            pass

    router = DifficultyRouter()
    small_count = 0
    total = 0

    with open(recent_csv, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            total += 1
            d = router.route(row.get("task_text", ""), row.get("node", "developer"))
            if d.model == SMALL_MODEL:
                small_count += 1

    if total == 0:
        print("No tasks found in CSV.")
        return

    recent_share = small_count / total
    gap_points = abs(recent_share - training_share) * 100.0

    print(f"Training share routed small: {training_share * 100.0:.1f}%")
    print(f"Recent share routed small:   {recent_share * 100.0:.1f}% ({small_count}/{total})")
    print(f"Absolute gap:                {gap_points:.1f} percentage points")

    if gap_points > 20.0:
        print("\n[WARNING] Distribution drift detected! The gap exceeds 20 percentage points.")
    else:
        print("\nDistribution is stable (gap <= 20 points).")


def main() -> None:
    p = argparse.ArgumentParser(description="Check routing distribution drift.")
    p.add_argument("--csv", type=Path, required=True, help="Path to recent tasks CSV")
    args = p.parse_args()
    check_drift(args.csv)


if __name__ == "__main__":
    main()
