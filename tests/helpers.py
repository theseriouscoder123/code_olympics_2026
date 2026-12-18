"""Test helpers: build note text from scale positions, so tests don't hard-code a raga's
spelling."""

from sargam.ragas import get_raga, note_token


def tokens_at(raga_name: str, positions: list[int]) -> str:
    raga = get_raga(raga_name)
    return " ".join(note_token(*raga.note_at(p)) for p in positions)


def phrase_for_steps(raga_name: str, start: int, moves: list[int]) -> str:
    positions = [start]
    for move in moves:
        positions.append(positions[-1] + move)
    return tokens_at(raga_name, positions)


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
            phrases.append(tokens_at(raga_name, [0, 1] + digits))
        else:
            phrases.append(phrase_for_steps(raga_name, 0, list(OP_TO_STEPS[Op(item)])))
    return source(raga_name, "\n".join(p + " ," for p in phrases))
