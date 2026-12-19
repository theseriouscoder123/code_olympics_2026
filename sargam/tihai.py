"""The tihai: a checksum performed three times at the end of a program, so damage can be heard.

In Hindustani music a *tihai* is a phrase played three times to close a piece. Here it carries a
seal: a marker and a CRC-16 of every note before it. `sargam seal` appends one. `sargam listen`
checks it: a recording damaged in transit (a note misheard, a phrase lost) no longer matches its
seal, and is reported instead of being run as a different program.

The seal is written three times, and read by majority, so a fault inside one copy of the tihai
itself is still recovered.

As code, a tihai block is a few `push` phrases after the program's last instruction. They leave
numbers on the stack as the program ends, which changes nothing it does.
"""

from __future__ import annotations

import binascii
from dataclasses import dataclass

from sargam.assembler import AsmInstruction, _Composer
from sargam.decoder import Op, decode_phrase
from sargam.errors import SargamError
from sargam.formatter import NoteSpec, canonical, render
from sargam.grammar import check_phrase
from sargam.lexer import Phrase, Program, parse
from sargam.ragas import Raga
from sargam.vm import Machine

SEAL_MARK = 0x7A1  # high bits of every seal, so an ordinary program is not mistaken for one
MAX_BLOCK = 3  # phrases per copy: one push, or two pushes and an add where the raga needs it


@dataclass(frozen=True)
class Seal:
    """What the tihai at the end of a program says, and whether the notes before it agree."""

    body_lines: int  # phrases before the tihai
    expected: int  # checksum the tihai carries (by majority)
    actual: int  # checksum of the phrases actually there
    copies_agreeing: int  # 3 when the tihai is intact, 2 when one copy was damaged

    @property
    def intact(self) -> bool:
        return self.expected == self.actual

    def describe(self) -> str:
        if not self.intact:
            return (
                f"tihai: the seal says {self.expected:04x}, the notes give {self.actual:04x}: "
                "the program was changed or damaged after it was sealed"
            )
        repaired = "" if self.copies_agreeing == 3 else " (one copy of the tihai was damaged)"
        return f"tihai: checksum {self.actual:04x} matches; the program is intact{repaired}"


def checksum(program: Program, phrases: int | None = None) -> int:
    """CRC-16 of the canonical text of the raga and the first `phrases` phrases."""
    body = program.phrases[:phrases]
    notes = [[(note.pc, note.octave) for note in phrase.notes] for phrase in body]
    text = render(program.header.raga.name, "C4", 1.0, notes)  # tonic and tempo are not the program
    return binascii.crc_hqx(text.encode("utf-8"), 0)


def seal(text: str) -> str:
    """The program, canonical, with a tihai appended."""
    program = parse(text)
    if read_seal(program) is not None:
        raise SargamError("this program already ends with a tihai", hint="it is sealed already")
    value = SEAL_MARK << 16 | checksum(program)
    block = _push_phrases(value, program)
    header = program.header
    phrases = [[(note.pc, note.octave) for note in phrase.notes] for phrase in program.phrases]
    taal = header.taal.name if header.taal else None
    return render(header.raga.name, header.sa, header.tempo, phrases + block * 3, taal)


def _push_phrases(value: int, program: Program) -> list[list[NoteSpec]]:
    composer = _Composer(program.header.raga)
    instruction = AsmInstruction(Op.PUSH, value)
    return [composer.phrase(part) for part in composer.singable(instruction)]


def read_seal(program: Program) -> Seal | None:
    """The tihai at the end of `program`, or None if it has none.

    Tries each block size: the last 3 x size phrases, read as three copies of a block that pushes
    one sealed value. Two copies that agree are enough.
    """
    for size in range(1, MAX_BLOCK + 1):
        if 3 * size > len(program.phrases):
            break
        tail = program.phrases[len(program.phrases) - 3 * size :]
        raga = program.header.raga
        values = [_sealed_value(tail[i * size : (i + 1) * size], raga) for i in range(3)]
        for value in values:
            if value is not None and values.count(value) >= 2:
                body = len(program.phrases) - 3 * size
                return Seal(body, value & 0xFFFF, checksum(program, body), values.count(value))
    return None


def _sealed_value(phrases: list[Phrase], raga: Raga) -> int | None:
    """The value a block of phrases leaves on an empty stack, if it is a seal; else None."""
    problems: list[SargamError] = []
    if not all(check_phrase(phrase, raga, problems) for phrase in phrases):
        return None  # a damaged copy: possibly not even grammatical
    try:
        instructions = [decode_phrase(phrase, raga) for phrase in phrases]
    except SargamError:
        return None
    if any(ins.op not in (Op.PUSH, Op.ADD, Op.NOP) for ins in instructions):
        return None
    machine = Machine(instructions)
    try:
        machine.run()
    except SargamError:
        return None
    if len(machine.stack) != 1 or machine.stack[0] >> 16 != SEAL_MARK:
        return None
    return machine.stack[0]


def unsealed(text: str) -> str:
    """The canonical program without its tihai (unchanged if it has none)."""
    program = parse(text)
    found = read_seal(program)
    if found is None:
        return canonical(program)
    lines = canonical(program).split("\n")
    return "\n".join(lines[: lines.index("---") + 1 + found.body_lines]) + "\n"
