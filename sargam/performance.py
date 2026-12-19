"""When every note of a performance sounds, in seconds: the timeline `play` renders.

The synthesiser works in samples; the MIDI export and the visual score need the same timing in
seconds. This is the one description of it they share, built from the synthesiser's constants.
"""

from __future__ import annotations

from dataclasses import dataclass

from sargam.audio.synth import (
    ARTICULATION_GAP,
    LEAD_IN,
    PHRASE_REST,
    PRELUDE_REST,
    TAIL,
    prelude_positions,
)
from sargam.lexer import Program
from sargam.pitch import parse_note_name
from sargam.taal import rest_matras


@dataclass(frozen=True)
class TimedNote:
    """A note as performed: onset and sounding length in seconds, and its MIDI key."""

    start: float
    length: float
    key: int
    pc: int
    octave: int


@dataclass(frozen=True)
class Timeline:
    prelude: list[TimedNote]
    phrases: list[list[TimedNote]]  # one list per phrase of the program
    body_start: float  # where the program proper (and, with a taal, sam) begins
    end: float  # the end of the recording
    beat: float  # seconds per note (one matra in a taal)


def timeline(program: Program) -> Timeline:
    """The performance of `program`, as `sargam play` lays it out."""
    header = program.header
    sa = parse_note_name(header.sa)
    assert sa is not None  # the lexer only accepts valid tonics
    beat = header.tempo

    def timed(at: float, pc: int, octave: int) -> TimedNote:
        return TimedNote(at, beat - ARTICULATION_GAP, sa + 12 * octave + pc, pc, octave)

    clock = LEAD_IN
    prelude = []
    for pc, octave in prelude_positions(program):
        prelude.append(timed(clock, pc, octave))
        clock += beat
    clock += PRELUDE_REST
    body_start = clock
    rest = rest_matras(beat) * beat if header.taal else PHRASE_REST
    phrases = []
    for phrase in program.phrases:
        phrases.append(
            [timed(clock + i * beat, n.pc, n.octave) for i, n in enumerate(phrase.notes)]
        )
        clock += beat * len(phrase.notes) + rest
    return Timeline(prelude, phrases, body_start, clock + TAIL, beat)
