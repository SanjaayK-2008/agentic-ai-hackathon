"""Entry point for `python -m knowledge.kb <command>`."""
import sys

USAGE = "usage: python -m knowledge.kb audit [--json]"


def main() -> None:
    if len(sys.argv) >= 2 and sys.argv[1] == "audit":
        from knowledge.kb.audit import _cli_main
        _cli_main()
    elif len(sys.argv) >= 2 and sys.argv[1] in ("-h", "--help"):
        print(USAGE)
    else:
        print(f"Unknown command: {sys.argv[1] if len(sys.argv) > 1 else '(none)'}")
        print(USAGE)
        sys.exit(2)


if __name__ == "__main__":
    main()
