"""Test helpers: build note text from scale positions, so tests don't hard-code a raga's
spelling."""

from pathlib import Path

import pytest

from sargam.ragas import get_raga, note_token

EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "examples"


def example_files(slow_above: int) -> list:
    """Every example program; those longer than `slow_above` phrases are marked slow.

    Long examples (minutes of music) then run with the slow tests and `make roundtrip`, which keeps
    `make test` quick without ever leaving an example untested.
    """

    def phrases(path: Path) -> int:
        return path.read_text(encoding="utf-8").split("---\n", 1)[1].count("\n")

    return [
        pytest.param(path, marks=pytest.mark.slow) if phrases(path) > slow_above else path
        for path in sorted(EXAMPLES_DIR.glob("*.sargam"))
    ]


def tokens_at(raga_name: str, positions: list[int]) -> str:
    raga = get_raga(raga_name)
    return " ".join(note_token(*raga.note_at(p)) for p in positions)


def legal(raga_name: str, positions: list[int]) -> bool:
    """Does every move land on a note the raga uses in that direction? (Asymmetric ragas.)"""
    raga = get_raga(raga_name)
    return all(
        raga.allows_move(raga.note_at(a)[0], raga.note_at(b)[0], b - a)
        for a, b in zip(positions, positions[1:])
    )


def phrase_for_steps(raga_name: str, start: int, moves: list[int]) -> str:
    """Notes with the given steps, starting at `start` or the nearest start that is legal."""
    for candidate in sorted(range(start - 8, start + 9), key=lambda s: (abs(s - start), s)):
        positions = [candidate]
        for move in moves:
            positions.append(positions[-1] + move)
        if legal(raga_name, positions):
            return tokens_at(raga_name, positions)
    raise AssertionError(f"no legal start for {moves} in {raga_name}")


def source(raga_name: str, body: str) -> str:
    return f"raag {raga_name}\n---\n{body}\n"


def assemble(raga_name: str, ops: list) -> str:
    """Tiny test-only assembler: each item is an op name, or ("push", n). Starts every phrase on
    S."""
    from sargam.decoder import OP_TO_STEPS, Op
    from sargam.ragas import DIGIT_BASE

    phrases = []
    for item in ops:
        if isinstance(item, tuple):
            _, value = item
            digits = []
            while value:
                value, digit = divmod(value, DIGIT_BASE)
                digits.insert(0, digit)
            phrases.append(_push_phrase(raga_name, digits))
        else:
            phrases.append(phrase_for_steps(raga_name, 0, list(OP_TO_STEPS[Op(item)])))
    return source(raga_name, "\n".join(p + " ," for p in phrases))


def _push_phrase(raga_name: str, digits: list[int]) -> str:
    """The push prefix (+1) then each digit in the octave nearest the previous note, legally."""
    size = get_raga(raga_name).size
    for start in sorted(range(-size, size), key=abs):
        positions = [start, start + 1]
        for digit in digits:
            options = [digit + size * octave for octave in (-1, 0, 1)]
            options = [p for p in options if abs(p - positions[-1]) <= 4]
            options = [p for p in options if legal(raga_name, [positions[-1], p])]
            if not options:
                break
            positions.append(min(options, key=lambda p: abs(p - positions[-1])))
        else:
            if legal(raga_name, positions[:2]):
                return tokens_at(raga_name, positions)
    raise AssertionError(f"digits {digits} cannot be sung in {raga_name}")
