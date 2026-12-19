"""disasm, convert and verify: programs read back as code, moved between ragas, round-tripped."""

from pathlib import Path

import pytest
from helpers import example_files

from sargam.assembler import compose_source
from sargam.audio.roundtrip import RoundTrip, verify
from sargam.cli import main
from sargam.decoder import Op, decode
from sargam.disasm import convert, disassemble, to_asm
from sargam.lexer import parse
from sargam.ragas import RAGAS, get_raga
from sargam.vm import run

EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "examples"
EXAMPLES = example_files(slow_above=1000)  # recomposing in every raga takes a while


def expected_output(path: Path) -> tuple[str, str]:
    name = path.stem.rsplit("_", 1)[0]
    input_file = EXAMPLES_DIR / f"{name}.in"
    input_text = input_file.read_text(encoding="utf-8") if input_file.exists() else ""
    return input_text, (EXAMPLES_DIR / f"{name}.out").read_text(encoding="utf-8")


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.name)
def test_disassembly_recomposes_to_the_same_program(path):
    instructions = decode(parse(path.read_text(encoding="utf-8")))
    sasm = disassemble(instructions)
    input_text, expected = expected_output(path)
    for raga in RAGAS.values():
        source = compose_source(sasm, raga)
        assert run(decode(parse(source)), input_text=input_text) == expected


@pytest.mark.parametrize("raga", list(RAGAS))
def test_convert_preserves_behaviour(raga):
    path = EXAMPLES_DIR / "fizzbuzz_yaman.sargam"
    instructions = decode(parse(path.read_text(encoding="utf-8")))
    text = convert(instructions, get_raga(raga), "D4", 0.25)
    assert text.startswith(f"raag {raga}\nsa D4\ntempo 0.25\n")
    assert run(decode(parse(text))) == expected_output(path)[1]


def test_converting_twice_does_not_pile_up_cadences():
    source = compose_source("push 1 outn", get_raga("bhupali"))
    once = convert(decode(parse(source)), get_raga("yaman"), "C#4", 0.2)
    twice = convert(decode(parse(once)), get_raga("yaman"), "C#4", 0.2)
    assert once == twice
    assert [i.op for i in to_asm(decode(parse(twice)))] == [Op.PUSH, Op.OUTN]


def test_disassembly_folds_strings_and_indents_loops():
    source = compose_source(
        'print "a\\"b\\n" push 2 loop push 1 sub end push 7 outc', get_raga("yaman")
    )
    text = disassemble(decode(parse(source)))
    assert text == 'print "a\\"b\\n"\npush 2\nloop\n  push 1\n  sub\nend\npush 7\noutc\n'


def test_disassembly_of_empty_program():
    assert disassemble([]) == ""


def test_verify_passes_and_compares_runtime_errors():
    result = verify(compose_source("push 1 loop end", get_raga("bhupali")), max_steps=100)
    assert result.identical and result.same_behaviour
    assert "<stopped: stopped after 100 steps>" in result.output_before


def test_first_difference_explains_a_mismatch():
    result = RoundTrip("raag a\nS ,\n", "raag a\nR ,\n", 1.0, "", "")
    assert not result.identical
    assert result.first_difference() == "line 2: expected 'S ,', heard 'R ,'"


def test_verify_cli(tmp_path, capsys):
    path = tmp_path / "p.sargam"
    path.write_text("# not canonical\nraag Bhupali\n---\nS R G D G , R R D\n", encoding="utf-8")
    keep = tmp_path / "kept.wav"
    assert main(["verify", str(path), "--keep", str(keep)]) == 0
    out = capsys.readouterr().out
    assert "canonical form" in out
    assert "PASS  listen recovered the source byte for byte" in out
    assert "PASS  both run to the same output (1 characters)" in out
    assert keep.exists()


def test_verify_cli_rejects_invalid_program(tmp_path, capsys):
    path = tmp_path / "bad.sargam"
    path.write_text("raag bhupali\n---\nS M ,\n", encoding="utf-8")
    assert main(["verify", str(path)]) == 1
    assert "besur" in capsys.readouterr().err


def test_disasm_and_convert_cli(tmp_path, capsys):
    assert main(["disasm", str(EXAMPLES_DIR / "hello_yaman.sargam")]) == 0
    assert capsys.readouterr().out == 'print "Hello, World!\\n"\n'
    out = tmp_path / "h.sargam"
    args = [
        "convert",
        str(EXAMPLES_DIR / "hello_yaman.sargam"),
        "--raag",
        "malkauns",
        "-o",
        str(out),
    ]
    assert main(args) == 0
    assert out.read_text(encoding="utf-8") == (EXAMPLES_DIR / "hello_malkauns.sargam").read_text(
        encoding="utf-8"
    )
