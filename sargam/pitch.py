"""Western note names <-> frequencies, for the `sa` header (the tonic used when rendering audio).

Sargam itself is key-independent; only the audio layer needs to know where Sa sits in absolute pitch.
"""

from __future__ import annotations

import math
import re

A4_HZ = 440.0
A4_MIDI = 69
DEFAULT_SA = "C#4"

_NAME_RE = re.compile(r"^([A-Ga-g])([#b]?)(-?\d)$")
_LETTER_SEMITONES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_SHARP_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

# Sa must leave room for the mandra and taar octaves to stay audible and inside YIN's reliable range.
MIN_SA_MIDI = 48  # C3
MAX_SA_MIDI = 71  # B4


def parse_note_name(name: str) -> int | None:
    """'C#4' -> MIDI number 61. Returns None if the text is not a note name."""
    match = _NAME_RE.match(name.strip())
    if not match:
        return None
    letter, accidental, octave = match.groups()
    semitone = _LETTER_SEMITONES[letter.upper()] + {"": 0, "#": 1, "b": -1}[accidental]
    return (int(octave) + 1) * 12 + semitone


def midi_to_name(midi: int) -> str:
    """Canonical spelling (sharps only): 61 -> 'C#4'."""
    return f"{_SHARP_NAMES[midi % 12]}{midi // 12 - 1}"


def midi_to_hz(midi: float) -> float:
    return A4_HZ * 2.0 ** ((midi - A4_MIDI) / 12.0)


def hz_to_midi(hz: float) -> float:
    return A4_MIDI + 12.0 * math.log2(hz / A4_HZ)
