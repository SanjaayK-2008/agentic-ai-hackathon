"""Export the SDLCState JSON schema to contracts/."""
import json
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from knowledge.state import SDLCState  # noqa: E402

log = logging.getLogger(__name__)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    target = ROOT / "contracts" / "sdlc_state.schema.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    schema = SDLCState.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["title"] = "SDLCState"
    target.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")
    log.info("wrote %s", target)


if __name__ == "__main__":
    main()
