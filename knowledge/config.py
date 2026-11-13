import json
import os
from pathlib import Path

DATABASE_URL: str = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/knowledge")
EMBED_MODEL: str = os.getenv("EMBED_MODEL", "BAAI/bge-small-en-v1.5")
MAX_FILES: int = int(os.getenv("MAX_FILES", "50"))
MAX_FILE_BYTES: int = int(os.getenv("MAX_FILE_BYTES", "50000"))
MAX_CHUNKS: int = int(os.getenv("MAX_CHUNKS", "500"))
TOP_K: int = int(os.getenv("TOP_K", "5"))
CONTEXT_TOKEN_CAP: int = int(os.getenv("CONTEXT_TOKEN_CAP", "1200"))
CHUNK_TOKENS: int = int(os.getenv("CHUNK_TOKENS", "400"))
CHUNK_OVERLAP: int = int(os.getenv("CHUNK_OVERLAP", "80"))
RRF_K: int = int(os.getenv("RRF_K", "60"))
RERANK_MODEL: str = os.getenv("RERANK_MODEL", "BAAI/bge-reranker-base")
TOP_N: int = int(os.getenv("TOP_N", "5"))
CANDIDATES: int = int(os.getenv("CANDIDATES", "20"))
RERANK_ENABLED: bool = os.getenv("RERANK_ENABLED", "true").lower() in ("true", "1", "yes")
SESSION_BUDGET_USD: float = float(os.getenv("SESSION_BUDGET_USD", "10.0"))
KB_STALE_DAYS: int = int(os.getenv("KB_STALE_DAYS", "14"))
SLACK_WEBHOOK_URL: str = os.getenv("SLACK_WEBHOOK_URL", "")
LESSON_TOP_K: int = int(os.getenv("LESSON_TOP_K", "2"))
PROMPT_BUDGET_TOKENS: int = int(os.getenv("PROMPT_BUDGET_TOKENS", "6000"))
EVENTS_ENABLED: bool = os.getenv("EVENTS_ENABLED", "true").lower() in ("true", "1", "yes")
CONTEXT_USE_KB: bool = os.getenv("CONTEXT_USE_KB", "true").lower() in ("true", "1", "yes")
RETRAIN_MIN_ROWS: int = int(os.getenv("RETRAIN_MIN_ROWS", "20"))
API_HOST: str = os.getenv("API_HOST", "127.0.0.1")
API_PORT: int = int(os.getenv("API_PORT", "8000"))

MODELS_FILE = Path(__file__).resolve().parent / "models.json"
PRICING_FILE = Path(__file__).resolve().parent / "pricing.json"

_models_data = {}
if MODELS_FILE.is_file():
    try:
        _models_data = json.loads(MODELS_FILE.read_text(encoding="utf-8"))
    except Exception:
        pass

SMALL_MODEL: str = os.getenv("SMALL_MODEL", _models_data.get("small", {}).get("id", "claude-3-haiku-20240307"))
LARGE_MODEL: str = os.getenv("LARGE_MODEL", _models_data.get("large", {}).get("id", "claude-3-5-sonnet-20241022"))
if os.getenv("STRICT_MODELS", "false").lower() in ("true", "1") and (not SMALL_MODEL or not LARGE_MODEL):
    raise ValueError("Model ID is empty in strict mode")
