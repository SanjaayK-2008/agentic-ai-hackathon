"""Repository repair audit.

Reads docs/BUILD_PROGRESS.md, checks that every item's referenced files exist, verifies cross-file
`from knowledge... import ...` names, and (with --sync) writes docs/REPAIR_REPORT.md.

Deterministic and offline: never connects to the database, never imports project modules.
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROGRESS = ROOT / "docs" / "BUILD_PROGRESS.md"
REPORT = ROOT / "docs" / "REPAIR_REPORT.md"
log = logging.getLogger("repair_audit")

ITEM_RE = re.compile(r"^- \[(x| )\] (\d+\.\d+) (.+)$")
REF_RE = re.compile(
    r"(?<![\w/])((?:knowledge|scripts|tests|docs|contracts)/[\w./-]+\.(?:py|sql|txt|ps1|md|json)"
    r"|README\.md|pyproject\.toml|\.env\.example)"
)
IMPORT_RE = re.compile(r"^\s*from\s+(knowledge[\w.]*)\s+import\s+(\([^)]*\)|[^\n#]+)", re.M)
TEST_RE = re.compile(r"^\s*(?:async\s+)?def\s+(test_\w+)", re.M)

PRIORITY_MODULES = [
    "knowledge/kb/store.py",
    "knowledge/kb/reader.py",
    "knowledge/router/guarded_route.py",
    "knowledge/metering/tracker.py",
    "knowledge/metering/budget.py",
    "knowledge/adapter.py",
    "knowledge/escalation.py",
    "knowledge/lessons.py",
    "knowledge/state.py",
    "knowledge/prompt_compiler.py",
]


@dataclass
class Item:
    item_id: str
    checked: bool
    text: str
    refs: list[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        if self.checked:
            return "DONE"
        if not self.refs:
            return "PARTIAL"
        missing = [ref for ref in self.refs if not (ROOT / ref).is_file()]
        return "MISSING" if missing else "PARTIAL"

    @property
    def evidence(self) -> str:
        parts = []
        for ref in self.refs:
            parts.append(f"{ref} {'ok' if (ROOT / ref).is_file() else 'MISSING'}")
        return "; ".join(parts) or "no file reference"


def parse_items() -> list[Item]:
    if not PROGRESS.is_file():
        raise FileNotFoundError(f"missing {PROGRESS}")
    items: list[Item] = []
    for line in PROGRESS.read_text(encoding="utf-8").splitlines():
        match = ITEM_RE.match(line)
        if not match:
            continue
        refs = list(dict.fromkeys(REF_RE.findall(match.group(3))))
        items.append(Item(match.group(2), match.group(1) == "x", match.group(3).strip(), refs))
    return items


def module_path(module: str) -> Path | None:
    parts = module.split(".")
    base = ROOT.joinpath(*parts)
    if base.with_suffix(".py").is_file():
        return base.with_suffix(".py")
    if (base / "__init__.py").is_file():
        return base / "__init__.py"
    return None


def defines(text: str, name: str) -> bool:
    escaped = re.escape(name)
    patterns = [
        rf"^\s*(?:async\s+)?def\s+{escaped}\b",
        rf"^\s*class\s+{escaped}\b",
        rf"^\s*{escaped}\s*(?::[^=\n]+)?=",
        rf"^\s*from\s+\S+\s+import\s+.*\b{escaped}\b",
        rf"[\"']{escaped}[\"']",
    ]
    return any(re.search(pattern, text, re.M) for pattern in patterns)


def is_submodule(module: str, name: str) -> bool:
    if module == "knowledge":
        base = ROOT / "knowledge" / name
    else:
        base = module_path(module)
        if base is None:
            return False
        parent = base.parent
        base = parent / name
    return base.with_suffix(".py").is_file() or (base / "__init__.py").is_file()


def check_imports() -> tuple[int, list[str], list[str]]:
    resolved = 0
    unresolved: list[str] = []
    missing_modules: list[str] = []
    for path in sorted((ROOT / "knowledge").rglob("*.py")):
        try:
            text = path.read_text(encoding="utf-8")
        except Exception as exc:
            unresolved.append(f"{path.relative_to(ROOT)}: unreadable ({exc})")
            continue
        for module, raw_names in IMPORT_RE.findall(text):
            target = module_path(module)
            if target is None:
                missing_modules.append(f"{module} (imported by {path.relative_to(ROOT)})")
                continue
            target_text = target.read_text(encoding="utf-8")
            cleaned = raw_names.strip().strip("()")
            for part in cleaned.split(","):
                name = part.strip().split(" as ")[0].strip()
                if not name or name == "*":
                    continue
                if is_submodule(module, name) or defines(target_text, name):
                    resolved += 1
                else:
                    unresolved.append(
                        f"{path.relative_to(ROOT)}: from {module} import {name} (not defined)"
                    )
    return resolved, unresolved, missing_modules


def test_counts() -> list[tuple[str, int, str]]:
    test_texts: list[tuple[str, str]] = []
    tests_dir = ROOT / "tests"
    if tests_dir.is_dir():
        for path in sorted(tests_dir.glob("test_*.py")):
            test_texts.append((path.name, path.read_text(encoding="utf-8")))
    rows: list[tuple[str, int, str]] = []
    for module in PRIORITY_MODULES:
        rel = Path(module)
        if not (ROOT / module).is_file():
            rows.append((module, 0, "file missing"))
            continue
        dotted = module.replace("/", ".").removesuffix(".py").replace(".__init__", "")
        count = 0
        names: list[str] = []
        for name, text in test_texts:
            if dotted in text:
                found = TEST_RE.findall(text)
                count += len(found)
                if found:
                    names.append(name)
        note = ", ".join(sorted(set(names))) if names else "no test file references this module"
        rows.append((module, count, note))
    return rows


def render(items: list[Item], imports: tuple[int, list[str], list[str]], tests: list[tuple[str, int, str]]) -> str:
    counts = {"DONE": 0, "PARTIAL": 0, "MISSING": 0}
    for item in items:
        counts[item.status] += 1
    lines = [
        "# Repair report",
        "",
        "Generated by `python scripts/repair_audit.py --sync`. Do not edit by hand.",
        "",
        "## Summary",
        "",
        f"- Items: {len(items)} total, {counts['DONE']} DONE, {counts['PARTIAL']} PARTIAL, {counts['MISSING']} MISSING.",
        f"- Cross-file imports: {imports[0]} resolved, {len(imports[1])} unresolved, "
        f"{len(imports[2])} missing modules.",
        "",
        "## Items",
        "",
        "| Item | Status | Evidence |",
        "| --- | --- | --- |",
    ]
    for item in items:
        lines.append(f"| {item.item_id} {item.text} | {item.status} | {item.evidence} |")
    open_items = [item for item in items if item.status != "DONE"]
    lines += ["", "## Open items (dependency order)", ""]
    if open_items:
        for item in open_items:
            lines.append(f"- {item.item_id} [{item.status}]: {item.text}")
    else:
        lines.append("- none")
    lines += ["", "## Cross-file imports", ""]
    lines.append(f"- Resolved: {imports[0]}")
    if imports[2]:
        lines.append("- Missing modules:")
        lines += [f"  - {entry}" for entry in imports[2]]
    if imports[1]:
        lines.append("- Unresolved names:")
        lines += [f"  - {entry}" for entry in imports[1]]
    if not imports[1] and not imports[2]:
        lines.append("- No unresolved imports.")
    lines += ["", "## Test coverage (priority modules)", "", "| Module | test functions | note |", "| --- | --- | --- |"]
    for module, count, note in tests:
        lines.append(f"| {module} | {count} | {note} |")
    lines += ["", "## Next actions", ""]
    actionable = [item for item in open_items if item.status in {"MISSING", "PARTIAL"}]
    if actionable:
        lines += [f"- Fix {item.item_id} ({item.status}): {item.text}" for item in actionable[:8]]
    else:
        lines.append("- No PARTIAL or MISSING items.")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    parser = argparse.ArgumentParser(description="Audit BUILD_PROGRESS items against the repository.")
    parser.add_argument("--sync", action="store_true", help="Write docs/REPAIR_REPORT.md")
    parser.add_argument("--json", action="store_true", help="Print the audit as JSON")
    args = parser.parse_args(argv)

    items = parse_items()
    imports = check_imports()
    tests = test_counts()
    counts = {"DONE": 0, "PARTIAL": 0, "MISSING": 0}
    for item in items:
        counts[item.status] += 1

    if args.sync:
        REPORT.write_text(render(items, imports, tests), encoding="utf-8")
        log.info("wrote %s", REPORT.relative_to(ROOT))
    if args.json:
        payload = {
            "items": [
                {"id": item.item_id, "status": item.status, "refs": item.refs, "text": item.text}
                for item in items
            ],
            "imports": {"resolved": imports[0], "unresolved": imports[1], "missing_modules": imports[2]},
            "tests": [{"module": module, "tests": count, "note": note} for module, count, note in tests],
        }
        log.info(json.dumps(payload, indent=2))
    else:
        log.info(
            "items=%d done=%d partial=%d missing=%d imports_resolved=%d imports_unresolved=%d",
            len(items),
            counts["DONE"],
            counts["PARTIAL"],
            counts["MISSING"],
            imports[0],
            len(imports[1]),
        )
        for item in items:
            if item.status != "DONE":
                log.info("%-8s %-8s %s", item.item_id, item.status, item.text)
        for entry in imports[1][:10]:
            log.info("IMPORT  %s", entry)
        for entry in imports[2][:10]:
            log.info("MODULE  %s", entry)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
