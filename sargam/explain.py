"""Annotated listings: how notes become instructions, and what the machine does with them.

Sargam is unreadable until you see the mapping once. `listing` shows every phrase with its steps and
the instruction they spell; `trace` runs the program and shows the stack after each step.
`walkthrough` gives the same facts as data, for the website's visual explainer, which draws each
phrase as a card and steps through the run.
"""

from __future__ import annotations

from dataclasses import dataclass

from sargam.decoder import Instruction, Op, steps
from sargam.errors import SargamRuntimeError
from sargam.lexer import Program
from sargam.ragas import DIGIT_BASE, Raga
from sargam.vm import DEFAULT_MAX_STEPS, Machine

STACK_SHOWN = 8  # trace shows only the top of deep stacks
WALK_STEPS = 5_000  # the visual explainer replays at most this many steps

# What each instruction is for, in families; the score and the explainer colour by family.
KINDS: dict[str, set[Op]] = {
    "stack": {Op.PUSH, Op.POP, Op.DUP, Op.SWAP, Op.OVER},
    "arithmetic": {Op.ADD, Op.SUB, Op.MUL, Op.DIV, Op.MOD},
    "control": {Op.LOOP, Op.END, Op.FN, Op.CALL, Op.RET},
    "memory": {Op.STORE, Op.LOAD},
    "input/output": {Op.OUTC, Op.OUTN, Op.READ},
    "rest (nop)": {Op.NOP},
}

PLAIN: dict[Op, str] = {
    Op.POP: "throws away the top value",
    Op.ADD: "adds the top two values",
    Op.SUB: "subtracts the top value from the one below it",
    Op.MUL: "multiplies the top two values",
    Op.DIV: "divides the second value by the top one, rounding down",
    Op.MOD: "the remainder of dividing the second value by the top one",
    Op.LOOP: "starts a loop: if the top is 0, skips to its end",
    Op.END: "ends the loop: if the top is not 0, goes back to its start",
    Op.DUP: "copies the top value",
    Op.SWAP: "swaps the top two values",
    Op.OVER: "copies the second value onto the top",
    Op.OUTC: "prints the top value as a character",
    Op.OUTN: "prints the top value as a number",
    Op.STORE: "stores the second value at the address on top",
    Op.LOAD: "replaces the address on top with the value stored there",
    Op.READ: "reads one character of input (-1 at the end)",
    Op.RET: "returns from the function",
    Op.NOP: "a single note: a rest, does nothing",
}


@dataclass(frozen=True)
class Card:
    """One phrase as the explainer draws it."""

    line: int
    col: int
    notes: list[str]
    moves: list[int]
    instruction: str
    kind: str
    meaning: str
    depth: int  # how many loops and functions it sits inside


@dataclass(frozen=True)
class Moment:
    """The machine just after one executed step: which card ran, the stack, and what it printed."""

    card: int
    stack: list[int]  # the top STACK_SHOWN values
    height: int  # the whole stack's size
    printed: str


@dataclass(frozen=True)
class Walkthrough:
    """Everything the explainer shows: the cards, and the run replayed one step at a time."""

    title: str
    cards: list[Card]
    moments: list[Moment]
    stopped: str  # why the replay ended early ('' if the program finished)


def walkthrough(
    program: Program, instructions: list[Instruction], input_text: str = ""
) -> Walkthrough:
    """Cards for every phrase, then the first WALK_STEPS steps of the run."""
    raga = program.header.raga
    cards, depth = [], 0
    for instruction in instructions:
        if instruction.op in (Op.END, Op.RET):
            depth -= 1
        phrase = instruction.phrase
        cards.append(
            Card(
                line=phrase.line,
                col=phrase.col,
                notes=[note.text for note in phrase.notes],
                moves=steps(phrase, raga),
                instruction=str(instruction),
                kind=next(kind for kind, ops in KINDS.items() if instruction.op in ops),
                meaning=plain(instruction, raga),
                depth=depth,
            )
        )
        if instruction.op in (Op.LOOP, Op.FN):
            depth += 1
    moments, stopped = _replay(instructions, input_text)
    title = f"{raga.title} ({raga.tokens()}), {len(instructions)} phrases"
    return Walkthrough(title, cards, moments, stopped)


def plain(instruction: Instruction, raga: Raga) -> str:
    """What one instruction does, in a sentence a newcomer can read."""
    if instruction.op is Op.PUSH:
        value = instruction.operand or 0
        digits = [str(raga.index_of(note.pc)) for note in instruction.phrase.notes[2:]]
        spelled = f" (digits {' '.join(digits)} in base {DIGIT_BASE})" if digits else ""
        letter = f": the letter {chr(value)!r}" if 32 <= value < 127 else ""
        return f"puts {value} on the stack{spelled}{letter}"
    if instruction.op is Op.FN:
        return f"defines function {instruction.operand}, skipped until something calls it"
    if instruction.op is Op.CALL:
        return f"runs function {instruction.operand}, then comes back here"
    return PLAIN[instruction.op]


def _replay(instructions: list[Instruction], input_text: str) -> tuple[list[Moment], str]:
    machine = Machine(instructions, input_text=input_text, max_steps=DEFAULT_MAX_STEPS)
    moments = []
    while not machine.halted and machine.steps < WALK_STEPS:
        card = machine.ip
        printed = len(machine.output)
        try:
            machine.step()
        except SargamRuntimeError as err:
            return moments, f"stopped: {err.message}"
        out = "".join(machine.output[printed:])
        moments.append(Moment(card, machine.stack[-STACK_SHOWN:], len(machine.stack), out))
    if not machine.halted:
        return moments, f"showing the first {WALK_STEPS:,} steps"
    return moments, ""


def listing(program: Program, instructions: list[Instruction]) -> str:
    """One row per phrase: position, notes, steps, instruction and a short note on what it means."""
    raga = program.header.raga
    rows = [("where", "notes", "steps", "instruction", "")]
    depth = 0
    for instruction in instructions:
        phrase = instruction.phrase
        if instruction.op in (Op.END, Op.RET):
            depth -= 1
        moves = " ".join(f"{move:+d}" if move else "0" for move in steps(phrase, raga))
        text = "  " * depth + str(instruction)
        notes = " ".join(note.text for note in phrase.notes)
        rows.append(
            (f"{phrase.line}:{phrase.col}", notes, moves, text, _comment(instruction, raga))
        )
        if instruction.op in (Op.LOOP, Op.FN):
            depth += 1
    title = f"{raga.title} ({raga.tokens()}), {len(instructions)} phrases"
    return title + "\n\n" + _table(rows)


def _comment(instruction: Instruction, raga: Raga) -> str:
    if instruction.op is Op.PUSH:
        digits = [str(raga.index_of(note.pc)) for note in instruction.phrase.notes[2:]]
        note = f"base-{DIGIT_BASE} digits {' '.join(digits)}" if digits else "no digits = 0"
        value = instruction.operand or 0
        if 32 <= value < 127:
            note += f", {chr(value)!r}"
        return f"# {note}"
    if instruction.op is Op.LOOP:
        return "# while top != 0"
    if instruction.op is Op.FN:
        return f"# function {instruction.operand} (skipped until called)"
    if instruction.op is Op.CALL:
        return f"# run function {instruction.operand}, then come back"
    if instruction.op is Op.NOP:
        return "# a single note: a rest for the machine"
    return ""


def trace(instructions: list[Instruction], input_text: str = "", limit: int = 200) -> str:
    """Run the program and show each executed step with the stack after it (top on the right)."""
    machine = Machine(instructions, input_text=input_text, max_steps=DEFAULT_MAX_STEPS)
    rows = [("step", "where", "instruction", "stack after", "output")]
    error = None
    while not machine.halted and machine.steps < limit:
        instruction = instructions[machine.ip]
        printed = len(machine.output)
        try:
            machine.step()
        except SargamRuntimeError as err:
            error = err
            break
        out = "".join(machine.output[printed:])
        rows.append(
            (
                str(machine.steps),
                f"{instruction.phrase.line}:{instruction.phrase.col}",
                str(instruction),
                _stack(machine.stack),
                repr(out) if out else "",
            )
        )
    text = _table(rows)
    if error is not None:
        text += f"\n\nstopped: {error}"
    elif not machine.halted:
        text += f"\n\n... stopped after {limit} steps (use --steps to see more)"
    return text


def _stack(stack: list[int]) -> str:
    shown = " ".join(map(str, stack[-STACK_SHOWN:]))
    return f"... {shown}" if len(stack) > STACK_SHOWN else f"[{shown}]"


def _table(rows: list[tuple[str, ...]]) -> str:
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    lines = [
        "  ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip() for row in rows
    ]
    lines.insert(1, "  ".join("-" * width for width in widths).rstrip())
    return "\n".join(lines)
