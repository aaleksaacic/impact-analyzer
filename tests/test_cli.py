import sys

import pytest
from pytest import CaptureFixture, MonkeyPatch

from src.impact_analyzer.cli import main


def test_help_prints_help(monkeypatch: MonkeyPatch, capsys: CaptureFixture[str]):
    monkeypatch.setattr(sys, "argv", ["impact-analyzer", "--help"])

    with pytest.raises(SystemExit) as se:
        main()

    assert se.value.code == 0

    out = capsys.readouterr().out
    for s in ["usage:", "impact-analyzer", "--version", "--help"]:
        assert s in out
