import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from pytest import CaptureFixture, MonkeyPatch

from impact_analyzer.graph import connection, writer
from src.impact_analyzer.cli import main


def test_help_prints_help(monkeypatch: MonkeyPatch, capsys: CaptureFixture[str]):
    monkeypatch.setattr(sys, "argv", ["impact-analyzer", "--help"])

    with pytest.raises(SystemExit) as se:
        main()

    assert se.value.code == 0

    out = capsys.readouterr().out
    for s in ["usage:", "impact-analyzer", "--version", "--help"]:
        assert s in out


def run(monkeypatch: MonkeyPatch, *args: str):
    monkeypatch.setattr(sys, "argv", ["impact-analyzer", *args])
    main()


@pytest.fixture
def connection_db(monkeypatch: MonkeyPatch) -> MagicMock:
    monkeypatch.setenv("NEO4J_PASSWORD", "db-secret")
    connection_db = MagicMock()
    connection_db.return_value.__enter__.return_value.uri = "bolt://db:7687"
    monkeypatch.setattr(connection, "ConnectionDB", connection_db)
    return connection_db


def test_check_db_connects(
    monkeypatch: MonkeyPatch, capsys: CaptureFixture[str], connection_db: MagicMock
):
    run(monkeypatch, "check-db")

    assert "Connected to Neo4j at bolt://db:7687" in capsys.readouterr().out


def test_check_db_names_missing_setting(
    monkeypatch: MonkeyPatch, capsys: CaptureFixture[str], tmp_path: Path
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("NEO4J_PASSWORD", raising=False)

    with pytest.raises(SystemExit) as se:
        run(monkeypatch, "check-db")

    assert se.value.code == 1
    assert "NEO4J_PASSWORD" in capsys.readouterr().err


def test_scan_writes_graph(monkeypatch: MonkeyPatch, tmp_path: Path, connection_db: MagicMock):
    write = MagicMock()
    monkeypatch.setattr(writer, "write", write)
    (tmp_path / "app.py").write_text("def run(): pass\n", encoding="utf-8")

    run(monkeypatch, "scan", str(tmp_path))

    _, result, path = write.call_args.args
    assert [func.id for func in result.functions] == ["app.run"]
    assert path == tmp_path


@pytest.mark.parametrize(
    ("directory", "message"), [("missing", "not found"), (".", "No Python files")]
)
def test_scan_of_wrong_directory_does_not_write(
    monkeypatch: MonkeyPatch,
    tmp_path: Path,
    connection_db: MagicMock,
    directory: str,
    message: str,
):
    write = MagicMock()
    monkeypatch.setattr(writer, "write", write)

    with pytest.raises(SystemExit, match=message):
        run(monkeypatch, "scan", str(tmp_path / directory))

    write.assert_not_called()
