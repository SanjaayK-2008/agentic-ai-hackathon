"""Command line runner for the deterministic SDLC pipeline."""
from __future__ import annotations

import argparse
import json
import logging
import sys

from knowledge.orchestrator import run_pipeline

logger = logging.getLogger("knowledge.cli")


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.ERROR, format="%(message)s", stream=sys.stdout)
    logger.setLevel(logging.INFO)
    parser = argparse.ArgumentParser(description="Run the guardrailed SDLC pipeline on a ticket.")
    parser.add_argument("ticket", nargs="?", default="Add a greeting banner to the settings page")
    parser.add_argument("--session-id", default=None)
    parser.add_argument("--workspace", default=None, help="Directory to write generated deliverables into")
    parser.add_argument("--hallucination", action="store_true", help="Inject a hallucinated import into developer/qa")
    parser.add_argument("--failure", action="store_true", help="Force the developer node to fail until escalation")
    parser.add_argument("--json", action="store_true", help="Print the full run report as JSON")
    args = parser.parse_args(argv)

    report = run_pipeline(
        args.ticket,
        session_id=args.session_id,
        workspace=args.workspace,
        inject_hallucination=args.hallucination,
        inject_failure=args.failure,
    )

    if args.json:
        logger.info(json.dumps(report, indent=2))
    else:
        logger.info("session: %s", report["session_id"])
        logger.info("status:  %s", report["status"])
        logger.info("models:  %s", report["model_calls"])
        logger.info("cost:    %s", report["cost"])
        for node in report["nodes"]:
            logger.info(
                "  %-10s %-9s model=%-28s attempts=%s",
                node["node"],
                node["status"],
                node.get("model", "-"),
                node.get("attempts", 0),
            )
        if report.get("escalation"):
            logger.info("escalation: %s", report["escalation"]["reason"])

    if report["status"] == "escalated":
        return 2
    if report["status"] == "error":
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
