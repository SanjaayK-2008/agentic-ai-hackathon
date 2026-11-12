"""Entry point for `python -m knowledge.kb <command>`."""
import sys


def main() -> None:
    if len(sys.argv) >= 2 and sys.argv[1] == "audit":
        from knowledge.kb.audit import _cli_main
        _cli_main()
    else:
        print(f"Unknown command: {sys.argv[1] if len(sys.argv) > 1 else '(none)'}")
        sys.exit(2)


if __name__ == "__main__":
    main()
