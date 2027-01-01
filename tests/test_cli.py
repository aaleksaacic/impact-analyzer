import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from pytest import CaptureFixture, MonkeyPatch

from impact_analyzer.graph import connection
from src.impact_analyzer.cli import main


def test_help_prints_help(monkeypatch: MonkeyPatch, capsys: CaptureFixture[str]):
    monkeypatch.setattr(sys, "argv", ["impact-analyzer", "--help"])

    with pytest.raises(SystemExit) as se:
        main()

    assert se.value.code == 0

    out = capsys.readouterr().out
    for s in ["usage:", "impact-analyzer", "--version", "--help"]:
        assert s in out


def run_check_db(monkeypatch: MonkeyPatch) -> int:
    monkeypatch.setattr(sys, "argv", ["impact-analyzer", "check-db"])
    with pytest.raises(SystemExit) as se:
        main()
    return se.value.code


def test_check_db_connects(monkeypatch: MonkeyPatch, capsys: CaptureFixture[str]):
    monkeypatch.setenv("NEO4J_PASSWORD", "db-secret")
    connection_db = MagicMock()
    connection_db.return_value.__enter__.return_value.uri = "bolt://db:7687"
    monkeypatch.setattr(connection, "ConnectionDB", connection_db)

    assert run_check_db(monkeypatch) == 0
    assert "Connected to Neo4j at bolt://db:7687" in capsys.readouterr().out


def test_check_db_names_missing_setting(
    monkeypatch: MonkeyPatch, capsys: CaptureFixture[str], tmp_path: Path
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("NEO4J_PASSWORD", raising=False)

    assert run_check_db(monkeypatch) == 1
    assert "NEO4J_PASSWORD" in capsys.readouterr().err
