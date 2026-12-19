"""A simulated human performer: the same program, sung the way a person sings it.

`play` is a machine: every note exactly in tune and exactly on the beat. A person is not, and
`listen` should not depend on it. `play --human SEED` sings the melody with the imperfections a
real singer has, all random but repeatable (the seed fixes them):

* **timing**: each note starts a little early or late, and the tempo slowly speeds up and
  relaxes over the performance (a taal's tabla keeps strict time, so with a taal it does not);
* **intonation**: each note is a little sharp or flat, and the whole performance slowly drifts
  away from the tonic and back, as unaccompanied singers do;
* **vibrato** on longer notes, and uneven **loudness** and **attacks**.

The prelude is sung the same way. Only the melody changes; drone and tabla are the machine's.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from sargam.audio.synth import ATTACK, RELEASE, voice
from sargam.lexer import Program
from sargam.performance import TimedNote, timeline


@dataclass(frozen=True)
class Singer:
    """How imprecise the performer is. Sizes are for a careful amateur, not a beginner."""

    timing: float = 0.05  # standard deviation of each onset, in beats ...
    timing_limit: float = 0.025  # ... but at most this many seconds, however slow the tempo
    wander: float = 0.04  # slow tempo change, as a fraction of the tempo
    wander_period: float = 23.0  # seconds
    intonation: float = 0.08  # standard deviation of each note's pitch, in semitones
    drift: float = 0.35  # largest slow drift of the tuning, in semitones
    drift_period: float = 41.0  # seconds
    vibrato: float = 0.18  # depth in semitones, on notes of VIBRATO_FROM seconds or more
    vibrato_rate: float = 5.5  # Hz


VIBRATO_FROM = 0.3
# The silence a singer always leaves before the next note: a fifth of a beat, at most 40 ms.
BREATH, BREATH_LIMIT = 0.2, 0.04
CLIP = 2.0  # random deviations are limited to this many standard deviations


def sing(program: Program, sample_rate: int, seed: int, singer: Singer = Singer()) -> np.ndarray:
    """The melody (float samples at full scale 1.0), as long as the machine's performance."""
    random = np.random.default_rng(seed)
    performed = timeline(program)
    steady = program.header.taal is not None
    notes = performed.prelude + [note for phrase in performed.phrases for note in phrase]
    out = np.zeros(int(round(performed.end * sample_rate)) + sample_rate)
    # The singer tunes to the drone's Sa before starting, then drifts flat or sharp and back.
    drift_sign = random.choice([-1.0, 1.0])
    times = [_timing(note, performed.beat, singer, random, steady) for note in notes]
    breath = min(BREATH * performed.beat, BREATH_LIMIT)
    # A singer breaks between notes, however late one ends or early the next begins: a repeated
    # note is sung again, not held.
    times = [
        (start, min(end, following - breath))
        for (start, end), (following, _) in zip(times, times[1:] + [(np.inf, np.inf)])
    ]
    for note, (start, end) in zip(notes, times):
        a, b = int(round(start * sample_rate)), int(round(end * sample_rate))
        t = np.arange(b - a) / sample_rate
        pitch = note.key + _deviation(random, singer.intonation)
        pitch += drift_sign * singer.drift * np.sin(2 * np.pi * (start + t) / singer.drift_period)
        pitch = pitch + _vibrato(t, singer) if end - start >= VIBRATO_FROM else pitch
        attack = ATTACK * random.uniform(1.0, 3.0)
        level = random.uniform(0.75, 1.0)
        out[a:b] += (
            voice(np.broadcast_to(pitch, t.shape), sample_rate)
            * level
            * _shape(len(t), int(attack * sample_rate), int(RELEASE * sample_rate))
        )
    return out[: int(round(performed.end * sample_rate))]


def _timing(
    note: TimedNote, beat: float, singer: Singer, random: np.random.Generator, steady: bool
) -> tuple[float, float]:
    """When the singer actually starts and stops the note."""

    def warp(t: float) -> float:
        if steady:
            return t
        cycle = 2 * np.pi / singer.wander_period
        return t + singer.wander / cycle * (1 - np.cos(cycle * t))  # tempo varies by +-wander

    spread = min(singer.timing * beat, singer.timing_limit)  # seconds
    start = warp(note.start) + _deviation(random, spread)
    end = warp(note.start + note.length) + _deviation(random, spread / 2)
    return start, max(end, start + 0.6 * note.length)


def _deviation(random: np.random.Generator, size: float) -> float:
    return float(np.clip(random.normal(0.0, size), -CLIP * size, CLIP * size))


def _vibrato(t: np.ndarray, singer: Singer) -> np.ndarray:
    """Vibrato that grows in after the note settles, as a singer's does."""
    onset = np.clip((t - 0.12) / 0.15, 0.0, 1.0)
    return singer.vibrato * onset * np.sin(2 * np.pi * singer.vibrato_rate * t)


def _shape(length: int, attack: int, release: int) -> np.ndarray:
    envelope = np.ones(length)
    attack, release = min(attack, length // 2), min(release, length // 2)
    if attack:
        envelope[:attack] = 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, attack))
    if release:
        envelope[-release:] = 0.5 + 0.5 * np.cos(np.linspace(0, np.pi, release))
    return envelope
