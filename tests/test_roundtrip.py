"""The central claim: program -> audio -> program is byte-for-byte identical, and runs the same."""

from pathlib import Path

import numpy as np
import pytest
from helpers import example_files

from sargam.audio.synth import render
from sargam.audio.transcribe import transcribe_text
from sargam.audio.wavfile import write_wav
from sargam.decoder import decode
from sargam.errors import AudioError
from sargam.formatter import render as render_source
from sargam.lexer import parse
from sargam.vm import run

EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "examples"


EXAMPLES = example_files(slow_above=60)  # longer than about a minute of music: make roundtrip


def round_trip(
    text: str, tmp_path: Path, rate: int = 44_100, transform=None, meend: bool = False
) -> str:
    samples, rate = render(parse(text), sample_rate=rate, meend=meend)
    if transform is not None:
        samples = transform(samples)
    path = tmp_path / "take.wav"
    write_wav(path, samples, rate)
    return transcribe_text(path)


def with_header(text: str, sa: str, tempo: float) -> str:
    program = parse(text)
    phrases = [[(n.pc, n.octave) for n in phrase.notes] for phrase in program.phrases]
    return render_source(program.header.raga.name, sa, tempo, phrases)


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.name)
def test_every_example_round_trips_byte_for_byte(path, tmp_path):
    original = path.read_text(encoding="utf-8")
    recovered = round_trip(original, tmp_path)
    assert recovered.encode("utf-8") == path.read_bytes()

    name = path.stem.rsplit("_", 1)[0]
    input_file = EXAMPLES_DIR / f"{name}.in"
    input_text = input_file.read_text(encoding="utf-8") if input_file.exists() else ""
    expected = (EXAMPLES_DIR / f"{name}.out").read_text(encoding="utf-8")
    assert run(decode(parse(recovered)), input_text=input_text) == expected


@pytest.mark.parametrize("sa", ["C3", "F#3", "A4", "B4"])
@pytest.mark.parametrize("tempo", [0.1, 0.13, 0.4])
def test_any_tonic_and_tempo(sa, tempo, tmp_path):
    text = with_header(
        (EXAMPLES_DIR / "hello_bhupali.sargam").read_text(encoding="utf-8"), sa, tempo
    )
    assert round_trip(text, tmp_path) == text


@pytest.mark.parametrize("rate", [16_000, 22_050, 48_000])
def test_other_sample_rates(rate, tmp_path):
    text = (EXAMPLES_DIR / "fibonacci_bhairav.sargam").read_text(encoding="utf-8")
    assert round_trip(text, tmp_path, rate=rate) == text


def test_empty_program_round_trips(tmp_path):
    text = "raag malkauns\nsa D4\ntempo 0.2\n---\n"
    assert round_trip(text, tmp_path) == text


def test_every_note_of_every_raga_in_all_octaves(tmp_path):
    from sargam.ragas import RAGAS

    for raga in RAGAS.values():
        positions = range(raga.lowest_position(), raga.highest_position() + 1)
        notes = [raga.note_at(p) for p in positions]
        phrases = [notes[i : i + 4] for i in range(0, len(notes), 4)]  # steps of 1: grammatical
        text = render_source(raga.name, "C#4", 0.2, phrases)
        assert round_trip(text, tmp_path) == text, raga.name


# ---------------------------------------------------------------------------------------------
# Robustness (slow): run with `make test-all`
# ---------------------------------------------------------------------------------------------

HELLO = EXAMPLES_DIR / "hello_malkauns.sargam"


def _add_noise(snr_db: float):
    def transform(samples: np.ndarray) -> np.ndarray:
        rng = np.random.default_rng(1234)  # fixed seed: the test is deterministic
        melody = samples[:, 0].astype(np.float64)
        level = np.sqrt(np.mean(melody[np.abs(melody) > 100] ** 2))
        noise = rng.normal(0, level / 10 ** (snr_db / 20), samples.shape)
        return np.clip(samples + noise, -32768, 32767).astype(np.int16)

    return transform


@pytest.mark.slow
def test_white_noise_30db(tmp_path):
    text = HELLO.read_text(encoding="utf-8")
    assert round_trip(text, tmp_path, transform=_add_noise(30)) == text


@pytest.mark.slow
def test_mono_melody_only_export(tmp_path):
    text = HELLO.read_text(encoding="utf-8")
    assert round_trip(text, tmp_path, transform=lambda samples: samples[:, 0].copy()) == text


def _mono(samples: np.ndarray) -> np.ndarray:
    return (samples.astype(np.int32).sum(axis=1) // 2).astype(np.int16)


def test_mono_mixdown_with_drone(tmp_path):
    # Melody and drone in one channel: the transcriber subtracts the drone it hears between phrases.
    text = HELLO.read_text(encoding="utf-8")
    assert round_trip(text, tmp_path, transform=_mono) == text


@pytest.mark.slow
@pytest.mark.parametrize("sa", ["C3", "F#3", "B4"])
def test_mono_every_note_at_extreme_tonics(sa, tmp_path):
    from sargam.ragas import RAGAS

    for raga in RAGAS.values():
        positions = range(raga.lowest_position(), raga.highest_position() + 1)
        notes = [raga.note_at(p) for p in positions]
        text = render_source(
            raga.name, sa, 0.2, [notes[i : i + 4] for i in range(0, len(notes), 4)]
        )
        assert round_trip(text, tmp_path, transform=_mono) == text, raga.name


@pytest.mark.slow
@pytest.mark.parametrize("sa, tempo", [("C3", 0.1), ("B4", 0.1), ("C3", 1.0), ("B4", 0.4)])
def test_mono_tempo_and_tonic(sa, tempo, tmp_path):
    text = with_header(HELLO.read_text(encoding="utf-8"), sa, tempo)
    assert round_trip(text, tmp_path, transform=_mono) == text


@pytest.mark.slow
def test_quieter_recording(tmp_path):
    text = HELLO.read_text(encoding="utf-8")
    quiet = lambda samples: (samples // 20).astype(np.int16)  # noqa: E731 - about -26 dB
    assert round_trip(text, tmp_path, transform=quiet) == text


@pytest.mark.slow
@pytest.mark.parametrize("tempo", [0.12, 0.25, 0.4])
def test_robust_tempo_range_with_noise(tempo, tmp_path):
    text = with_header(HELLO.read_text(encoding="utf-8"), "D4", tempo)
    assert round_trip(text, tmp_path, transform=_add_noise(30)) == text
