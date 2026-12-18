"""Brainfuck -> Sargam: the Turing-completeness proof.

Brainfuck is Turing complete, so if every Brainfuck program can be translated into Sargam and behave
the same, Sargam is Turing complete too: any computation can be written as a raga.

The translation goes through the assembler, so a Brainfuck program composes into any raga:

* The data pointer lives on the stack, permanently, as its only value between commands. Tape cells
  live in memory at the pointer's address, so the tape is unbounded in both directions.
* Cells are 8-bit and wrap (255 + 1 = 0), as in the most common Brainfuck dialect.
* ',' stores 0 at end of input.
* Runs of the same command collapse ('+++' -> add 3), which keeps the music much shorter.

Command expansions (stack shown as [pointer, ...]):

    >  n    push n add                                  move right n cells
    <  n    push n sub                                  move left n cells
    +  n    dup load push n add push 256 mod over store
    -  n    dup load push n sub push 256 mod over store
    .       dup load outc
    ,       read dup push -1 eq add over store          end of input (-1) becomes 0
    [       dup load loop pop
    ]       dup load end pop

'[' peeks at the cell: if it is 0, `loop` jumps past the matching `end`, landing on the `pop` that
removes the peeked value. Otherwise it pops and runs the body; ']' peeks again and jumps back while
the cell is non-zero. Either way exactly the pointer is left on the stack.
"""

from __future__ import annotations

from dataclasses import dataclass

from sargam.errors import TranslationError

COMMANDS = set("><+-.,[]")
REPEATABLE = set("><+-")
CELL_SIZE = 256


@dataclass(frozen=True)
class BfCommand:
    """One Brainfuck command with a repeat count and where it starts in the source."""

    char: str
    count: int
    line: int
    col: int


def parse_bf(text: str) -> list[BfCommand]:
    """Read Brainfuck source: every non-command character is a comment. Checks bracket balance."""
    commands: list[BfCommand] = []
    open_brackets: list[BfCommand] = []
    line, col = 1, 0
    for char in text.replace("\r\n", "\n"):
        col += 1
        if char == "\n":
            line, col = line + 1, 0
            continue
        if char not in COMMANDS:
            continue
        previous = commands[-1] if commands else None
        if char in REPEATABLE and previous is not None and previous.char == char:
            commands[-1] = BfCommand(char, previous.count + 1, previous.line, previous.col)
            continue
        command = BfCommand(char, 1, line, col)
        commands.append(command)
        if char == "[":
            open_brackets.append(command)
        elif char == "]":
            if not open_brackets:
                raise TranslationError(
                    "']' without a matching '['", line=line, col=col, hint="remove it or add a '['"
                )
            open_brackets.pop()
    if open_brackets:
        bracket = open_brackets[-1]
        raise TranslationError(
            "'[' is never closed", line=bracket.line, col=bracket.col, hint="add a matching ']'"
        )
    return commands


def bf_to_sasm(text: str) -> str:
    """Translate Brainfuck source into .sasm text (one commented line per Brainfuck command)."""
    lines = ["# translated from Brainfuck by 'sargam bf'", "push 0                # data pointer"]
    depth = 0
    for command in parse_bf(text):
        if command.char == "]":
            depth -= 1
        code = _expand(command)
        shown = command.char * min(command.count, 8) + ("..." if command.count > 8 else "")
        lines.append(f"{'  ' * depth}{code:<44} # {shown}")
        if command.char == "[":
            depth += 1
    lines.append("pop")
    return "\n".join(lines) + "\n"


def _expand(command: BfCommand) -> str:
    n = command.count
    if command.char == ">":
        return f"push {n} add"
    if command.char == "<":
        return f"push {n} sub"
    if command.char == "+":
        return f"dup load push {n % CELL_SIZE} add push {CELL_SIZE} mod over store"
    if command.char == "-":
        return f"dup load push {n % CELL_SIZE} sub push {CELL_SIZE} mod over store"
    if command.char == ".":
        return "dup load outc"
    if command.char == ",":
        return "read dup push -1 eq add over store"
    if command.char == "[":
        return "dup load loop pop"
    return "dup load end pop"  # "]"
