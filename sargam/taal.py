"""Taal: the rhythmic cycle a performance is set in, and its theka (the tabla's basic pattern).

A program may name a taal in its header (`taal teentaal`). The notes and their meaning do not
change. What changes is how the program is performed:

* every note lasts one *matra* (beat), and every phrase rest a whole number of matras, so the melody
  sits on the taal's grid;
* the body starts on *sam*, the first beat of the cycle, after an unaccompanied prelude (as an alaap
  is sung before the tabla enters);
* a tabla plays the theka on the drone's channel, and `listen` recognises the taal from it;
* a performance resolves on sam, so `check` warns when the last note misses it, and
  `compose --taal` pads the program so that it lands there.

Each bol (stroke) is one matra. The bols with the resonant bass drum (bayan) are what tells taals
apart: their pattern over the cycle is distinct for every taal, so it identifies the taal.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from typing import TYPE_CHECKING

from sargam.errors import SargamError, SargamWarning
from sargam.suggest import did_you_mean

if TYPE_CHECKING:  # the lexer imports this module, so only for type hints
    from sargam.lexer import Program

# Bols played with the bayan (the bass drum) ringing. The others are dayan (treble drum) strokes
# or dry slaps.
BAYAN_BOLS = {"dha", "dhin", "dhi", "ge"}
REST_SECONDS = 0.15  # a phrase rest lasts at least this long, so `listen` can still hear it


@dataclass(frozen=True)
class Taal:
    """A rhythmic cycle: its theka, one bol per matra, and how the cycle divides into sections."""

    name: str
    theka: tuple[str, ...]
    vibhags: tuple[int, ...]  # section lengths; claps fall on their first beats
    khali: tuple[int, ...]  # sections (0-based) marked by a wave instead of a clap

    @property
    def title(self) -> str:
        return self.name.capitalize()

    @property
    def beats(self) -> int:
        return len(self.theka)

    @property
    def bayan(self) -> tuple[bool, ...]:
        """For each matra, whether its bol has the bass drum: the taal's fingerprint."""
        return tuple(bol in BAYAN_BOLS for bol in self.theka)

    def marks(self) -> dict[int, str]:
        """The first matra of each section and its conventional mark: X sam, 0 khali (a wave),
        2 3 ... the following claps."""
        marks, start, clap = {}, 0, 1
        for index, length in enumerate(self.vibhags):
            if index == 0 and index not in self.khali:
                marks[start] = "X"
            elif index in self.khali:
                marks[start] = "0"
            else:
                clap += 1
                marks[start] = str(clap)
            start += length
        return marks

    def notation(self) -> str:
        """The theka in sections, each headed by its mark."""
        starts = list(self.marks().items()) + [(self.beats, "")]
        return " | ".join(
            f"{mark} " + " ".join(self.theka[start:end])
            for (start, mark), (end, _) in zip(starts, starts[1:])
        )


def _taal(name: str, vibhags: str, khali: tuple[int, ...]) -> Taal:
    sections = [section.split() for section in vibhags.split("|")]
    theka = tuple(bol for section in sections for bol in section)
    return Taal(name, theka, tuple(len(section) for section in sections), khali)


TAALS: dict[str, Taal] = {
    taal.name: taal
    for taal in (
        _taal(
            "teentaal",
            "dha dhin dhin dha | dha dhin dhin dha | na tin tin na | ta dhin dhin dha",
            (2,),
        ),
        _taal("jhaptaal", "dhi na | dhi dhi na | ti na | dhi dhi na", (2,)),
        _taal("rupak", "tin tin na | dhi na | dhi na", (0,)),
        _taal("keherwa", "dha ge na ti | na ka dhi na", (1,)),
        _taal("dadra", "dha dhi na | dha ti na", (1,)),
    )
}


def get_taal(name: str) -> Taal:
    """Look up a taal by name (case-insensitive), with a helpful error listing the known ones."""
    taal = TAALS.get(name.strip().lower())
    if taal is None:
        guess = did_you_mean(name.strip(), TAALS)
        hint = f"did you mean '{guess}'? " if guess else ""
        raise SargamError(f"unknown taal '{name}'", hint=f"{hint}known taals: {', '.join(TAALS)}")
    return taal


def rest_matras(tempo: float) -> int:
    """Matras in one phrase rest: one, or more when matras are too short to hear as a pause."""
    return max(1, math.ceil(REST_SECONDS / tempo - 1e-9))


def matra_positions(phrase_lengths: list[int], tempo: float) -> list[list[int]]:
    """The matra (counted from sam = 0) on which each note of each phrase falls."""
    positions, now = [], 0
    for length in phrase_lengths:
        positions.append(list(range(now, now + length)))
        now += length + rest_matras(tempo)
    return positions


def sam_warning(program: Program) -> SargamWarning | None:
    """A warning if a program set in a taal does not end on sam, the first beat of a cycle.

    A performance resolves on sam: the whole cycle leads there. It is a matter of style, not of
    meaning, so it is a warning; `compose --taal` pads a program so that it lands there.
    """
    taal = program.header.taal
    if taal is None or not program.phrases:
        return None
    positions = matra_positions([len(p.notes) for p in program.phrases], program.header.tempo)
    beat = positions[-1][-1] % taal.beats
    if beat == 0:
        return None
    last = program.phrases[-1].notes[-1]
    return SargamWarning(
        f"the melody ends on matra {beat + 1} of {taal.title}, not on sam",
        line=last.line,
        col=last.col,
        length=len(last.text),
        hint=f"a performance resolves on sam (matra 1); 'sargam compose --taal {taal.name}' pads "
        f"a program to land there. {taal.title}: {taal.notation()}",
    )


def padding(position: int, taal: Taal, tempo: float) -> list[int] | None:
    """Lengths of no-op phrases to add so a note starting at matra `position` falls on sam.

    One-note phrases are no-ops; a two-note phrase pushes 0, harmless at the end of a program.
    With rests of r matras they take 1 + r and 2 + r matras, and together reach any offset.
    """
    rest = rest_matras(tempo)
    need = -position % taal.beats
    best: list[int] | None = None
    for twos in range(taal.beats):
        for ones in range(taal.beats):
            if (ones * (1 + rest) + twos * (2 + rest)) % taal.beats == need:
                option = [2] * twos + [1] * ones
                if best is None or len(option) < len(best):
                    best = option
    return best
