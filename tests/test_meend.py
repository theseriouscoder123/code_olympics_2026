"""Meend: notes joined by glides, with no gap or attack between them, still round-trip."""

import numpy as np
import pytest

from helpers import EXAMPLES_DIR
from sargam.audio.channel import Room
from sargam.audio.roundtrip import verify
from sargam.audio.synth import MEEND_SEMITONES, render
from sargam.cli import main
from sargam.lexer import parse
from sargam.ragas import RAGAS
from test_roundtrip import render_source, round_trip, with_header

HELLO = (EXAMPLES_DIR / "hello_bhairav.sargam").read_text(encoding="utf-8")


def test_meend_joins_close_notes_and_keeps_the_timing():
    text = "raag yaman\n---\nS R G P ,\n"
    plain, _ = render(parse(text))
    legato, _ = render(parse(text), meend=True)
    assert plain.shape == legato.shape  # the same notes in the same time: only the joins differ
    melody = legato[:, 0].astype(float)
    # S R G glide (2 semitones each); G to P (3) also glides: the phrase is one breath.
    body = melody[-int(0.8 * 44100) :]
    loud = np.abs(body).reshape(-1, 441).max(axis=1)
    sounding = np.flatnonzero(loud > 0.1 * loud.max())
    assert np.all(np.diff(sounding) == 1)  # no silent gap inside the phrase
    assert MEEND_SEMITONES >= 3


def test_wide_leaps_and_repeated_notes_are_still_articulated():
    text = "raag yaman\n---\nS S P ,\n"
    plain, _ = render(parse(text))
    legato, _ = render(parse(text), meend=True)
    assert np.array_equal(plain, legato)  # S S is sung twice, and S to P is too far to slide


SLOW = pytest.mark.slow


@pytest.mark.parametrize(
    "name", ["hello_yaman", pytest.param("fizzbuzz_yaman", marks=SLOW), "hello_gaud-sarang"]
)
def test_legato_performances_round_trip(name):
    text = (EXAMPLES_DIR / f"{name}.sargam").read_text(encoding="utf-8")
    result = verify(text, meend=True)
    assert result.identical, result.first_difference()


@pytest.mark.parametrize(
    "sa, tempo",
    [("C3", 0.1), pytest.param("B4", 0.1, marks=SLOW), pytest.param("C3", 1.0, marks=SLOW)],
)
def test_legato_at_extreme_tonics_and_tempos(sa, tempo):
    result = verify(with_header(HELLO, sa, tempo), meend=True)
    assert result.identical, result.first_difference()


@pytest.mark.slow
def test_legato_scales_of_every_raga(tmp_path):
    for raga in RAGAS.values():
        positions = range(raga.lowest_position(), raga.highest_position() + 1)
        notes = [raga.note_at(p) for p in positions]
        text = render_source(
            raga.name, "C#4", 0.2, [notes[i : i + 4] for i in range(0, len(notes), 4)]
        )
        assert round_trip(text, tmp_path, meend=True) == text, raga.name


@pytest.mark.slow
@pytest.mark.parametrize("name", ["hello_malkauns", "hello_khamaj"])
def test_legato_through_the_air(name):
    text = (EXAMPLES_DIR / f"{name}.sargam").read_text(encoding="utf-8")
    result = verify(text, meend=True, room=Room())
    assert result.identical, result.first_difference()


def test_cli_play_and_verify_meend(tmp_path, capsys):
    wav = tmp_path / "hello.wav"
    assert (
        main(["play", str(EXAMPLES_DIR / "hello_bhupali.sargam"), "--meend", "-o", str(wav)]) == 0
    )
    assert main(["listen", str(wav), "-o", str(tmp_path / "back.sargam")]) == 0
    back = (tmp_path / "back.sargam").read_text(encoding="utf-8")
    assert back == (EXAMPLES_DIR / "hello_bhupali.sargam").read_text(encoding="utf-8")
    assert main(["verify", str(EXAMPLES_DIR / "hello_bhupali.sargam"), "--meend"]) == 0
    assert "legato with meend" in capsys.readouterr().out
    assert main(["play", "missing.sargam", "--meend"]) == 1
