import argparse
import logging
import os
from pathlib import Path
import shutil
import sys

try:
    from knowledge.config import MAX_FILE_BYTES, MAX_FILES
except ImportError:
    from .config import MAX_FILE_BYTES, MAX_FILES

logger = logging.getLogger("knowledge.import_repo")

ALLOWED_EXTENSIONS = {
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".py",
    ".md",
    ".yaml",
    ".yml",
    ".json",
}
SKIP_DIRS = {"node_modules", ".git", "dist", "build"}


def is_lock_file(path: Path) -> bool:
    name_lower = path.name.lower()
    if name_lower.endswith(".lock"):
        return True
    if "lock" in name_lower and name_lower.endswith((".json", ".yaml", ".yml")):
        return True
    return False


def is_secret_file(path: Path) -> tuple[bool, str]:
    name_lower = path.name.lower()
    if name_lower.startswith(".env"):
        return True, "matches .env"
    if name_lower.endswith(".pem"):
        return True, "matches *.pem"
    if "key" in name_lower:
        return True, "contains 'key' in filename"
    try:
        content = path.read_text(encoding="utf-8", errors="ignore")
        if "BEGIN PRIVATE KEY" in content:
            return True, "contains 'BEGIN PRIVATE KEY'"
        if "api_key=" in content:
            return True, "contains 'api_key='"
    except Exception as exc:
        return True, f"read error: {exc}"
    return False, ""


def import_repo(src_dir: Path | str, dest_dir: Path | str) -> int:
    src_path = Path(src_dir).resolve()
    dest_path = Path(dest_dir).resolve()

    if not src_path.exists():
        logger.error("Source path does not exist: %s", src_path)
        return 0

    copied_count = 0

    for root_dir, dirnames, filenames in os.walk(src_path):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]

        for fname in filenames:
            if copied_count >= MAX_FILES:
                logger.info("Reached MAX_FILES limit (%d). Stopping.", MAX_FILES)
                return copied_count

            file_path = Path(root_dir) / fname
            rel_path = file_path.relative_to(src_path)

            if file_path.suffix.lower() not in ALLOWED_EXTENSIONS:
                logger.info("Skipped (unsupported extension): %s", rel_path)
                continue

            if is_lock_file(file_path):
                logger.info("Skipped (lock file): %s", rel_path)
                continue

            try:
                if file_path.stat().st_size > MAX_FILE_BYTES:
                    logger.info("Skipped (exceeds MAX_FILE_BYTES): %s", rel_path)
                    continue
            except OSError as exc:
                logger.info("Skipped (stat error %s): %s", exc, rel_path)
                continue

            is_secret, reason = is_secret_file(file_path)
            if is_secret:
                logger.info("Skipped (secret - %s): %s", reason, rel_path)
                continue

            target_file = dest_path / rel_path
            target_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(file_path, target_file)
            copied_count += 1
            logger.info("Copied: %s -> %s", rel_path, target_file)

    return copied_count


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    parser = argparse.ArgumentParser(description="Import repository into corpus.")
    parser.add_argument("--src", required=True, type=Path, help="Source path")
    parser.add_argument(
        "--dest",
        default=Path("knowledge/corpus/real"),
        type=Path,
        help="Destination path",
    )
    args = parser.parse_args()
    import_repo(args.src, args.dest)


if __name__ == "__main__":
    main()
