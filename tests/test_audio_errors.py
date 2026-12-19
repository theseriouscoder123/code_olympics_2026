"""Bad recordings must give a clear AudioError, never a traceback or a wrong program."""

import struct
import wave
from pathlib import Path

import numpy as np
import pytest

from sargam.audio.synth import SAMPLE_RATE, render
from sargam.audio.transcribe import transcribe_text
from sargam.audio.wavfile import read_wav, write_wav
from sargam.cli import main
from sargam.errors import AudioError
from sargam.lexer import parse

HELLO = (Path(__file__).resolve().parent.parent / "examples" / "hello_bhupali.sargam").read_text(
    encoding="utf-8"
)


def wav_from(tmp_path, samples, rate=SAMPLE_RATE, name="x.wav"):
    path = tmp_path / name
    write_wav(path, np.asarray(samples, dtype=np.int16), rate)
    return path


@pytest.mark.parametrize(
    "samples, message",
    [
        (np.zeros((SAMPLE_RATE, 2)), "silent"),
        (np.zeros((0, 2)), "silent"),
        (np.full((SAMPLE_RATE, 2), 1), "silent"),  # DC offset only
    ],
)
def test_silent_or_empty(tmp_path, samples, message):
    with pytest.raises(AudioError, match=message):
        transcribe_text(wav_from(tmp_path, samples))


def test_white_noise_only(tmp_path):
    noise = np.random.default_rng(7).normal(0, 8000, (SAMPLE_RATE * 2, 2))
    with pytest.raises(AudioError):
        transcribe_text(wav_from(tmp_path, noise))


def test_single_tone_is_not_a_prelude(tmp_path):
    t = np.arange(SAMPLE_RATE) / SAMPLE_RATE
    tone = (np.sin(2 * np.pi * 277.18 * t) * 15000).astype(np.int16)
    with pytest.raises(AudioError, match="cannot identify the raga"):
        transcribe_text(wav_from(tmp_path, np.stack([tone, tone], axis=1)))


def test_truncated_recording_still_fails_cleanly(tmp_path):
    samples, rate = render(parse(HELLO))
    cut = samples[: int(0.9 * rate)]  # stops in the middle of the prelude
    with pytest.raises(AudioError, match="cannot identify the raga"):
        transcribe_text(wav_from(tmp_path, cut, rate))


def test_unknown_raga_scale(tmp_path):
    # A whole-tone "scale" played as a prelude: six notes, octave span, but no such raga.
    from sargam.audio import synth
    from sargam.pitch import parse_note_name

    sa = parse_note_name("C#4")
    rate = SAMPLE_RATE
    notes = [synth._note(sa, pc, octave, int(0.2 * rate), rate) for pc, octave in
             [(0, 0), (2, 0), (4, 0), (6, 0), (8, 0), (10, 0), (0, 1)]]  # fmt: skip
    melody = np.concatenate([np.zeros(rate // 4), *notes, np.zeros(rate // 2)]) * 0.6
    samples = (np.stack([melody, melody], axis=1) * 32767).astype(np.int16)
    with pytest.raises(
        AudioError, match=r"its notes \(S R G M d n\) are not the opening phrase of a known raga"
    ):
        transcribe_text(wav_from(tmp_path, samples))


def test_not_a_wav(tmp_path):
    path = tmp_path / "song.wav"
    path.write_text("this is not audio", encoding="utf-8")
    with pytest.raises(AudioError, match="not a readable WAV"):
        transcribe_text(path)


def test_empty_file(tmp_path):
    path = tmp_path / "empty.wav"
    path.write_bytes(b"")
    with pytest.raises(AudioError, match="not a readable WAV"):
        transcribe_text(path)


def test_float_wav_is_rejected(tmp_path):
    # Hand-built IEEE-float WAV header (format 3), which the stdlib wave module cannot read.
    data = struct.pack("<4f", 0.0, 0.1, -0.1, 0.0)
    fmt = struct.pack("<HHIIHH", 3, 1, 44100, 44100 * 4, 4, 32)
    body = b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt
    body += b"data" + struct.pack("<I", len(data)) + data
    path = tmp_path / "float.wav"
    path.write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)
    with pytest.raises(AudioError, match="not a readable WAV"):
        transcribe_text(path)


def test_missing_file():
    with pytest.raises(AudioError, match="cannot find file"):
        transcribe_text("does/not/exist.wav")


@pytest.mark.parametrize("width", [1, 3, 4])
def test_other_bit_depths_are_read(tmp_path, width):
    samples, rate = render(parse(HELLO))
    left = samples[:, 0].astype(np.int64)
    if width == 1:
        raw = ((left >> 8) + 128).astype(np.uint8).tobytes()
    elif width == 3:
        scaled = left << 8
        raw = b"".join(int(v).to_bytes(3, "little", signed=True) for v in scaled)
    else:
        raw = (left << 16).astype("<i4").tobytes()
    path = tmp_path / f"w{width}.wav"
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(width)
        wav.setframerate(rate)
        wav.writeframes(raw)
    decoded, _ = read_wav(path)
    assert np.allclose(decoded[:, 0], left / 32768.0, atol=2 / 256)
    if width != 1:  # 8-bit is too coarse to promise a perfect round trip
        assert transcribe_text(path) == HELLO


def test_listen_cli_error_and_exit_code(tmp_path, capsys):
    path = tmp_path / "bad.wav"
    path.write_bytes(b"RIFF\x00\x00")
    assert main(["listen", str(path)]) == 1
    err = capsys.readouterr().err
    assert "audio error" in err and "Traceback" not in err


def test_play_refuses_besur_program(tmp_path, capsys):
    path = tmp_path / "bad.sargam"
    path.write_text("raag bhupali\n---\nS M ,\n", encoding="utf-8")
    assert main(["play", str(path), "-o", str(tmp_path / "x.wav")]) == 1
    assert "besur" in capsys.readouterr().err
    assert not (tmp_path / "x.wav").exists()


def test_play_listen_run_cli(tmp_path, capsys):
    source = tmp_path / "hello.sargam"
    source.write_text(HELLO, encoding="utf-8")
    wav = tmp_path / "hello.wav"
    assert main(["play", str(source), "-o", str(wav), "--tempo", "0.15", "--sa", "D4"]) == 0
    assert main(["listen", str(wav), "--run"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "Hello, World!\n"
    assert "heard Raag Bhupali, Sa = D4, tempo 0.15 s" in captured.err
    recovered = tmp_path / "back.sargam"
    assert main(["listen", str(wav), "-o", str(recovered)]) == 0
    assert recovered.read_text(encoding="utf-8").startswith("raag bhupali\nsa D4\ntempo 0.15\n")
