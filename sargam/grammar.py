"""The raga as grammar: the "besur" (off-note) checks.

A program is only valid music in its raga if every note belongs to the raga and no phrase leaps
further than a singer would in one breath. These are checked per phrase; a ',' is a breath, so the
next phrase may start on any note.
"""

from __future__ import annotations

from sargam.errors import BesurError
from sargam.lexer import Note, Phrase, Program
from sargam.ragas import SWARA_NAMES, SWARA_TOKENS, Raga

# Largest allowed jump between neighbouring notes in a phrase, in scale degrees. Four is also the
# largest step the instruction set uses, so every opcode stays playable.
MAX_LEAP = 4


def check(program: Program) -> None:
    """Raise BesurError at the first note that breaks the raga's rules."""
    raga = program.header.raga
    for phrase in program.phrases:
        check_phrase(phrase, raga)


def check_phrase(phrase: Phrase, raga: Raga) -> None:
    for note in phrase.notes:
        _check_varjit(note, raga)
    for previous, note in zip(phrase.notes, phrase.notes[1:]):
        _check_leap(previous, note, raga)


def _check_varjit(note: Note, raga: Raga) -> None:
    if raga.contains(note.pc):
        return
    options = " or ".join(f"'{SWARA_TOKENS[pc]}'" for pc in raga.neighbours(note.pc))
    raise BesurError(
        f"'{SWARA_TOKENS[note.pc]}' ({SWARA_NAMES[note.pc]}) is not in {raga.title}",
        line=note.line,
        col=note.col,
        length=len(note.text),
        hint=f"nearest allowed: {options}. {raga.title} uses {raga.tokens()}",
    )


def _check_leap(previous: Note, note: Note, raga: Raga) -> None:
    leap = raga.position(note.pc, note.octave) - raga.position(previous.pc, previous.octave)
    if abs(leap) <= MAX_LEAP:
        return
    raise BesurError(
        f"leap of {abs(leap)} degrees from '{previous.text}' to '{note.text}'",
        line=note.line,
        col=note.col,
        length=len(note.text),
        hint=f"Sargam allows at most {MAX_LEAP} within a phrase; "
        "move the note an octave or split the phrase",
    )
