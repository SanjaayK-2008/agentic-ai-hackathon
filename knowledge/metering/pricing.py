import json
import logging
from pathlib import Path
from typing import Any, Dict, Tuple

logger = logging.getLogger("knowledge.pricing")
PRICING_FILE = Path(__file__).resolve().parent.parent / "pricing.json"

_PLACEHOLDER_RATES = {
    "small": {"in": 0.25, "out": 1.25},
    "large": {"in": 3.0, "out": 15.0},
}


def load_pricing() -> Tuple[Dict[str, Dict[str, float]], bool]:
    if not PRICING_FILE.is_file():
        return {}, False
    try:
        data = json.loads(PRICING_FILE.read_text(encoding="utf-8"))
        verified = bool(data.get("verified", False))
        rates: Dict[str, Dict[str, float]] = {}
        for m_id, m_rates in data.get("models", {}).items():
            in_rate = m_rates.get("input_per_mtok")
            out_rate = m_rates.get("output_per_mtok")
            if in_rate is not None and out_rate is not None and verified:
                rates[m_id] = {"in": float(in_rate), "out": float(out_rate)}
        return rates, verified and len(rates) > 0
    except Exception as exc:
        logger.warning("Failed loading pricing.json (%s), using placeholders", exc)
        return {}, False


RATES, PRICING_VERIFIED = load_pricing()


def cost_usd(model: str, in_tok: int, out_tok: int) -> float:
    rate = RATES.get(model)
    if not rate:
        # Fallback to placeholder rates based on model name
        tier = "small" if "haiku" in model.lower() or "small" in model.lower() else "large"
        rate = _PLACEHOLDER_RATES[tier]

    cost_in = (in_tok / 1_000_000.0) * rate["in"]
    cost_out = (out_tok / 1_000_000.0) * rate["out"]
    return cost_in + cost_out


def get_pricing_status() -> bool:
    return PRICING_VERIFIED
