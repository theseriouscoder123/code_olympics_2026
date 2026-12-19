"""The tihai seal, and files encoded as ragas."""

import random

import pytest

from helpers import EXAMPLES_DIR
from sargam.cli import main
from sargam.decoder import decode
from sargam.encode import decode_program, encode_bytes
from sargam.errors import SargamError
from sargam.lexer import parse
from sargam.ragas import RAGAS, get_raga
from sargam.tihai import read_seal, seal, unsealed
from sargam.vm import run

HELLO = {
    name: (EXAMPLES_DIR / f"hello_{name}.sargam").read_text(encoding="utf-8") for name in RAGAS
}


@pytest.mark.parametrize("raga", list(RAGAS))
def test_seal_round_trip_and_behaviour(raga):
    sealed = seal(HELLO[raga])
    found = read_seal(parse(sealed))
    assert found is not None and found.intact and found.copies_agreeing == 3
    assert unsealed(sealed) == HELLO[raga]
    assert run(decode(parse(sealed))) == run(decode(parse(HELLO[raga]))) == "Hello, World!\n"


def test_unsealed_programs_have_no_seal_and_cannot_be_sealed_twice():
    assert all(read_seal(parse(text)) is None for text in HELLO.values())
    with pytest.raises(SargamError, match="already ends with a tihai"):
        seal(seal(HELLO["yaman"]))


def _lines(text):
    return text.split("\n")


def test_a_changed_body_breaks_the_seal():
    lines = _lines(seal(HELLO["bhupali"]))
    body = lines.index("---") + 1
    lines[body + 3], lines[body + 4] = lines[body + 4], lines[body + 3]  # two phrases swapped
    found = read_seal(parse("\n".join(lines)))
    assert found is not None and not found.intact
    assert "changed or damaged" in found.describe()


def test_one_damaged_copy_of_the_tihai_is_outvoted():
    lines = _lines(seal(HELLO["bhupali"]))
    lines[-2] = "S R ,"  # the last copy (a one-phrase block) becomes 'push 0'
    found = read_seal(parse("\n".join(lines)))
    assert found is not None and found.intact and found.copies_agreeing == 2
    assert "one copy of the tihai was damaged" in found.describe()


@pytest.mark.parametrize("raga", list(RAGAS))
def test_any_bytes_encode_and_decode(raga):
    rng = random.Random(raga)
    data = bytes(rng.randrange(256) for _ in range(40)) + b"\x00\x00"
    assert decode_program(encode_bytes(data, get_raga(raga))) == data


@pytest.mark.parametrize("data", [b"", b"\x00", b"\xff" * 13, bytes(range(256))])
def test_edge_case_files(data):
    assert decode_program(encode_bytes(data, get_raga("malkauns"))) == data


def test_decode_refuses_unsealed_damaged_and_non_byte_programs():
    with pytest.raises(SargamError, match="no tihai"):
        decode_program(HELLO["bhupali"])
    lines = _lines(encode_bytes(b"secret plans", get_raga("bhupali")))
    body = lines.index("---") + 1
    lines[body + 2], lines[body + 3] = lines[body + 3], lines[body + 2]
    with pytest.raises(SargamError, match="damaged"):
        decode_program("\n".join(lines))
    from sargam.assembler import compose_source

    wide = seal(compose_source("push 960 outc", get_raga("yaman")))
    with pytest.raises(SargamError, match="not bytes"):
        decode_program(wide)


def test_cli_seal_check_encode_and_decode(tmp_path, capsys):
    program = tmp_path / "hello.sargam"
    program.write_text(HELLO["bhairav"], encoding="utf-8")
    assert main(["seal", str(program), "-w"]) == 0
    assert main(["check", str(program)]) == 0
    assert "matches" in capsys.readouterr().out
    lines = _lines(program.read_text(encoding="utf-8"))
    lines[5], lines[6] = lines[6], lines[5]
    program.write_text("\n".join(lines), encoding="utf-8")
    assert main(["check", str(program)]) == 1
    assert "changed or damaged" in capsys.readouterr().out

    original = tmp_path / "data.bin"
    original.write_bytes(b"\x00raga\xff")
    encoded, wav, back = tmp_path / "data.sargam", tmp_path / "data.wav", tmp_path / "back.bin"
    assert main(["encode", str(original), "--raag", "bhupali", "-o", str(encoded)]) == 0
    assert main(["play", str(encoded), "-o", str(wav)]) == 0
    assert main(["decode", str(wav), "-o", str(back)]) == 0
    assert back.read_bytes() == original.read_bytes()


def test_listen_reports_damage_and_refuses_to_run(tmp_path, capsys):
    lines = _lines(seal(HELLO["malkauns"]))
    body = lines.index("---") + 1
    lines[body + 1], lines[body + 2] = lines[body + 2], lines[body + 1]
    damaged = tmp_path / "damaged.sargam"
    damaged.write_text("\n".join(lines), encoding="utf-8")
    wav = tmp_path / "damaged.wav"
    assert main(["play", str(damaged), "-o", str(wav)]) == 0
    capsys.readouterr()
    assert main(["listen", str(wav), "--run"]) == 1
    captured = capsys.readouterr()
    assert "changed or damaged" in captured.err
    assert "Hello" not in captured.out


def test_missing_files_are_clean(capsys):
    assert main(["encode", "nope.bin", "--raag", "yaman"]) == 1
    assert main(["decode", "nope.wav", "-o", "x.bin"]) == 1
    assert capsys.readouterr().err.count("cannot") == 2


def test_no_example_looks_sealed():
    for path in sorted(EXAMPLES_DIR.glob("*.sargam")):
        assert read_seal(parse(path.read_text(encoding="utf-8"))) is None, path.name
