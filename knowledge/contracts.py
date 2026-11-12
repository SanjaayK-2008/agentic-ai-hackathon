from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, TypedDict


class ChunkMetadata(TypedDict, total=False):
    file_name: str
    language: str
    symbol: str


class Chunk(TypedDict, total=False):
    content: str
    chunk_index: int
    kind: str
    token_count: int
    source_path: str
    score: float
    metadata: ChunkMetadata


class FileSha(TypedDict):
    source_path: str
    sha256: str


@dataclass
class IngestStats:
    files_seen: int = 0
    files_skipped: int = 0
    files_updated: int = 0
    chunks_written: int = 0
    chunks_deleted: int = 0


@dataclass
class ContextResult:
    context: str
    files: List[str] = field(default_factory=list)
    chunks: List[Chunk] = field(default_factory=list)
    latency_ms: float = 0.0
    token_count: int = 0


@dataclass
class RouteDecision:
    model: Optional[str]
    p_hard: float
    reason: str
    node: str


@dataclass
class UsageRecord:
    session_id: str
    ticket_id: str
    node: str
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: float
    retry_count: int = 0
    p_hard: float = 0.0


@dataclass
class BudgetStatus:
    spent_usd: float
    limit_usd: float
    remaining_usd: float
    state: str  # ok | warn | exceeded
