"""Offline tests for the hallucinated-symbol guard and symbol index."""
import os

from knowledge.guards import symbols
from knowledge.guards.symbols import check_symbols


class FakeCursor:
    def __init__(self, log, rows):
        self.log = log
        self.rows = rows

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql, params=None):
        self.log.append((sql, params))

    def fetchall(self):
        return list(self.rows)


class FakeConn:
    def __init__(self, log, rows):
        self.log = log
        self.rows = rows

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def cursor(self):
        return FakeCursor(self.log, self.rows)

    def close(self):
        pass


def _offline_guard(monkeypatch, index):
    monkeypatch.setattr(symbols, "_fetch_symbols", lambda: dict(index))
    monkeypatch.setattr(symbols, "_record_guard", lambda *args, **kwargs: None)


def test_real_internal_import_passes(monkeypatch):
    _offline_guard(monkeypatch, {"Button": 1})
    report = check_symbols('import { Button } from "./ui/button";\n', "ts")
    assert report.ok is True
    assert report.unknown == []
    assert report.arity_mismatches == []


def test_invented_import_flagged_with_suggestion(monkeypatch):
    _offline_guard(monkeypatch, {"Button": 1})
    report = check_symbols('import { Buton } from "./ui/button";\n', "ts")
    assert report.ok is False
    assert [item.symbol for item in report.unknown] == ["Buton"]
    assert report.unknown[0].suggestion == "Button"


def test_wrong_arity_flagged(monkeypatch):
    _offline_guard(monkeypatch, {"parseConfig": 2})
    report = check_symbols("const cfg = parseConfig(options);\n", "ts")
    assert report.ok is False
    assert len(report.arity_mismatches) == 1
    mismatch = report.arity_mismatches[0]
    assert (mismatch.symbol, mismatch.expected, mismatch.got) == ("parseConfig", 2, 1)


def test_third_party_import_ignored(monkeypatch):
    _offline_guard(monkeypatch, {"Button": 1})
    report = check_symbols('import { useState } from "react";\n', "ts")
    assert report.ok is True
    assert report.unknown == []


def test_invalid_syntax_does_not_crash(monkeypatch, tmp_path):
    _offline_guard(monkeypatch, {"Button": 1})
    report = check_symbols("export function broken( {", "ts")
    assert report.ok in (True, False)

    bad_file = tmp_path / "bad.py"
    bad_file.write_text("def broken(:\n", encoding="utf-8")
    log = []
    monkeypatch.setattr(symbols, "_connect", lambda: FakeConn(log, []))
    assert symbols.index_symbols([str(tmp_path)]) == 0


def test_deleted_files_drop_symbols(monkeypatch, tmp_path):
    source = tmp_path / "keep.ts"
    source.write_text("export function keep(a: string) {}\n", encoding="utf-8")
    gone = os.path.normpath(str(tmp_path / "gone.ts"))
    log = []
    rows = [(os.path.normpath(str(source)),), (gone,)]
    monkeypatch.setattr(symbols, "_connect", lambda: FakeConn(log, rows))

    written = symbols.index_symbols([str(tmp_path)])

    assert written >= 1
    deletes = [
        params
        for sql, params in log
        if sql.startswith("DELETE FROM kb_symbols") and params == (gone,)
    ]
    assert deletes
