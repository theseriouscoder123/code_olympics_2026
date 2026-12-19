"""Annotated listings: how notes become instructions, and what the machine does with them.

Sargam is unreadable until you see the mapping once. `listing` shows every phrase with its steps and
the instruction they spell; `trace` runs the program and shows the stack after each step.
"""

from __future__ import annotations

from sargam.decoder import Instruction, Op, steps
from sargam.errors import SargamRuntimeError
from sargam.lexer import Program
from sargam.ragas import DIGIT_BASE, Raga
from sargam.vm import DEFAULT_MAX_STEPS, Machine

STACK_SHOWN = 8  # trace shows only the top of deep stacks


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
