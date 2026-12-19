"""The raga as grammar: the "besur" (off-note) checks.

A program is only valid music in its raga if every note belongs to the raga, no phrase leaps
further than a singer would in one breath, every move lands on a note the raga uses in that
direction (asymmetric ragas such as Khamaj), and no move is one the raga forbids (zig-zag, or vakra,
ragas such as Gaud Sarang). These are checked per phrase; a ',' is a breath, so the next phrase
may start on any note.
"""

from __future__ import annotations

from sargam.errors import BesurError, SargamError, report
from sargam.lexer import Note, Phrase, Program
from sargam.ragas import SWARA_NAMES, SWARA_TOKENS, Raga, note_token

# Largest allowed jump between neighbouring notes in a phrase, in scale degrees. Four is also the
# largest step the instruction set uses, so every opcode stays playable.
MAX_LEAP = 4


def check(program: Program, errors: list[SargamError] | None = None) -> set[int]:
    """Raise BesurError at the first note that breaks the raga's rules.

    With an `errors` list, record every besur note instead and return the indices of the phrases
    that contain one (empty when everything is in raga).
    """
    raga = program.header.raga
    broken = set()
    for index, phrase in enumerate(program.phrases):
        if not check_phrase(phrase, raga, errors):
            broken.add(index)
    return broken


def check_phrase(phrase: Phrase, raga: Raga, errors: list[SargamError] | None = None) -> bool:
    """True if the phrase is grammatical; else raise (or record, with `errors`) and return False."""
    ok = True
    for note in phrase.notes:
        if not raga.contains(note.pc):
            report(_varjit_error(note, raga), errors)
            ok = False
    for previous, note in zip(phrase.notes, phrase.notes[1:]):
        if raga.contains(previous.pc) and raga.contains(note.pc):
            leap = _leap(previous, note, raga)
            if abs(leap) > MAX_LEAP:
                report(_leap_error(previous, note, leap), errors)
                ok = False
            elif not raga.allows(note.pc, leap):
                report(_direction_error(note, leap, raga), errors)
                ok = False
            elif not raga.allows_move(previous.pc, note.pc, leap):
                report(_vakra_error(previous, note, leap, raga), errors)
                ok = False
    return ok


def _varjit_error(note: Note, raga: Raga) -> BesurError:
    options = " or ".join(f"'{SWARA_TOKENS[pc]}'" for pc in raga.neighbours(note.pc))
    return BesurError(
        f"'{SWARA_TOKENS[note.pc]}' ({SWARA_NAMES[note.pc]}) is not in {raga.title}",
        line=note.line,
        col=note.col,
        length=len(note.text),
        hint=f"nearest allowed: {options}. {raga.title} uses {raga.tokens()}",
    )


def _direction_error(note: Note, leap: int, raga: Raga) -> BesurError:
    # Only asymmetric ragas get here: the note is in the raga, but not in this direction.
    way, other = ("ascending", "from above") if leap > 0 else ("descending", "from below")
    return BesurError(
        f"'{SWARA_TOKENS[note.pc]}' ({SWARA_NAMES[note.pc]}) is not used {way} in {raga.title}",
        line=note.line,
        col=note.col,
        length=len(note.text),
        hint=f"reach it {other}, or start a new phrase on it. {raga.title}: {raga.tokens()}",
    )


def _vakra_error(previous: Note, note: Note, leap: int, raga: Raga) -> BesurError:
    # A zig-zag (vakra) raga forbids some direct moves: the melody must turn back first.
    way = "up" if leap > 0 else "down"
    return BesurError(
        f"{raga.title} does not move {way} from '{SWARA_TOKENS[previous.pc]}' straight to "
        f"'{SWARA_TOKENS[note.pc]}'",
        line=note.line,
        col=note.col,
        length=len(note.text),
        hint="it is a vakra (zig-zag) raga: turn back through another note first, as its "
        f"opening phrase does ({' '.join(note_token(*n) for n in raga.prelude)})",
    )


def _leap(previous: Note, note: Note, raga: Raga) -> int:
    return raga.position(note.pc, note.octave) - raga.position(previous.pc, previous.octave)


def _leap_error(previous: Note, note: Note, leap: int) -> BesurError:
    return BesurError(
        f"leap of {abs(leap)} degrees from '{previous.text}' to '{note.text}'",
        line=note.line,
        col=note.col,
        length=len(note.text),
        hint=f"Sargam allows at most {MAX_LEAP} within a phrase; "
        "move the note an octave or split the phrase",
    )
