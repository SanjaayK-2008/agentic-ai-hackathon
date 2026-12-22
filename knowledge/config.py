import json
import os
from pathlib import Path


def _csv_env(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    raw = os.getenv(name)
    if raw is None:
        return default
    return tuple(item.strip() for item in raw.split(",") if item.strip())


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
MAX_CONTEXT_TOKENS: int = int(os.getenv("MAX_CONTEXT_TOKENS", "28000"))
CHARS_PER_TOKEN: float = float(os.getenv("CHARS_PER_TOKEN", "3.8"))
TOKEN_SAFETY: float = float(os.getenv("TOKEN_SAFETY", "1.10"))
CONTEXT_MAX_SCAN_FILES: int = int(os.getenv("CONTEXT_MAX_SCAN_FILES", "5000"))
CONTEXT_MAX_SCAN_BYTES: int = int(os.getenv("CONTEXT_MAX_SCAN_BYTES", "200000"))
PINNED_FILE_CAP_BYTES: int = int(os.getenv("PINNED_FILE_CAP_BYTES", "24000"))
TARGET_FILE_CAP_BYTES: int = int(os.getenv("TARGET_FILE_CAP_BYTES", "80000"))
IMPORT_FILE_CAP_BYTES: int = int(os.getenv("IMPORT_FILE_CAP_BYTES", "40000"))
L3_MAX_FILES: int = int(os.getenv("L3_MAX_FILES", "24"))
L4_MAX_FILES: int = int(os.getenv("L4_MAX_FILES", "8"))
L4_FILE_CAP_BYTES: int = int(os.getenv("L4_FILE_CAP_BYTES", "60000"))
STDERR_MAX_LINES: int = int(os.getenv("STDERR_MAX_LINES", "40"))
SANDBOX_ROOT_PREFIXES: tuple[str, ...] = _csv_env(
    "SANDBOX_ROOT_PREFIXES", ("/workspace", "/app", "/usr/src/app")
)
REPO_MAP_MAX_SYMBOLS_PER_FILE: int = int(os.getenv("REPO_MAP_MAX_SYMBOLS_PER_FILE", "40"))
PAGERANK_DAMPING: float = float(os.getenv("PAGERANK_DAMPING", "0.85"))
PAGERANK_ITERS: int = int(os.getenv("PAGERANK_ITERS", "50"))
PAGERANK_TOL: float = float(os.getenv("PAGERANK_TOL", "1e-9"))
CONTEXT_CACHE_DIR: str = os.getenv("CONTEXT_CACHE_DIR", ".context_cache")
CONTEXT_DISK_CACHE: bool = os.getenv("CONTEXT_DISK_CACHE", "false").lower() in ("true", "1", "yes")
CONTEXT_USE_KB: bool = os.getenv("CONTEXT_USE_KB", "true").lower() in ("true", "1", "yes")
PINNED_FILES: tuple[str, ...] = _csv_env(
    "PINNED_FILES",
    (
        "package.json",
        "pyproject.toml",
        "go.mod",
        "Cargo.toml",
        "prisma/schema.prisma",
        "openapi.json",
        "openapi.yaml",
        "src/types/global.d.ts",
        "models.py",
        "src/models.py",
        ".env.example",
    ),
)
HARD_IGNORE_DIRS: tuple[str, ...] = _csv_env(
    "HARD_IGNORE_DIRS",
    ("node_modules", "dist", "build", ".git", ".next", ".venv", "venv", "__pycache__", "coverage", ".context_cache"),
)
HARD_IGNORE_FILES: tuple[str, ...] = _csv_env(
    "HARD_IGNORE_FILES",
    ("package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "Cargo.lock", "*.min.js", "*.map", ".env*"),
)
PROMPT_BUDGET_TOKENS: int = int(
    os.getenv("PROMPT_BUDGET_TOKENS", str(MAX_CONTEXT_TOKENS + 8000))
)
EVENTS_ENABLED: bool = os.getenv("EVENTS_ENABLED", "true").lower() in ("true", "1", "yes")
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
