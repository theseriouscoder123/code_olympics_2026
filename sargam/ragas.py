"""Swaras (notes) and ragas as plain data.

A raga here is a note set plus movement rules (which notes go up, which come down, which direct
moves are forbidden). The ragas themselves live in `ragas.toml`, and users can add their own files
with `sargam --ragas FILE`, so adding a raga never means changing code. Positions count scale
degrees *within the raga*, so steps (and therefore instructions) are the same in every key and mean
"move N notes along this raga", exactly as a musician thinks of a phrase.
"""

from __future__ import annotations

import tomllib
from collections.abc import Callable
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

from sargam.errors import SargamError
from sargam.suggest import did_you_mean

# Pitch class (semitones above Sa) -> ASCII token and spoken name.
# fmt: off
SWARA_TOKENS: dict[int, str] = {
    0: "S", 1: "r", 2: "R", 3: "g", 4: "G", 5: "m",
    6: "M", 7: "P", 8: "d", 9: "D", 10: "n", 11: "N",
}
SWARA_NAMES: dict[int, str] = {
    0: "Sa", 1: "komal Re", 2: "shuddha Re", 3: "komal Ga", 4: "shuddha Ga", 5: "shuddha Ma",
    6: "tivra Ma", 7: "Pa", 8: "komal Dha", 9: "shuddha Dha", 10: "komal Ni", 11: "shuddha Ni",
}
# fmt: on
TOKEN_TO_PC: dict[str, int] = {token: pc for pc, token in SWARA_TOKENS.items()}

# Octaves: mandra (lower) = -1, madhya (middle) = 0, taar (upper) = +1.
MIN_OCTAVE = -1
MAX_OCTAVE = 1

# Numbers are written in base 5 so every raga (all have >= 5 notes) can spell every digit.
DIGIT_BASE = 5


def note_token(pc: int, octave: int) -> str:
    """The ASCII spelling of a note, e.g. (11, -1) -> '.N', (0, 1) -> "S'"."""
    token = SWARA_TOKENS[pc]
    if octave < 0:
        return "." + token
    if octave > 0:
        return token + "'"
    return token


@dataclass(frozen=True)
class Raga:
    """A melodic framework used as a grammar.

    `aaroh` / `avroh` are the pitch classes allowed when ascending / descending, each in ascending
    order within one octave, starting with Sa (0). Most ragas use the same notes both ways; an
    asymmetric raga like Khamaj skips Re going up and uses komal Ni coming down.

    Positions and steps count degrees of `scale`, every note the raga uses in either direction, so
    instructions mean the same in every raga; the grammar then checks each move's direction.
    """

    name: str
    aaroh: tuple[int, ...]
    avroh: tuple[int, ...]
    mood: str
    display: str = ""
    # Forbidden direct moves as (from pc, to pc, +1 up / -1 down): the zig-zag (vakra) rules.
    vakra: frozenset[tuple[int, int, int]] = field(default_factory=frozenset)
    # The opening phrase of every recording, as (pc, octave), from Sa to upper Sa.
    chalan: tuple[tuple[int, int], ...] = ()

    @property
    def title(self) -> str:
        return f"Raag {self.display or self.name.capitalize()}"

    @property
    def prelude(self) -> tuple[tuple[int, int], ...]:
        """The calibration phrase: the chalan if given, else the aaroh up to upper Sa."""
        return self.chalan or tuple((pc, 0) for pc in self.aaroh) + ((0, 1),)

    @property
    def scale(self) -> tuple[int, ...]:
        return tuple(sorted(set(self.aaroh) | set(self.avroh)))

    @property
    def symmetric(self) -> bool:
        return self.aaroh == self.avroh

    def allows_move(self, start: int, end: int, step: int) -> bool:
        """Is moving from pitch class `start` to `end` by `step` degrees allowed in this raga?"""
        direction = (step > 0) - (step < 0)
        return self.allows(end, step) and (start, end, direction) not in self.vakra

    def allows(self, pc: int, direction: int) -> bool:
        """Can a move in `direction` (+1 up, -1 down, 0 repeat) land on `pc`?"""
        if direction > 0:
            return pc in self.aaroh
        if direction < 0:
            return pc in self.avroh
        return self.contains(pc)

    @property
    def size(self) -> int:
        return len(self.scale)

    def contains(self, pc: int) -> bool:
        return pc in self.scale

    def index_of(self, pc: int) -> int:
        """Scale degree of a pitch class within one octave (0 = Sa); ValueError if not in raga."""
        return self.scale.index(pc)

    def position(self, pc: int, octave: int) -> int:
        """Absolute scale degree: lets us measure steps between notes in the raga's own units."""
        return octave * self.size + self.index_of(pc)

    def note_at(self, position: int) -> tuple[int, int]:
        """Inverse of `position`: (pitch class, octave). The octave may be out of playable range."""
        octave, index = divmod(position, self.size)
        return self.scale[index], octave

    def lowest_position(self) -> int:
        return self.position(0, MIN_OCTAVE)

    def highest_position(self) -> int:
        return self.position(self.scale[-1], MAX_OCTAVE)

    def neighbours(self, pc: int) -> list[int]:
        """The raga's notes just below and just above `pc` (wrapping at Sa); used for besur hints.

        A musician fixing a wrong note reaches for the allowed notes on either side, so suggest
        those rather than the single closest one.
        """
        below = max((other for other in self.scale if other < pc), default=self.scale[-1])
        above = min((other for other in self.scale if other > pc), default=0)
        return [below] if below == above else [below, above]

    def tokens(self) -> str:
        """The notes, as a musician would list them; aaroh / avroh when they differ."""
        if self.symmetric:
            return " ".join(SWARA_TOKENS[pc] for pc in self.scale)
        up = " ".join(SWARA_TOKENS[pc] for pc in self.aaroh)
        down = " ".join(SWARA_TOKENS[pc] for pc in reversed(self.avroh))
        return f"{up} S' / S' {down}"


_Fail = Callable[[str], SargamError]  # builds an error naming the file and the raga


def load_ragas(text: str, source: str) -> dict[str, Raga]:
    """Parse and check raga definitions (TOML, see ragas.toml); errors name the file and raga."""
    try:
        tables = tomllib.loads(text)
    except tomllib.TOMLDecodeError as err:
        raise SargamError(f"{source}: not a valid raga file ({err})") from None
    ragas = {}
    for name, table in tables.items():
        raga = _raga_from_table(name.lower(), table, source)
        ragas[raga.name] = raga
    return ragas


def _raga_from_table(name: str, table: object, source: str) -> Raga:
    def fail(problem: str) -> SargamError:
        return SargamError(f"{source}: raga '{name}': {problem}")

    if not isinstance(table, dict):
        raise fail('must be a table like [name] with aaroh = "S R G P D"')
    unknown = set(table) - {"aaroh", "avroh", "vakra", "chalan", "title", "mood"}
    if unknown:
        raise fail(f"unknown field '{sorted(unknown)[0]}'")
    if "aaroh" not in table:
        raise fail("needs an aaroh")
    aaroh = _note_list(table["aaroh"], fail, "aaroh")
    avroh = _note_list(table.get("avroh", table["aaroh"]), fail, "avroh")
    vakra = frozenset(_vakra_move(move, fail) for move in table.get("vakra", []))
    chalan = _chalan(table["chalan"], fail) if "chalan" in table else ()
    raga = Raga(
        name=name,
        aaroh=aaroh,
        avroh=avroh,
        mood=str(table.get("mood", "")),
        display=str(table.get("title", "")),
        vakra=vakra,
        chalan=chalan,
    )
    if raga.size < DIGIT_BASE:
        raise fail(f"needs at least {DIGIT_BASE} notes, so numbers can be spelled")
    for start, end, _ in vakra:
        if not (raga.contains(start) and raga.contains(end)):
            raise fail("a vakra move uses a note the raga does not have")
    if chalan:
        _check_chalan(raga, fail)
    return raga


def _tokens(value: object, fail: _Fail, what: str) -> list[str]:
    if not isinstance(value, str) or not value.split():
        raise fail(f'{what} must be notes like "S R G P D"')
    notes = []
    for token in value.split():
        if token.strip(".'") not in TOKEN_TO_PC:
            raise fail(f"'{token}' in {what} is not a note")
        notes.append(token)
    return notes


def _note_list(value: object, fail: _Fail, what: str) -> tuple[int, ...]:
    notes = tuple(TOKEN_TO_PC[token] for token in _tokens(value, fail, what))
    if notes[0] != 0 or list(notes) != sorted(set(notes)):
        raise fail(f"{what} must start with S and list each note once, low to high")
    return notes


def _vakra_move(move: object, fail: _Fail) -> tuple[int, int, int]:
    if not isinstance(move, str) or len(move.split(">")) + len(move.split("<")) != 3:
        raise fail(f'vakra move {move!r} must look like "G>m" (up) or "N<D" (down)')
    up = ">" in move
    start, end = move.split(">" if up else "<")
    if start not in TOKEN_TO_PC or end not in TOKEN_TO_PC:
        raise fail(f'vakra move {move!r} must join two notes, like "G>m"')
    return TOKEN_TO_PC[start], TOKEN_TO_PC[end], 1 if up else -1


def _chalan(value: object, fail: _Fail) -> tuple[tuple[int, int], ...]:
    notes = []
    for token in _tokens(value, fail, "chalan"):
        octave = -1 if token.startswith(".") else 1 if token.endswith("'") else 0
        notes.append((TOKEN_TO_PC[token.strip(".'")], octave))
    if notes[0] != (0, 0) or notes[-1] != (0, 1):
        raise fail("chalan must start on S and end on upper S'")
    return tuple(notes)


def _check_chalan(raga: Raga, fail: _Fail) -> None:
    # The chalan is a phrase of the raga, so it must obey the raga's own rules.
    for (a, oa), (b, ob) in zip(raga.chalan, raga.chalan[1:]):
        if not (raga.contains(a) and raga.contains(b)):
            raise fail("the chalan uses a note the raga does not have")
        step = raga.position(b, ob) - raga.position(a, oa)
        if not raga.allows_move(a, b, step):
            raise fail(f"the chalan breaks its own rule at {note_token(a, oa)} {note_token(b, ob)}")


def _validate_registry(ragas: dict[str, Raga]) -> None:
    # Recordings identify a raga by its opening phrase, so no two may share one.
    seen: dict[tuple[tuple[int, int], ...], str] = {}
    for raga in ragas.values():
        other = seen.setdefault(raga.prelude, raga.name)
        if other != raga.name:
            raise SargamError(
                f"ragas '{other}' and '{raga.name}' have the same opening phrase",
                hint="give one of them a different chalan, so recordings can tell them apart",
            )


def _builtin_ragas() -> dict[str, Raga]:
    text = resources.files("sargam").joinpath("ragas.toml").read_text(encoding="utf-8")
    ragas = load_ragas(text, "ragas.toml")
    _validate_registry(ragas)
    return ragas


RAGAS: dict[str, Raga] = _builtin_ragas()


def register_file(path: str) -> list[str]:
    """Add the ragas defined in a user's file (`sargam --ragas FILE`); returns their names.

    This extends the registry for the rest of the process, like a command-line configuration
    option; it is called once at start-up, before any program is read.
    """
    file = Path(path)
    try:
        text = file.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        raise SargamError(f"cannot read raga file '{path}'") from None
    added = load_ragas(text, file.name)
    clash = sorted(set(added) & set(RAGAS))
    if clash:
        raise SargamError(
            f"{file.name}: raga '{clash[0]}' already exists", hint="pick another name"
        )
    _validate_registry({**RAGAS, **added})
    RAGAS.update(added)
    return list(added)


def get_raga(name: str) -> Raga:
    """Look up a raga by name (case-insensitive), with a helpful error listing the known ones."""
    raga = RAGAS.get(name.strip().lower())
    if raga is None:
        known = ", ".join(sorted(RAGAS))
        guess = did_you_mean(name.strip(), RAGAS)
        hint = f"did you mean '{guess}'? " if guess else ""
        raise SargamError(f"unknown raga '{name}'", hint=f"{hint}known ragas: {known}")
    return raga
