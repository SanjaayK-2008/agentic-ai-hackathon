import argparse
import json
from pathlib import Path
import sys

MODELS_FILE = Path(__file__).resolve().parent / "models.json"
PRICING_FILE = Path(__file__).resolve().parent / "pricing.json"


def check_models(strict: bool = False) -> bool:
    missing = []
    verified = True

    if not MODELS_FILE.is_file():
        missing.append("models.json file missing")
        verified = False
    else:
        try:
            m_data = json.loads(MODELS_FILE.read_text(encoding="utf-8"))
            if not m_data.get("verified"):
                verified = False
                missing.append("models.json not verified")
            if not m_data.get("small", {}).get("id"):
                missing.append("models.json small.id missing")
            if not m_data.get("large", {}).get("id"):
                missing.append("models.json large.id missing")
        except Exception as e:
            missing.append(f"models.json parse error: {e}")
            verified = False

    if not PRICING_FILE.is_file():
        missing.append("pricing.json file missing")
        verified = False
    else:
        try:
            p_data = json.loads(PRICING_FILE.read_text(encoding="utf-8"))
            if not p_data.get("verified"):
                verified = False
                missing.append("pricing.json not verified")
            models = p_data.get("models", {})
            for m_key, m_val in models.items():
                if m_val.get("input_per_mtok") is None or m_val.get("output_per_mtok") is None:
                    missing.append(f"pricing.json rate missing for {m_key}")
        except Exception as e:
            missing.append(f"pricing.json parse error: {e}")
            verified = False

    print(f"Models and pricing verified: {verified}")
    if missing:
        print("Missing or unverified items:")
        for item in missing:
            print(f"- {item}")

    if strict and (not verified or missing):
        return False
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Check models and pricing verification.")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero if not verified")
    args = parser.parse_args()
    ok = check_models(strict=args.strict)
    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
