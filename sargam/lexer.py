"""Text -> Program: the header (raga, tonic, tempo) and the body as phrases of notes.

The lexer only knows notation: it checks that every token is a well-formed note and records where it
came from. Whether a note *belongs* in the raga is the grammar's job (grammar.py), so the two kinds
of mistakes get different, more precise messages.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

from sargam.errors import LexError, SargamError, report
from sargam.pitch import DEFAULT_SA, MAX_SA_MIDI, MIN_SA_MIDI, midi_to_name, parse_note_name
from sargam.ragas import SWARA_NAMES, TOKEN_TO_PC, Raga, get_raga, note_token
from sargam.suggest import did_you_mean
from sargam.taal import Taal, get_taal

DEFAULT_TEMPO = 0.2
MIN_TEMPO = 0.1  # shorter notes are too brief to measure their pitch reliably
MAX_TEMPO = 2.0
BODY_SEPARATOR = "---"
HEADER_KEYS = ("raag", "sa", "tempo", "taal")
# Words people naturally write instead of the header keys.
HEADER_ALIASES = {"raga": "raag", "rag": "raag", "tonic": "sa", "speed": "tempo", "tala": "taal"}
# Spoken note names people may type instead of the one-letter tokens.
SPOKEN_NAMES = {
    "sa": "S",
    "re": "R",
    "ri": "R",
    "ga": "G",
    "ma": "m",
    "pa": "P",
    "dha": "D",
    "ni": "N",
}

_NOTE_RE = re.compile(r"^(\.?)([SrRgGmMPdDnN])('?)$")
_TOKEN_STOP = set(" \t,|#")
_COMMENT_RE = re.compile(r"(^|\s)#.*$")
T = TypeVar("T")


@dataclass(frozen=True)
class Note:
    """One swara with its source position (1-based line/col) so errors can point at it."""

    pc: int
    octave: int
    line: int
    col: int

    @property
    def text(self) -> str:
        return note_token(self.pc, self.octave)

    @property
    def name(self) -> str:
        return SWARA_NAMES[self.pc]


@dataclass(frozen=True)
class Phrase:
    """A breath-length line of notes ending in ','; one phrase is one instruction."""

    notes: tuple[Note, ...]

    @property
    def line(self) -> int:
        return self.notes[0].line

    @property
    def col(self) -> int:
        return self.notes[0].col


@dataclass(frozen=True)
class Header:
    raga: Raga
    sa: str = DEFAULT_SA  # canonical spelling, e.g. "C#4"
    tempo: float = DEFAULT_TEMPO  # seconds per note when rendered
    taal: Taal | None = None  # the rhythmic cycle it is performed in, if any


@dataclass(frozen=True)
class Program:
    header: Header
    phrases: tuple[Phrase, ...]


def parse(text: str, errors: list[SargamError] | None = None) -> Program:
    """Parse Sargam source. Raises LexError with a location.

    With an `errors` list, problems in the body are recorded instead and the phrases that contain
    them are left out, so later stages can keep checking the rest. Header errors always raise:
    without a raga nothing else can be checked.
    """
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    separator = _find_separator(lines)
    header = _parse_header(lines[:separator])
    phrases = _parse_body(lines[separator + 1 :], first_line=separator + 2, errors=errors)
    return Program(header=header, phrases=tuple(phrases))


def _find_separator(lines: list[str]) -> int:
    for index, line in enumerate(lines):
        if _strip_comment(line).strip() == BODY_SEPARATOR:
            return index
    raise LexError(
        "missing '---' between the header and the notes",
        line=1,
        col=1,
        hint="a program starts with 'raag <name>', then a line '---', then the notes",
    )


def _strip_comment(line: str) -> str:
    # '#' starts a comment only at line start or after whitespace, so 'sa C#4' keeps its sharp.
    return _COMMENT_RE.sub("", line)


def _parse_header(lines: list[str]) -> Header:
    values: dict[str, tuple[str, int, int]] = {}  # key -> (value, line, col of value)
    for number, raw in enumerate(lines, start=1):
        line = _strip_comment(raw)
        if not line.strip():
            continue
        key_col = len(line) - len(line.lstrip()) + 1
        parts = line.split(None, 1)
        key = parts[0].lower()
        if key not in HEADER_KEYS:
            guess = did_you_mean(key, HEADER_KEYS + tuple(HEADER_ALIASES))
            guess = HEADER_ALIASES.get(guess, guess)
            raise LexError(
                f"unknown header key '{parts[0]}'",
                line=number,
                col=key_col,
                length=len(parts[0]),
                hint=(f"did you mean '{guess}'? " if guess else "")
                + "header keys are 'raag', 'sa', 'tempo' and 'taal'",
            )
        if key in values:
            raise LexError(f"'{key}' is given twice", line=number, col=key_col, length=len(key))
        if len(parts) < 2:
            raise LexError(f"'{key}' needs a value", line=number, col=key_col, length=len(key))
        value = parts[1].strip()
        values[key] = (value, number, line.index(value, key_col - 1 + len(parts[0])) + 1)

    if "raag" not in values:
        raise LexError(
            "the header must name a raga",
            line=1,
            col=1,
            hint="add a line like 'raag bhupali' before '---'",
        )
    return Header(
        raga=_header_raga(*values["raag"]),
        sa=_header_sa(*values["sa"]) if "sa" in values else DEFAULT_SA,
        tempo=_header_tempo(*values["tempo"]) if "tempo" in values else DEFAULT_TEMPO,
        taal=_located(get_taal, *values["taal"]) if "taal" in values else None,
    )


def _header_raga(value: str, line: int, col: int) -> Raga:
    return _located(get_raga, value, line, col)


def _header_sa(value: str, line: int, col: int) -> str:
    return _located(parse_sa, value, line, col)


def _header_tempo(value: str, line: int, col: int) -> float:
    return _located(parse_tempo, value, line, col)


def _located(check: Callable[[str], T], value: str, line: int, col: int) -> T:
    """Run a header validator and attach the value's source position to any error."""
    try:
        return check(value)
    except SargamError as err:
        raise LexError(err.message, line=line, col=col, length=len(value), hint=err.hint) from None


def parse_sa(value: str) -> str:
    """Validate a tonic name (also used by CLI options) and return its canonical spelling."""
    midi = parse_note_name(value)
    if midi is None:
        raise LexError(f"'{value}' is not a note name", hint="write the tonic like C#4, D4 or Bb3")
    if not MIN_SA_MIDI <= midi <= MAX_SA_MIDI:
        low, high = midi_to_name(MIN_SA_MIDI), midi_to_name(MAX_SA_MIDI)
        raise LexError(
            f"Sa = {value} is outside the playable range",
            hint=f"choose a tonic from {low} to {high}",
        )
    return midi_to_name(midi)


def parse_tempo(value: str) -> float:
    """Validate a tempo in seconds per note (also used by CLI options)."""
    try:
        tempo = float(value)
    except ValueError:
        tempo = float("nan")
    if not MIN_TEMPO <= tempo <= MAX_TEMPO:  # also rejects nan
        raise LexError(
            f"tempo '{value}' is not a number of seconds between {MIN_TEMPO} and {MAX_TEMPO}",
            hint="tempo is seconds per note, e.g. 'tempo 0.2'",
        )
    return tempo


def _parse_body(
    lines: list[str], first_line: int, errors: list[SargamError] | None = None
) -> list[Phrase]:
    phrases: list[Phrase] = []
    current: list[Note] = []
    broken = False  # the current phrase had a bad token: drop it rather than misread it
    for number, line in enumerate(lines, start=first_line):
        col = 0
        while col < len(line):
            char = line[col]
            if char in " \t|":  # bar lines are visual only
                col += 1
            elif char == "#":
                break
            elif char == ",":
                if not current and not broken:
                    report(
                        LexError(
                            "empty phrase",
                            line=number,
                            col=col + 1,
                            hint="every ',' must end a phrase of at least one note; "
                            "remove this ','",
                        ),
                        errors,
                    )
                elif not broken:
                    phrases.append(Phrase(tuple(current)))
                current, broken = [], False
                col += 1
            else:
                end = col
                while end < len(line) and line[end] not in _TOKEN_STOP:
                    end += 1
                try:
                    current.append(_parse_note(line[col:end], number, col + 1))
                except LexError as err:
                    report(err, errors)
                    broken = True
                col = end
    if current and not broken:
        # A missing final ',' is harmless; the canonical formatter adds it back.
        phrases.append(Phrase(tuple(current)))
    return phrases


def _parse_note(token: str, line: int, col: int) -> Note:
    match = _NOTE_RE.match(token)
    if match is None:
        raise LexError(
            f"'{token}' is not a note",
            line=line,
            col=col,
            length=len(token),
            hint=_bad_token_hint(token),
        )
    lower, letter, upper = match.groups()
    if lower and upper:
        raise LexError(
            f"'{token}' is marked both lower ('.') and upper (\"'\") octave",
            line=line,
            col=col,
            length=len(token),
            hint="use one mark: '.N' for mandra (lower), \"N'\" for taar (upper)",
        )
    octave = -1 if lower else (1 if upper else 0)
    return Note(pc=TOKEN_TO_PC[letter], octave=octave, line=line, col=col)


def _bad_token_hint(token: str) -> str:
    bare = token.strip(".'")
    if bare.lower() in SPOKEN_NAMES:
        return f"write notes as single letters: '{bare}' is '{SPOKEN_NAMES[bare.lower()]}'"
    if bare in ("s", "p"):
        return f"Sa and Pa have no komal/tivra form; write '{bare.upper()}'"
    if token.startswith("..") or token.endswith("''"):
        return "Sargam has three octaves: '.X' (mandra), 'X' (madhya), \"X'\" (taar)"
    return "notes are S r R g G m M P d D n N (lowercase = komal, M = tivra Ma)"
