"""The README's error demos are real: each `sargam check` transcript matches what the CLI prints."""

import re
from pathlib import Path

import pytest

from sargam.cli import main

ROOT = Path(__file__).resolve().parent.parent
README = (ROOT / "README.md").read_text(encoding="utf-8")
TRANSCRIPTS = re.findall(
    r"```console\n\$ sargam check (examples/errors/\S+)\n(.*?)\n```", README, flags=re.S
)


def test_every_error_demo_has_a_file_and_a_transcript():
    shipped = sorted(p.as_posix() for p in (ROOT / "examples" / "errors").glob("*.sargam"))
    assert sorted({path for path, _ in TRANSCRIPTS}) == [
        str(Path(p).relative_to(ROOT).as_posix()) for p in shipped
    ]


@pytest.mark.parametrize("path, shown", TRANSCRIPTS, ids=[p for p, _ in TRANSCRIPTS])
def test_readme_transcript_matches_the_cli(path, shown, capsys, monkeypatch):
    monkeypatch.chdir(ROOT)
    code = main(["check", path])
    printed = capsys.readouterr()
    assert (printed.err + printed.out).rstrip("\n") == shown
    assert code == (0 if path.endswith("leaky.sargam") else 1)
