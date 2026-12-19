"""The simulated human performer, and the transcriber following a drifting singer."""

import numpy as np
import pytest

from helpers import EXAMPLES_DIR
from sargam.audio.channel import Room
from sargam.audio.roundtrip import verify
from sargam.audio.synth import render
from sargam.audio.transcribe import Segment, Tuning, detect_phrases
from sargam.cli import main
from sargam.errors import AudioError
from sargam.lexer import parse
from sargam.performance import timeline

YAMAN = (EXAMPLES_DIR / "hello_yaman.sargam").read_text(encoding="utf-8")


def test_a_seed_fixes_the_performance():
    program = parse("raag yaman\n---\nS R G P ,\nP M G R S ,\n")
    first, _ = render(program, human=3)
    again, _ = render(program, human=3)
    other, _ = render(program, human=4)
    machine, _ = render(program)
    assert np.array_equal(first, again)
    assert not np.array_equal(first, other)
    assert first.shape == machine.shape
    assert np.array_equal(first[:, 1], machine[:, 1])  # only the melody is human


def test_the_singer_is_really_imperfect():
    program = parse(YAMAN)
    samples, rate = render(program, human=0)
    heard = [s for phrase in detect_phrases(samples[:, 0] / 32768, rate) for s in phrase]
    performed = timeline(program)
    notes = performed.prelude + [n for phrase in performed.phrases for n in phrase]
    assert len(heard) == len(notes)
    pitch = np.array([s.midi - n.key for s, n in zip(heard, notes)])
    onset = np.array([s.start - n.start for s, n in zip(heard, notes)])
    assert np.ptp(pitch) > 0.4  # notes sit up to a few tenths of a semitone off, and drift
    assert np.ptp(onset) > 0.05  # and start early or late


def segments(offsets):
    return [Segment(i * 0.2, i * 0.2 + 0.17, 61 + 2 * (i % 3) + o) for i, o in enumerate(offsets)]


def test_tuning_follows_a_slow_drift():
    prelude = [Segment(0, 0.17, 61 + pc) for pc in (0, 2, 4, 7, 9, 12)]
    drift = np.linspace(0.0, 0.48, 40) * np.where(np.arange(40) % 2, 1.0, 0.9)
    tuning = Tuning(61.0, prelude)
    names = [tuning.note(segment) for segment in segments(drift)]
    assert names == [(2 * (i % 3), 0) for i in range(40)]


def test_tuning_still_rejects_a_note_between_two_notes():
    prelude = [Segment(0, 0.17, 61 + pc) for pc in (0, 2, 4, 7, 9, 12)]
    tuning = Tuning(61.0, prelude)
    with pytest.raises(AudioError, match="out of tune"):
        for segment in segments([0.0, 0.05, 0.5]):
            tuning.note(segment)


@pytest.mark.parametrize("seed", [0, pytest.param(1, marks=pytest.mark.slow)])
def test_human_performances_round_trip(seed):
    result = verify(YAMAN, human=seed)
    assert result.identical, result.first_difference()


@pytest.mark.slow
@pytest.mark.parametrize("name", ["hello_bhupali", "fizzbuzz_yaman", "hello_gaud-sarang"])
@pytest.mark.parametrize("seed", [2, 3])
def test_human_performances_through_the_air(name, seed):
    text = (EXAMPLES_DIR / f"{name}.sargam").read_text(encoding="utf-8")
    result = verify(text, human=seed, room=Room())
    assert result.identical, result.first_difference()


def test_cli_human(capsys):
    source = str(EXAMPLES_DIR / "hello_yaman.sargam")
    assert main(["verify", source, "--human", "5"]) == 0
    assert "simulated person (seed 5)" in capsys.readouterr().out
    assert main(["play", source, "--human", "1", "--meend"]) == 1
    assert "choose --meend or --human" in capsys.readouterr().err


def test_an_ambiguous_pitch_is_heard_as_the_raga_note():
    from sargam.ragas import get_raga

    prelude = [Segment(0, 0.17, 61 + pc) for pc in (0, 2, 4, 7, 9, 12)]
    halfway = Segment(2.0, 2.17, 61.55)  # between S and komal Re
    bhupali = Tuning(61.0, prelude, get_raga("bhupali").scale)  # no komal Re: it must be S
    assert bhupali.note(halfway) == (0, 0)
    bhairav = Tuning(61.0, prelude, get_raga("bhairav").scale)  # both are notes: undecidable
    with pytest.raises(AudioError, match="out of tune"):
        bhairav.note(halfway)
