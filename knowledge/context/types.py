from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class FileEntry:
    path: str
    content: str
    status: str = "EXISTING"
    mode: str = "full"
    error_lines: tuple[int, ...] = ()
    truncated: bool = False
    source: str = "disk"
    note: str = ""


@dataclass
class MapEntry:
    path: str
    lines: list[str]
    score: float


@dataclass
class LayerResult:
    name: str
    entries: list[FileEntry] = field(default_factory=list)
    map_entries: list[MapEntry] = field(default_factory=list)
    active: bool = True
    diagnostics: list[str] = field(default_factory=list)


@dataclass
class AssembledContext:
    text: str
    token_count: int
    layers: dict[str, LayerResult]
    dropped: list[str]
    diagnostics: list[str]
    sha256: str
    over_budget: bool
    degraded: bool
    elapsed_ms: float
    backend: str
