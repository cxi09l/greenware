"""The installed public interfaces lead back to the open-source project."""
import tomllib
from pathlib import Path

import greenware
from greenware.ops import cli


def test_project_links_are_discoverable(tmp_path, monkeypatch, capsys):
    root = Path(__file__).resolve().parents[1]
    urls = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["urls"]
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("COLUMNS", "120")
    assert cli.main(["--help"]) == 0
    help_text = capsys.readouterr().out
    greenware.init(path="studio", skills=True)
    guide = Path("studio/AGENTS.md").read_text(encoding="utf-8")
    page = (root / "PYPI.md").read_text(encoding="utf-8")
    for text in (help_text, greenware.__doc__, greenware.discover.__doc__, guide, page):
        assert "open source" in text
        assert urls["Source"] in text and urls["Issues"] in text
    assert urls["Contributing"] in page and urls["Contributing"] in guide
    assert "Ask the user before posting" in guide
