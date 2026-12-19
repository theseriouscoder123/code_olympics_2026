"""The MIDI export: a well-formed file that carries the same performance as the WAV."""

import struct

import numpy as np
import pytest

from helpers import EXAMPLES_DIR
from sargam.audio.synth import LEAD_IN, render
from sargam.audio.transcribe import detect_phrases
from sargam.cli import main
from sargam.lexer import parse
from sargam.midi import BEND_RANGE, TICKS, to_midi

HELLO = (EXAMPLES_DIR / "hello_bhupali.sargam").read_text(encoding="utf-8")


def read_midi(data: bytes) -> tuple[tuple[int, int, int], list[list[tuple[float, bytes]]]]:
    """(format, track count, division) and each track's (seconds, message) list, independently
    of the writer: a small reader for the subset of the format that the writer uses."""
    assert data[:4] == b"MThd"
    length, fmt, count, division = struct.unpack(">IHHH", data[4:14])
    position, tracks = 8 + length, []
    for _ in range(count):
        assert data[position : position + 4] == b"MTrk"
        (size,) = struct.unpack(">I", data[position + 4 : position + 8])
        body, position = data[position + 8 : position + 8 + size], position + 8 + size
        tracks.append(_events(body, division))
    assert position == len(data)
    return (fmt, count, division), tracks


def _events(body: bytes, division: int) -> list[tuple[float, bytes]]:
    events, at, tick = [], 0, 0
    while at < len(body):
        delta = 0
        while True:
            byte = body[at]
            at += 1
            delta = (delta << 7) | (byte & 0x7F)
            if byte < 0x80:
                break
        tick += delta
        status = body[at]
        if status == 0xFF:
            size = body[at + 2]
            message, at = body[at : at + 3 + size], at + 3 + size
        else:
            size = 2 if status >> 4 in (0xC, 0xD) else 3
            message, at = body[at : at + size], at + size
        events.append((tick / division, message))
    assert events[-1][1] == b"\xff\x2f\x00"  # every track ends properly
    return events


def note_ons(track, channel=0):
    return [(t, m[1]) for t, m in track if m[0] == 0x90 | channel and m[2] > 0]


def test_file_structure_and_balance():
    (fmt, count, division), tracks = read_midi(to_midi(parse(HELLO)))
    assert (fmt, count, division) == (1, 3, TICKS)
    for track in tracks[1:]:
        ons = sorted(m[1] for _, m in track if m[0] & 0xF0 == 0x90)
        offs = sorted(m[1] for _, m in track if m[0] & 0xF0 == 0x80)
        assert ons == offs  # every note is released


def test_melody_notes_match_the_audio():
    program = parse(HELLO)
    _, tracks = read_midi(to_midi(program))
    melody = note_ons(tracks[1])
    notes = len(program.header.raga.prelude) + sum(len(p.notes) for p in program.phrases)
    assert len(melody) == notes
    assert melody[0][0] == pytest.approx(LEAD_IN, abs=1 / TICKS)
    samples, rate = render(program)
    heard = [
        segment.start
        for phrase in detect_phrases(samples[:, 0] / 32768, rate)
        for segment in phrase
    ]
    assert len(heard) == notes
    assert np.max(np.abs(np.array(heard) - [t for t, _ in melody])) < 0.015
    sa = 61  # C#4
    keys = [key - sa for _, key in melody[: len(program.header.raga.prelude)]]
    assert keys == [12 * octave + pc for pc, octave in program.header.raga.prelude]


def test_meend_becomes_pitch_bends():
    text = "raag yaman\n---\nS R G P S' ,\n"
    _, plain = read_midi(to_midi(parse(text)))
    _, legato = read_midi(to_midi(parse(text), meend=True))
    prelude = len(parse(text).header.raga.prelude)
    assert len(note_ons(plain[1])) == prelude + 5
    assert len(note_ons(legato[1])) == prelude + 2  # S R G P held as one key; S' is a leap
    bends = [m[1] | m[2] << 7 for _, m in legato[1] if m[0] == 0xE0]
    top = max(bends)
    assert top == 8192 + round(7 / BEND_RANGE * 8192)  # bent up to P, 7 semitones above S
    assert bends[-1] == 8192  # straightened before the next note


def test_taal_adds_a_tabla_track():
    text = HELLO.replace("\n---\n", "\ntaal dadra\n---\n", 1)
    (_, count, _), tracks = read_midi(to_midi(parse(text)))
    assert count == 4
    strokes = sorted({t for t, _ in note_ons(tracks[3], channel=9)})
    assert len(strokes) > 50
    assert np.allclose(np.diff(strokes), 0.2, atol=1.5 / TICKS)  # one bol per matra


def test_cli_midi(tmp_path, capsys):
    out = tmp_path / "hello.mid"
    assert main(["midi", str(EXAMPLES_DIR / "hello_bhupali.sargam"), "-o", str(out)]) == 0
    assert read_midi(out.read_bytes())[0] == (1, 3, TICKS)
    besur = tmp_path / "besur.sargam"
    besur.write_text("raag bhupali\n---\nS m G ,\n", encoding="utf-8")
    assert main(["midi", str(besur), "-o", str(tmp_path / "x.mid")]) == 1
    assert "besur" in capsys.readouterr().err
    assert not (tmp_path / "x.mid").exists()
