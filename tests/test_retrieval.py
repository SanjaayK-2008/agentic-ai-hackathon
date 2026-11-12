import os
from pathlib import Path
from unittest.mock import MagicMock, patch
import pytest

from knowledge.chunker import chunk_file
from knowledge.config import CONTEXT_TOKEN_CAP
from knowledge.contracts import Chunk
from knowledge.rerank import Reranker
from knowledge.retrieve import assemble_context, search


def test_chunker_openapi_endpoints():
    yaml_text = """openapi: 3.0.3
paths:
  /auth/login:
    post:
      summary: Login
  /auth/register:
    post:
      summary: Register
  /payments/charge:
    post:
      summary: Charge
  /payments/{id}:
    get:
      summary: Get
"""
    chunks = chunk_file("api/openapi.yaml", yaml_text)
    assert len(chunks) == 4
    symbols = [c["metadata"]["symbol"] for c in chunks]
    assert "POST /payments/charge" in symbols
    assert "GET /payments/{id}" in symbols


def test_chunk_size_limit():
    long_text = "word " * 2000
    chunks = chunk_file("backend/service.ts", long_text)
    for c in chunks:
        assert c["token_count"] <= 500


def test_empty_corpus_returns_empty():
    with patch("knowledge.retrieve.get_conn") as mock_conn:
        mock_cur = MagicMock()
        mock_cur.fetchall.return_value = []
        mock_conn.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value = mock_cur
        with patch("knowledge.retrieve.embed_query", return_value=[0.1] * 384):
            results = search("test query", k=5, mode="vector")
            assert results == []


def test_kind_filter_works():
    with patch("knowledge.retrieve.get_conn") as mock_conn:
        mock_cur = MagicMock()
        mock_cur.fetchall.return_value = [("ui/Button.tsx", 0, "component", "button content")]
        mock_conn.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value = mock_cur
        with patch("knowledge.retrieve.embed_query", return_value=[0.1] * 384):
            res = search("button", k=5, kinds=["component"], mode="vector")
            assert len(res) == 1
            assert res[0]["kind"] == "component"


def test_rrf_both_outranks_single():
    c1: Chunk = {"source_path": "file1.ts", "chunk_index": 0, "kind": "code", "content": "c1", "token_count": 5}
    c2: Chunk = {"source_path": "file2.ts", "chunk_index": 0, "kind": "code", "content": "c2", "token_count": 5}

    with patch("knowledge.retrieve.search_vector", return_value=[c1, c2]):
        with patch("knowledge.retrieve.search_fts", return_value=[c1]):
            res = search("query", k=2, mode="hybrid")
            assert res[0]["source_path"] == "file1.ts"


def test_reranker_reorders_with_stub():
    c1: Chunk = {"source_path": "f1.ts", "chunk_index": 0, "kind": "c", "content": "low relevance", "token_count": 2}
    c2: Chunk = {"source_path": "f2.ts", "chunk_index": 0, "kind": "c", "content": "high relevance", "token_count": 2}

    reranker = Reranker()
    stub_model = MagicMock()
    stub_model.predict.return_value = [0.1, 0.9]
    reranker._model = stub_model

    res = reranker.rerank("high", [c1, c2], top_n=2)
    assert res[0]["source_path"] == "f2.ts"
    assert res[0]["score"] == 0.9


def test_reranker_fallback_on_error():
    c1: Chunk = {"source_path": "f1.ts", "chunk_index": 0, "kind": "c", "content": "c1", "token_count": 2}
    c2: Chunk = {"source_path": "f2.ts", "chunk_index": 0, "kind": "c", "content": "c2", "token_count": 2}

    reranker = Reranker()
    stub_model = MagicMock()
    stub_model.predict.side_effect = RuntimeError("model inference failed")
    reranker._model = stub_model

    res = reranker.rerank("query", [c1, c2], top_n=2)
    assert [c["source_path"] for c in res] == ["f1.ts", "f2.ts"]


def test_assemble_context_token_cap():
    c1: Chunk = {"source_path": "f1.ts", "chunk_index": 0, "kind": "c", "content": "abc " * 2000, "token_count": 2000}
    with patch("knowledge.retrieve.search", return_value=[c1]):
        result = assemble_context("test task", mode="vector")
        assert result.token_count <= CONTEXT_TOKEN_CAP
        assert "MANDATORY REPOSITORY DESIGN CONTRACTS" in result.context
