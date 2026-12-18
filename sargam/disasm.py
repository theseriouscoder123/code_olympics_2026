"""Sargam -> readable assembly, and re-composing a program into a different raga.

Disassembly is the inverse of composing: it forgets which notes were chosen and keeps only what they
mean. That makes two things possible: reading an unfamiliar .sargam file as code (`sargam disasm`), and
moving a program from one raga to another (`sargam convert`), where the composer picks fresh notes.
"""

from __future__ import annotations

from sargam.assembler import AsmInstruction, compose
from sargam.decoder import Instruction, Op
from sargam.formatter import render
from sargam.ragas import Raga

PRINTABLE_ESCAPES = {"\n": "\\n", "\t": "\\t", "\\": "\\\\", '"': '\\"'}


def to_asm(instructions: list[Instruction]) -> list[AsmInstruction]:
    """Keep the meaning, drop the notes. A final `nop` (the composer's cadence on Sa) is dropped."""
    asm = [AsmInstruction(i.op, i.operand, i.phrase.line, i.phrase.col) for i in instructions]
    if asm and asm[-1].op is Op.NOP:
        asm.pop()
    return asm


def disassemble(instructions: list[Instruction]) -> str:
    """Readable .sasm: one instruction per line, loops indented, printed strings folded into `print`."""
    asm = to_asm(instructions)
    lines: list[str] = []
    depth, i = 0, 0
    while i < len(asm):
        text_run = _printable_run(asm, i)
        if text_run:
            lines.append("  " * depth + f'print "{_escape(text_run)}"')
            i += 2 * len(text_run)
            continue
        ins = asm[i]
        if ins.op is Op.END:
            depth -= 1
        mnemonic = ins.op.value if ins.operand is None else f"{ins.op.value} {ins.operand}"
        lines.append("  " * depth + mnemonic)
        if ins.op is Op.LOOP:
            depth += 1
        i += 1
    return "\n".join(lines) + "\n" if lines else ""


def _printable_run(asm: list[AsmInstruction], start: int) -> str:
    """Characters printed by consecutive `push c, outc` pairs starting at `start` ("" if none)."""
    chars = []
    i = start
    while i + 1 < len(asm) and asm[i].op is Op.PUSH and asm[i + 1].op is Op.OUTC:
        char = chr(asm[i].operand or 0) if (asm[i].operand or 0) < 0x110000 else ""
        if not char or not (char.isprintable() or char in PRINTABLE_ESCAPES):
            break
        chars.append(char)
        i += 2
    return "".join(chars)


def _escape(text: str) -> str:
    return "".join(PRINTABLE_ESCAPES.get(char, char) for char in text)


def convert(instructions: list[Instruction], raga: Raga, sa: str, tempo: float) -> str:
    """Re-compose a decoded program into `raga`: same instructions, new melody."""
    return render(raga.name, sa, tempo, compose(to_asm(instructions), raga))
