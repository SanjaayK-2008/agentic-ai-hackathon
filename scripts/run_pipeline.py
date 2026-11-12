"""CLI wrapper: python scripts/run_pipeline.py "ticket text" [--workspace DIR]."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from knowledge.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
