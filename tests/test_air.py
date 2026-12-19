"""Over the air: programs survive a simulated room (speakers, reverberation, noise, microphone)."""

from dataclasses import replace

import numpy as np
import pytest

from sargam.audio.channel import Room, over_the_air
from sargam.audio.roundtrip import verify
from sargam.audio.synth import render
from sargam.cli import main
from sargam.lexer import parse

from helpers import EXAMPLES_DIR

HELLO = (EXAMPLES_DIR / "hello_bhupali.sargam").read_text(encoding="utf-8")
SHORT = "raag yaman\nsa C#4\ntempo 0.2\n---\nS R G ,\nS S P ,\nN N S' ,\n"  # repeats and Sa


def test_channel_is_mono_deterministic_and_level_set():
    samples, rate = render(parse(SHORT))
    first = over_the_air(samples, rate, Room(seed=3))
    assert first.ndim == 1 and first.dtype == np.int16
    assert np.array_equal(first, over_the_air(samples, rate, Room(seed=3)))
    assert not np.array_equal(first, over_the_air(samples, rate, Room(seed=4)))
    assert abs(np.max(np.abs(first)) / 32767 - Room().gain) < 0.01


def test_clock_drift_stretches_time():
    samples, rate = render(parse(SHORT))
    heard = over_the_air(samples, rate, Room(drift=0.01))
    assert len(heard) == pytest.approx(len(samples) * 1.01, rel=1e-3)


@pytest.mark.parametrize(
    "example",
    [
        "hello_bhupali",
        pytest.param("hello_khamaj", marks=pytest.mark.slow),
        pytest.param("countdown_malkauns", marks=pytest.mark.slow),
    ],
)
def test_round_trip_through_a_quiet_room(example):
    text = (EXAMPLES_DIR / f"{example}.sargam").read_text(encoding="utf-8")
    result = verify(text, room=Room())
    assert result.identical, result.first_difference()


@pytest.mark.slow
@pytest.mark.parametrize(
    "change",
    [
        {"noise_db": 15},
        {"rt60": 0.5},
        {"bass_cut": 600},  # a tiny speaker: the low notes' fundamentals are gone
        {"drift": 0.02},
        {"seed": 7},
    ],
    ids=lambda change: next(iter(change)),
)
def test_round_trip_through_harder_rooms(change):
    result = verify(HELLO, room=replace(Room(), **change))
    assert result.identical, result.first_difference()


def test_air_and_verify_cli(tmp_path, capsys):
    source = tmp_path / "hello.sargam"
    source.write_text(SHORT, encoding="utf-8")
    played, heard = tmp_path / "played.wav", tmp_path / "heard.wav"
    assert main(["play", str(source), "-o", str(played)]) == 0
    assert main(["air", str(played), "-o", str(heard), "--noise", "25"]) == 0
    assert main(["listen", str(heard)]) == 0
    assert capsys.readouterr().out.endswith(SHORT)
    assert main(["verify", str(source), "--air"]) == 0
    assert "simulated room" in capsys.readouterr().out


def test_air_on_a_missing_file_is_clean(capsys):
    assert main(["air", "nope.wav", "-o", "x.wav"]) == 1
    assert "cannot find file" in capsys.readouterr().err
