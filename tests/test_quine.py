"""Quines: programs whose output is their own source, in every symmetric raga."""

import pytest

from sargam.cli import main
from sargam.decoder import decode
from sargam.errors import SargamError
from sargam.formatter import canonical
from sargam.lexer import parse
from sargam.quine import make_quine
from sargam.ragas import RAGAS, get_raga
from sargam.vm import run

SYMMETRIC = [name for name, raga in RAGAS.items() if raga.symmetric]


@pytest.mark.parametrize("raga", SYMMETRIC)
def test_quine_prints_itself(raga):
    source = make_quine(get_raga(raga))
    assert run(decode(parse(source))) == source


def test_quine_is_canonical_and_keeps_its_header():
    source = make_quine(get_raga("bhupali"), sa="D4", tempo=0.15)
    assert canonical(parse(source)) == source
    assert source.startswith("raag bhupali\nsa D4\ntempo 0.15\n---\nS R ,\n")
    assert run(decode(parse(source))) == source


def test_asymmetric_raga_is_refused():
    with pytest.raises(SargamError, match="asymmetric"):
        make_quine(get_raga("khamaj"))


def test_quine_cli(tmp_path, capsys):
    out = tmp_path / "q.sargam"
    assert main(["quine", "--raag", "malkauns", "-o", str(out)]) == 0
    assert main(["run", str(out)]) == 0
    assert capsys.readouterr().out == out.read_text(encoding="utf-8")
