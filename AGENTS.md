# AGENTS.md

- Python 3.11
- Postgres+pgvector
- sentence-transformers local models only
- settings only via knowledge/config.py
- shared types only in knowledge/contracts.py, frozen after day 1
- offline tests (mock embedder, CrossEncoder, LLM)
- parameterized SQL only
- logging not print
- code files only
