"""Ragas as data: the TOML registry, user raga files, and the zig-zag (vakra) raga Gaud Sarang."""

import random

import pytest

from sargam.assembler import compose_source
from sargam.cli import main
from sargam.decoder import decode
from sargam.errors import BesurError, SargamError
from sargam.grammar import check
from sargam.lexer import parse
from sargam.ragas import RAGAS, get_raga, load_ragas, register_file
from sargam.vm import run

GAUD = get_raga("gaud-sarang")


def program(raga: str, body: str) -> str:
    return f"raag {raga}\n---\n{body}\n"


def test_every_builtin_raga_comes_from_the_data_file():
    assert list(RAGAS)[:6] == ["bhupali", "malkauns", "yaman", "bhairav", "khamaj", "gaud-sarang"]
    assert GAUD.title == "Raag Gaud Sarang"
    assert GAUD.prelude[0] == (0, 0) and GAUD.prelude[-1] == (0, 1)


@pytest.mark.parametrize(
    "body, message",
    [
        ("G m ,", "does not move up from 'G' straight to 'm'"),
        ("P D ,", "does not move up from 'P' straight to 'D'"),
    ],
)
def test_vakra_moves_are_besur(body, message):
    with pytest.raises(BesurError, match=message) as error:
        check(parse(program("gaud-sarang", body)))
    assert "vakra" in error.value.hint


@pytest.mark.parametrize("body", ["m G ,", "D P ,", "G R m ,", "P M D ,", "S G R m G P M D P ,"])
def test_the_same_notes_are_fine_the_other_way_or_after_a_turn(body):
    check(parse(program("gaud-sarang", body)))


def test_composer_never_writes_a_vakra_move():
    sasm = "push 2 push 3 add outn push 7 dup mul outn"
    source = compose_source(sasm, GAUD)
    check(parse(source))
    assert run(decode(parse(source))) == "549"


@pytest.mark.parametrize("seed", range(10))
def test_random_programs_compose_in_gaud_sarang(seed):
    rng = random.Random(seed)
    numbers = [rng.randrange(0, 4000) for _ in range(6)]
    sasm = " ".join(f"push {n} outn push 32 outc" for n in numbers)
    source = compose_source(sasm, GAUD)
    assert run(decode(parse(source))) == "".join(f"{n} " for n in numbers)


USER_RAGA = """
[durga]
aaroh = "S R m P D"
mood = "pentatonic, joyful"
"""


def test_user_raga_file_is_loaded(tmp_path, capsys):
    path = tmp_path / "mine.toml"
    path.write_text(USER_RAGA, encoding="utf-8")
    source = tmp_path / "hi.sargam"
    source.write_text(program("durga", "S R m , S S P ,"), encoding="utf-8")
    try:
        assert main(["--ragas", str(path), "run", str(source)]) == 0
        assert capsys.readouterr().out == "\x02"
    finally:
        RAGAS.pop("durga", None)


@pytest.mark.parametrize(
    "text, message",
    [
        ("[x]\navroh = 'S R G P D'", "needs an aaroh"),
        ("[x]\naaroh = 'S R G'", "at least 5 notes"),
        ("[x]\naaroh = 'R G P D N'", "must start with S"),
        ("[x]\naaroh = 'S R Q P D'", "'Q' in aaroh is not a note"),
        ("[x]\naaroh = 'S R G P D'\nvakra = ['G-P']", "must look like"),
        ("[x]\naaroh = 'S R G P D'\nvakra = ['G>m']", "a note the raga does not have"),
        ("[x]\naaroh = 'S R G P D'\nchalan = 'S R G'", "end on upper S'"),
        (
            "[x]\naaroh = 'S R G P D'\nvakra=['R>G']\nchalan = \"S R G P D S'\"",
            "breaks its own rule",
        ),
        ("[x]\naaroh = 'S R G P D'\ncolour = 'blue'", "unknown field 'colour'"),
        ("[x\n", "not a valid raga file"),
    ],
)
def test_bad_raga_files_are_clean_errors(text, message):
    with pytest.raises(SargamError, match=message):
        load_ragas(text, "mine.toml")


def test_a_raga_file_cannot_shadow_or_duplicate_a_builtin(tmp_path):
    clash = tmp_path / "clash.toml"
    clash.write_text("[bhupali]\naaroh = 'S R G P D'\n", encoding="utf-8")
    with pytest.raises(SargamError, match="already exists"):
        register_file(str(clash))
    same = tmp_path / "same.toml"
    same.write_text("[copy]\naaroh = 'S R G P D'\n", encoding="utf-8")
    with pytest.raises(SargamError, match="same opening phrase"):
        register_file(str(same))
    assert "copy" not in RAGAS


def test_missing_raga_file_and_unknown_raag_are_clean(tmp_path, capsys):
    assert main(["--ragas", "nope.toml", "ragas"]) == 1
    assert "cannot read raga file" in capsys.readouterr().err
    sasm = tmp_path / "x.sasm"
    sasm.write_text("push 1 outn\n", encoding="utf-8")
    assert main(["compose", str(sasm), "--raag", "bhupalli"]) == 1
    assert "did you mean 'bhupali'" in capsys.readouterr().err
