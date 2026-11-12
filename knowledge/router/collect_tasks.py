import argparse
import csv
from pathlib import Path
import re
import subprocess
import sys
from typing import Dict, List, Tuple


def guess_node(paths: List[str]) -> str:
    path_str = " ".join(paths).lower()
    if any(k in path_str for k in ["ui", "frontend", "components", "style"]):
        return "developer"
    if any(k in path_str for k in ["test", "spec", "tests"]):
        return "qa"
    if any(k in path_str for k in ["auth", "security", "permission", "crypto"]):
        return "security"
    if any(k in path_str for k in ["infra", "terraform", "docker", "deploy", "ci", "k8s"]):
        return "devops"
    return "developer"


def is_skipped_commit(subject: str) -> bool:
    sub_lower = subject.lower().strip()
    if sub_lower.startswith(("merge ", "bump ", "revert ")):
        return True
    if "typo" in sub_lower or "version bump" in sub_lower:
        return True
    return False


def collect_git_tasks(repo_path: Path, out_path: Path, limit: int = 300) -> None:
    repo = Path(repo_path).resolve()
    cmd = [
        "git", "-C", str(repo), "log", "--no-merges",
        "--pretty=format:COMMIT_START%n%s",
        "--numstat", f"-n{limit * 3}",
    ]
    try:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
        raw_output = proc.stdout
    except Exception as exc:
        sys.stderr.write(f"Failed to read git log from {repo}: {exc}\n")
        return

    commit_blocks = raw_output.split("COMMIT_START\n")
    rows = []

    for block in commit_blocks:
        if not block.strip():
            continue
        lines = block.strip().splitlines()
        subject = lines[0].strip()
        if not subject or is_skipped_commit(subject):
            continue

        numstat_lines = lines[1:]
        files = []
        lines_changed = 0

        for n_line in numstat_lines:
            parts = n_line.split("\t")
            if len(parts) >= 3:
                added = int(parts[0]) if parts[0].isdigit() else 0
                deleted = int(parts[1]) if parts[1].isdigit() else 0
                lines_changed += added + deleted
                files.append(parts[2].strip())

        num_files = len(files)
        paths_str = " ".join(files).lower()
        has_new_api = 1 if re.search(r"routes|controller|openapi|api", paths_str) else 0
        node = guess_node(files)

        is_hard = (
            num_files >= 6
            or lines_changed >= 250
            or bool(re.search(r"migrations|auth|payment", paths_str))
        )
        weak_label = "hard" if is_hard else "easy"

        rows.append({
            "task_text": subject,
            "node": node,
            "num_files": num_files,
            "lines_changed": lines_changed,
            "has_new_api": has_new_api,
            "weak_label": weak_label,
            "source": "git",
        })

        if len(rows) >= limit:
            break

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["task_text", "node", "num_files", "lines_changed", "has_new_api", "weak_label", "source"])
        writer.writeheader()
        writer.writerows(rows)

    print(f"Collected {len(rows)} tasks into {out_path}")


def main() -> None:
    p = argparse.ArgumentParser(description="Collect real tasks from git history.")
    p.add_argument("--repo", type=Path, default=Path("."))
    p.add_argument("--out", type=Path, default=Path("knowledge/router/tasks_real_raw.csv"))
    p.add_argument("--limit", type=int, default=300)
    args = p.parse_args()
    collect_git_tasks(args.repo, args.out, limit=args.limit)


if __name__ == "__main__":
    main()
