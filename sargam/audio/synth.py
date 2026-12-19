"""Render a program as music: a harmonium-like melody over a tanpura drone.

The recording is laid out so that it can be read back exactly (see transcribe.py):

* **Stereo split.** Left = melody, right = drone. Listeners hear both; the transcriber reads
  only the left channel, so the drone can never be mistaken for a note.
* **Calibration prelude.** Like a performer announcing the raga, every recording opens with the
  raga's opening phrase (its aaroh, or its chalan for a zig-zag raga) from Sa to upper Sa, then a
  long rest. From it the transcriber learns the tonic, the raga and the tempo, so `sargam listen`
  needs no flags.
* **Articulation gaps.** Each note ends with a short silence, so repeated notes (`S S P`) stay
  separate. A phrase boundary is a much longer rest, so the two can never be confused.
* **Taal.** A program with a taal is played on its grid (each note and rest a whole number of
  matras, the body starting on sam), and a tabla plays the theka beside the drone (see tabla.py).

Rendering is pure numpy and fully deterministic: the same program always gives the same samples.
"""

from __future__ import annotations

import numpy as np

from sargam.lexer import Program
from sargam.pitch import midi_to_hz, parse_note_name
from sargam.taal import matra_positions, rest_matras

from .tabla import theka

SAMPLE_RATE = 44_100

# Timing (seconds). The transcriber relies on these ratios: gap << phrase rest < prelude rest.
LEAD_IN = 0.3
ARTICULATION_GAP = 0.025
PHRASE_REST = 0.2
PRELUDE_REST = 0.6
TAIL = 0.5

MELODY_PEAK = 0.6
DRONE_PEAK = 0.15
ATTACK = 0.008
RELEASE = 0.012

# Harmonium-like timbre: a strong fundamental (keeps pitch detection unambiguous), reedy partials.
HARMONICS = (1.0, 0.55, 0.35, 0.22, 0.14, 0.08)


def prelude_positions(program: Program) -> list[tuple[int, int]]:
    """The calibration phrase: the raga's chalan, or its aaroh, from Sa up to upper Sa."""
    return list(program.header.raga.prelude)


def render(program: Program, sample_rate: int = SAMPLE_RATE) -> tuple[np.ndarray, int]:
    """Program -> (int16 samples shaped (n, 2), sample rate)."""
    header = program.header
    sa_midi = parse_note_name(header.sa)
    assert sa_midi is not None  # the lexer only accepts valid tonics
    note_len = int(round(header.tempo * sample_rate))

    pieces = [_silence(LEAD_IN, sample_rate)]
    pieces += [
        _note(sa_midi, pc, octave, note_len, sample_rate)
        for pc, octave in prelude_positions(program)
    ]
    pieces.append(_silence(PRELUDE_REST, sample_rate))
    body_start = sum(len(piece) for piece in pieces)
    # With a taal the rest is whole matras, so every note keeps falling on a beat.
    rest = (
        rest_matras(header.tempo) * note_len if header.taal else _samples(PHRASE_REST, sample_rate)
    )
    for phrase in program.phrases:
        pieces += [_note(sa_midi, n.pc, n.octave, note_len, sample_rate) for n in phrase.notes]
        pieces.append(np.zeros(rest))
    pieces.append(_silence(TAIL, sample_rate))

    melody = np.concatenate(pieces) * MELODY_PEAK
    sa_hz = midi_to_hz(sa_midi)
    accompaniment = tanpura(sa_hz, len(melody), sample_rate)
    if header.taal:
        lengths = [len(phrase.notes) for phrase in program.phrases]
        last = max((p[-1] for p in matra_positions(lengths, header.tempo) if p), default=0)
        accompaniment += theka(
            header.taal, sa_hz, body_start, note_len, last + 1, len(melody), sample_rate
        )
    stereo = np.stack([melody, accompaniment], axis=1)
    return np.round(np.clip(stereo, -1.0, 1.0) * 32767).astype(np.int16), sample_rate


def _samples(seconds: float, sample_rate: int) -> int:
    return int(round(seconds * sample_rate))


def _silence(seconds: float, sample_rate: int) -> np.ndarray:
    return np.zeros(_samples(seconds, sample_rate))


def _note(sa_midi: int, pc: int, octave: int, length: int, sample_rate: int) -> np.ndarray:
    """One note: `length` samples, of which the last ARTICULATION_GAP are silent."""
    gap = int(round(ARTICULATION_GAP * sample_rate))
    sounding = max(length - gap, 1)
    freq = midi_to_hz(sa_midi + 12 * octave + pc)
    t = np.arange(sounding) / sample_rate
    tone = np.zeros(sounding)
    for number, amplitude in enumerate(HARMONICS, start=1):
        if freq * number < sample_rate * 0.45:  # skip partials that would alias
            tone += amplitude * np.sin(2 * np.pi * freq * number * t)
    tone /= sum(HARMONICS)
    return np.concatenate([tone * _envelope(sounding, sample_rate), np.zeros(length - sounding)])


def _envelope(length: int, sample_rate: int) -> np.ndarray:
    """Short raised-cosine attack and release, so notes start and stop without clicks."""
    envelope = np.ones(length)
    attack = min(int(ATTACK * sample_rate), length // 2)
    release = min(int(RELEASE * sample_rate), length // 2)
    if attack:
        envelope[:attack] = _ramp(attack)
    if release:
        envelope[-release:] = _ramp(release)[::-1]
    return envelope


def _ramp(size: int) -> np.ndarray:
    return 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, size))


def tanpura(sa_hz: float, length: int, sample_rate: int) -> np.ndarray:
    """A tanpura-like drone: Pa, Sa, Sa, low Sa plucked in a slow cycle, each ringing on."""
    pluck_every = 1.13  # never a simple ratio of a matra, so the drone cannot mimic a theka
    strings = (sa_hz * 2 ** (7 / 12) / 2, sa_hz, sa_hz, sa_hz / 2)  # Pa, Sa, Sa, low Sa
    out = np.zeros(length)
    step = int(pluck_every * sample_rate)
    ring = min(length, int(4.0 * sample_rate))
    t = np.arange(ring) / sample_rate
    plucks = [_pluck(freq, t) for freq in strings]
    for index, start in enumerate(range(0, length, step)):
        end = min(length, start + ring)
        out[start:end] += plucks[index % len(strings)][: end - start]
    peak = np.max(np.abs(out)) or 1.0
    return out / peak * DRONE_PEAK


def _pluck(freq: float, t: np.ndarray) -> np.ndarray:
    # Many slowly decaying partials, a few of them slightly detuned: the shimmering "jawari" buzz
    # that makes a tanpura sound alive. Fixed detune values keep the output deterministic.
    sound = np.zeros_like(t)
    for number in range(1, 12):
        partial = freq * number
        detune = 1.0 + 0.0015 * ((number * 7) % 3 - 1)
        decay = np.exp(-t * (0.6 + 0.12 * number))
        sound += decay / number * np.sin(2 * np.pi * partial * detune * t)
    attack = np.minimum(1.0, t / 0.08)
    return sound * attack
