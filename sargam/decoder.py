"""Phrases -> instructions: meaning lives in the movement between notes.

The opcode comes from the first step (in scale degrees) of a phrase; if the first two notes are the
same, from the second step; if the first three are the same (a sustained note), from the third.
Because steps are counted along the raga's own scale, the same melody shape means the same
instruction in every raga and every key. See SPEC section 6.2 for the table.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from sargam import grammar
from sargam.errors import DecodeError, SargamError, report
from sargam.lexer import Note, Phrase, Program, parse
from sargam.ragas import DIGIT_BASE, SWARA_TOKENS, Raga


class Op(Enum):
    NOP = "nop"
    PUSH = "push"
    POP = "pop"
    ADD = "add"
    SUB = "sub"
    MUL = "mul"
    DIV = "div"
    LOOP = "loop"
    END = "end"
    DUP = "dup"
    SWAP = "swap"
    OVER = "over"
    MOD = "mod"
    OUTC = "outc"
    OUTN = "outn"
    STORE = "store"
    LOAD = "load"
    READ = "read"
    CALL = "call"
    RET = "ret"
    FN = "fn"


# fmt: off
# First step (s1 != 0) -> op. PUSH (+1) also takes digit notes after its two head notes.
STEP_OPS: dict[int, Op] = {
    +1: Op.PUSH, -1: Op.POP, +2: Op.ADD, -2: Op.SUB,
    +3: Op.MUL, -3: Op.DIV, +4: Op.LOOP, -4: Op.END,
}
# Repeated first note (s1 == 0): second step -> op.
REPEAT_OPS: dict[int, Op] = {
    +1: Op.DUP, -1: Op.SWAP, +2: Op.OVER, -2: Op.MOD,
    +3: Op.OUTC, -3: Op.OUTN, +4: Op.STORE, -4: Op.LOAD, 0: Op.READ,
}
# Sustained first note (s1 == s2 == 0): third step -> op. Three notes alone are READ.
# Functions: `fn n` ... `ret` defines function n (skipped when reached), `call n` runs it.
SUSTAIN_OPS: dict[int, Op] = {+1: Op.CALL, -1: Op.RET, +2: Op.FN}
# fmt: on
OP_TO_STEPS: dict[Op, tuple[int, ...]] = {
    **{op: (step,) for step, op in STEP_OPS.items()},
    **{op: (0, step) for step, op in REPEAT_OPS.items()},
    **{op: (0, 0, step) for step, op in SUSTAIN_OPS.items()},
    Op.NOP: (),
}
# Ops whose operand is written as base-5 digit notes after their head.
OPERAND_OPS = {Op.PUSH, Op.CALL, Op.FN}
# Ops that run a function or are part of one; the rest are plain stack operations.
FUNCTION_OPS = {Op.CALL, Op.RET, Op.FN}


@dataclass(frozen=True)
class Instruction:
    """One decoded phrase. `target` is the index of the matching LOOP/END, filled in by bracket
    matching."""

    op: Op
    phrase: Phrase
    operand: int | None = None
    target: int | None = None

    def __str__(self) -> str:
        return self.op.value if self.operand is None else f"{self.op.value} {self.operand}"


def decode(program: Program, errors: list[SargamError] | None = None) -> list[Instruction]:
    """Grammar-check, decode every phrase and match loops. Raises BesurError or DecodeError.

    With an `errors` list, every problem is recorded instead (see `diagnose`); phrases that fail are
    skipped, so the result is only for reporting, never for running.
    """
    broken = grammar.check(program, errors)
    raga = program.header.raga
    instructions = []
    for index, phrase in enumerate(program.phrases):
        if index in broken:
            continue
        try:
            instructions.append(decode_phrase(phrase, raga))
        except DecodeError as err:
            report(err, errors)
    return link(instructions, errors)


def diagnose(text: str, limit: int = 50) -> list[SargamError]:
    """Every problem in a program (up to `limit`), sorted by position, for `sargam check`.

    Once the notes, grammar and structure are clean, static stack analysis adds stack errors and
    warnings (see `analysis`).
    """
    from sargam.analysis import analyze  # analysis builds on this module

    from sargam.taal import sam_warning

    errors: list[SargamError] = []
    try:
        program = parse(text, errors)
        instructions = decode(program, errors)
    except SargamError as err:  # header problems stop everything
        errors.append(err)
    else:
        if not errors:
            errors.extend(analyze(instructions))
            landing = sam_warning(program)
            if landing is not None:
                errors.append(landing)
    errors.sort(key=lambda err: (err.line or 0, err.col or 0))
    return errors[:limit]


def steps(phrase: Phrase, raga: Raga) -> list[int]:
    """Movement between consecutive notes, in degrees of the raga's own scale (key-independent)."""
    positions = [raga.position(note.pc, note.octave) for note in phrase.notes]
    return [b - a for a, b in zip(positions, positions[1:])]


def decode_phrase(phrase: Phrase, raga: Raga) -> Instruction:
    """The instruction one phrase spells. The phrase must already be grammatical."""
    notes = phrase.notes
    if len(notes) == 1:
        return Instruction(Op.NOP, phrase)
    moves = steps(phrase, raga)
    if moves[0] != 0:
        op = _lookup(STEP_OPS, moves[0], notes[1])
        if op is Op.PUSH:
            return Instruction(op, phrase, operand=_digits_value(notes[2:], raga))
        _expect_length(phrase, op, 2)
        return Instruction(op, phrase)
    if len(notes) == 2:
        raise DecodeError(
            f"'{notes[0].text} {notes[1].text}' is incomplete",
            line=notes[1].line,
            col=notes[1].col,
            length=len(notes[1].text),
            hint="a repeated first note needs a third note to choose the instruction "
            "(e.g. 'S S R' = dup)",
        )
    op = _lookup(REPEAT_OPS, moves[1], notes[2])
    if op is not Op.READ or len(notes) == 3:
        _expect_length(phrase, op, 3)
        return Instruction(op, phrase)
    op = _lookup(SUSTAIN_OPS, moves[2], notes[3])
    if op in OPERAND_OPS:
        return Instruction(op, phrase, operand=_digits_value(notes[4:], raga))
    _expect_length(phrase, op, 4)
    return Instruction(op, phrase)


def _lookup(table: dict[int, Op], step: int, note: Note) -> Op:
    # Grammar limits leaps to 4, so a miss means decode() was bypassed; still fail cleanly.
    if step not in table:
        raise DecodeError(
            f"step of {step:+d} degrees has no instruction here",
            line=note.line,
            col=note.col,
            length=len(note.text),
            hint="after a sustained note (three the same), step +1 = call, -1 = ret, +2 = fn",
        )
    return table[step]


def _expect_length(phrase: Phrase, op: Op, length: int) -> None:
    if len(phrase.notes) == length:
        return
    extra = phrase.notes[length]
    leftover = " ".join(note.text for note in phrase.notes[length:])
    raise DecodeError(
        f"'{op.value}' takes no operand",
        line=extra.line,
        col=extra.col,
        length=len(extra.text),
        hint=f"remove '{leftover}' or end the phrase with ',' before it",
    )


def _digits_value(digits: tuple[Note, ...], raga: Raga) -> int:
    """Base-5 number, most significant digit first; a note's digit is its scale index (octave
    ignored)."""
    value = 0
    for note in digits:
        digit = raga.index_of(note.pc)
        if digit >= DIGIT_BASE:
            allowed = " ".join(SWARA_TOKENS[pc] for pc in raga.scale[:DIGIT_BASE])
            raise DecodeError(
                f"'{note.text}' is not a digit in {raga.title}",
                line=note.line,
                col=note.col,
                length=len(note.text),
                hint=f"digits are the first five notes {allowed} (0-4)",
            )
        value = value * DIGIT_BASE + digit
    return value


def link(
    instructions: list[Instruction], errors: list[SargamError] | None = None
) -> list[Instruction]:
    """Resolve every jump up front so the VM moves in one step, and reject broken structure.

    LOOP/END and FN/RET are paired (a loop may not cross a function's edge; functions do not nest),
    and each CALL points at its FN. Functions may be called before they are defined.
    """
    linked = list(instructions)
    open_loops: list[int] = []
    function: int | None = None  # index of the FN whose body we are in
    functions: dict[int, int] = {}  # label -> FN index
    for index, ins in enumerate(instructions):
        if ins.op is Op.LOOP:
            open_loops.append(index)
        elif ins.op is Op.END:
            if not open_loops or (function is not None and open_loops[-1] < function):
                report(_bracket_error("'end' without a matching 'loop'", ins), errors)
                continue
            start = open_loops.pop()
            linked[start] = _with_target(linked[start], index)
            linked[index] = _with_target(ins, start)
        elif ins.op is Op.FN:
            if function is not None:
                report(
                    _function_error("functions cannot be defined inside a function", ins), errors
                )
                continue
            if ins.operand in functions:
                report(_function_error(f"function {ins.operand} is defined twice", ins), errors)
            functions.setdefault(ins.operand or 0, index)
            function = index
        elif ins.op is Op.RET:
            if function is None:
                report(_function_error("'ret' outside a function", ins), errors)
                continue
            while open_loops and open_loops[-1] > function:
                report(
                    _bracket_error(
                        "'loop' is not closed before 'ret'", instructions[open_loops.pop()]
                    ),
                    errors,
                )
            linked[function] = _with_target(linked[function], index)
            linked[index] = _with_target(ins, function)
            function = None
    for start in open_loops:
        report(_bracket_error("'loop' is never closed", instructions[start]), errors)
    if function is not None:
        report(
            _function_error("function is never closed with 'ret'", instructions[function]), errors
        )
    for index, ins in enumerate(instructions):
        if ins.op is Op.CALL:
            if ins.operand in functions:
                linked[index] = _with_target(ins, functions[ins.operand])
            else:
                known = ", ".join(map(str, sorted(functions))) or "none"
                report(
                    _function_error(
                        f"there is no function {ins.operand}", ins, f"defined: {known}"
                    ),
                    errors,
                )
    return linked


def _function_error(message: str, instruction: Instruction, hint: str | None = None) -> DecodeError:
    phrase = instruction.phrase
    return DecodeError(
        message,
        line=phrase.line,
        col=phrase.col,
        length=phrase_width(phrase),
        hint=hint or "a function is 'fn n' (a sustained note, then +2) ... 'ret' (then -1)",
    )


def _with_target(instruction: Instruction, target: int) -> Instruction:
    return Instruction(instruction.op, instruction.phrase, instruction.operand, target)


def _bracket_error(message: str, instruction: Instruction) -> DecodeError:
    phrase = instruction.phrase
    return DecodeError(
        message,
        line=phrase.line,
        col=phrase.col,
        length=phrase_width(phrase),
        hint="every loop phrase (+4 step) needs a later end phrase (-4 step)",
    )


def phrase_width(phrase: Phrase) -> int:
    """Characters covered by a phrase on its first line, so carets can underline all of it."""
    same_line = [note for note in phrase.notes if note.line == phrase.line]
    last = same_line[-1]
    return last.col + len(last.text) - phrase.col
