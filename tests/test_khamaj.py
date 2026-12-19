"""Raag Khamaj: an asymmetric raga, where the grammar depends on the direction of each move.

Khamaj ascends S G m P D N S' (no Re) and descends S' n D P m G R S (komal Ni). Its positions count
the eight notes it uses either way, so instructions mean what they mean in every other raga.
"""

import pytest

from sargam.assembler import compose_source
from sargam.audio.synth import render
from sargam.audio.transcribe import transcribe_text
from sargam.audio.wavfile import write_wav
from sargam.decoder import Op, decode, diagnose
from sargam.disasm import disassemble
from sargam.errors import BesurError
from sargam.grammar import check
from sargam.lexer import parse
from sargam.ragas import RAGAS, get_raga
from sargam.vm import run

from helpers import source

KHAMAJ = get_raga("khamaj")


def test_scale_is_the_union_and_the_listing_shows_both_directions():
    assert KHAMAJ.size == 8
    assert KHAMAJ.tokens() == "S G m P D N S' / S' n D P m G R S"
    assert not KHAMAJ.symmetric
    assert all(
        raga.symmetric for name, raga in RAGAS.items() if name not in ("khamaj", "gaud-sarang")
    )


@pytest.mark.parametrize(
    "body, message, col",
    [
        ("S R ,", "'R' (shuddha Re) is not used ascending in Raag Khamaj", 3),
        ("D n ,", "'n' (komal Ni) is not used ascending in Raag Khamaj", 3),
        ("S' N ,", "'N' (shuddha Ni) is not used descending in Raag Khamaj", 4),
    ],
)
def test_wrong_direction_is_besur(body, message, col):
    with pytest.raises(BesurError) as info:
        decode(parse(source("khamaj", body)))
    assert info.value.message == message
    assert info.value.col == col
    assert "reach it from" in info.value.hint


@pytest.mark.parametrize(
    "body", ["G R S ,", "N S' ,", "S' n D ,", "R G ,", "N n ,", "R R G ,", "R ,", "n ,"]
)
def test_right_direction_is_fine(body):
    # Arriving from the right side, leaving either way, repeats and single notes are all fine.
    check(parse(source("khamaj", body)))  # grammar only: some are not instructions


def test_check_reports_every_direction_error():
    problems = diagnose(source("khamaj", "S R , S' N , G m P D n ,"))
    assert [(p.line, p.col) for p in problems] == [(3, 3), (3, 10), (3, 22)]


def test_unsingable_constant_is_split():
    # 26 is 1 0 1 in base 5: Re after Sa would ascend to Re, which Khamaj forbids.
    text = compose_source("push 26 outn", KHAMAJ)
    instructions = decode(parse(text))
    assert disassemble(instructions) == "push 25\npush 1\nadd\noutn\n"
    assert run(instructions) == "26"


def test_symmetric_ragas_never_split():
    for name in ("bhupali", "malkauns", "yaman", "bhairav"):
        ops = [i.op for i in decode(parse(compose_source("push 26", get_raga(name))))]
        assert ops == [Op.PUSH, Op.NOP]


@pytest.mark.parametrize(
    "values",
    [range(0, 3000, 13), pytest.param(range(3000), marks=pytest.mark.slow)],
    ids=["sample", "all-below-3000"],
)
def test_numbers_compose_and_run(values):
    for value in values:
        assert run(decode(parse(compose_source(f"push {value} outn", KHAMAJ)))) == str(value)


def test_recording_announces_khamaj_by_its_aaroh(tmp_path):
    text = compose_source('print "Khamaj" push 26 outn', KHAMAJ)
    program = parse(text)
    wav = tmp_path / "k.wav"
    write_wav(wav, *render(program))
    assert transcribe_text(wav) == text
