"""Swaras (notes) and ragas as plain data.

A raga here is a note set plus direction rules; adding a raga means adding an entry to RAGAS, not
code. Positions count scale degrees *within the raga*, so steps (and therefore instructions) are the
same in every key and mean "move N notes along this raga", exactly as a musician thinks of a phrase.
"""

from __future__ import annotations

from dataclasses import dataclass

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
    order within one octave, starting with Sa (0). v1 ragas are symmetric, so `scale` = aaroh.
    """

    name: str
    aaroh: tuple[int, ...]
    avroh: tuple[int, ...]
    mood: str

    @property
    def title(self) -> str:
        return f"Raag {self.name.capitalize()}"

    @property
    def scale(self) -> tuple[int, ...]:
        return self.aaroh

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
        return " ".join(SWARA_TOKENS[pc] for pc in self.scale)


def _raga(name: str, notes: str, mood: str) -> Raga:
    scale = tuple(TOKEN_TO_PC[token] for token in notes.split())
    return Raga(name=name, aaroh=scale, avroh=scale, mood=mood)


RAGAS: dict[str, Raga] = {
    raga.name: raga
    for raga in (
        _raga("bhupali", "S R G P D", "pentatonic, bright and serene; evening"),
        _raga("malkauns", "S g m d n", "pentatonic, deep and meditative; late night"),
        _raga("yaman", "S R G M P D N", "all seven notes with tivra Ma; romantic, evening"),
        _raga("bhairav", "S r G m P d N", "komal Re and komal Dha; solemn, dawn"),
    )
}


def _validate_registry() -> None:
    # Guard the assumptions the rest of the language relies on, so a bad edit fails at import.
    for raga in RAGAS.values():
        assert raga.scale[0] == 0, f"{raga.name}: scale must start on Sa"
        assert list(raga.scale) == sorted(set(raga.scale)), f"{raga.name}: scale must ascend"
        assert raga.size >= DIGIT_BASE, f"{raga.name}: needs >= {DIGIT_BASE} notes to spell digits"
        assert raga.aaroh == raga.avroh, f"{raga.name}: v1 supports symmetric ragas only"


_validate_registry()


def get_raga(name: str) -> Raga:
    """Look up a raga by name (case-insensitive), with a helpful error listing the known ones."""
    raga = RAGAS.get(name.strip().lower())
    if raga is None:
        known = ", ".join(sorted(RAGAS))
        guess = did_you_mean(name.strip(), RAGAS)
        hint = f"did you mean '{guess}'? " if guess else ""
        raise SargamError(f"unknown raga '{name}'", hint=f"{hint}known ragas: {known}")
    return raga
