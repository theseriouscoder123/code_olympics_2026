"""The stack machine that runs decoded phrases.

Pure and deterministic: input comes in as a string and output goes out as a string, so tests (and
the audio round trip) can compare runs exactly. Every runtime error carries the location of the
phrase that failed.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sargam.decoder import Instruction, Op, phrase_width
from sargam.errors import (
    DivisionByZero,
    InvalidChar,
    RuntimeLimitError,
    SargamRuntimeError,
    StackUnderflow,
)

DEFAULT_MAX_STEPS = 10_000_000
# Python ints are unbounded, so a few repeated MULs could eat all memory; cap the size of any value.
# 14,000 bits is ~4,200 decimal digits: under Python's int-to-str limit, so 'outn' always works.
MAX_VALUE_BITS = 14_000
# Deep enough for honest recursion (e.g. factorial of 1000), shallow enough to stop runaway
# recursion with a clear message rather than exhausting memory.
MAX_CALL_DEPTH = 10_000
MAX_CODE_POINT = 0x10FFFF
SURROGATES = range(0xD800, 0xE000)

# How many values each op needs on the stack before it runs.
# fmt: off
STACK_NEEDS: dict[Op, int] = {
    Op.NOP: 0, Op.PUSH: 0, Op.READ: 0, Op.CALL: 0, Op.RET: 0, Op.FN: 0,
    Op.POP: 1, Op.LOOP: 1, Op.END: 1, Op.DUP: 1, Op.OUTC: 1, Op.OUTN: 1, Op.LOAD: 1,
    Op.ADD: 2, Op.SUB: 2, Op.MUL: 2, Op.DIV: 2, Op.SWAP: 2, Op.OVER: 2, Op.MOD: 2, Op.STORE: 2,
}
# fmt: on


@dataclass
class Machine:
    """State of one run. Kept as a small class so `explain` can step through and show the stack."""

    instructions: list[Instruction]
    input_text: str = ""
    max_steps: int = DEFAULT_MAX_STEPS
    stack: list[int] = field(default_factory=list)
    memory: dict[int, int] = field(default_factory=dict)
    output: list[str] = field(default_factory=list)
    calls: list[int] = field(default_factory=list)  # return addresses
    ip: int = 0
    steps: int = 0
    input_pos: int = 0

    @property
    def halted(self) -> bool:
        return self.ip >= len(self.instructions)

    def run(self) -> str:
        """Run to the end and return everything printed."""
        while not self.halted:
            self.step()
        return "".join(self.output)

    def step(self) -> None:
        """Execute one instruction."""
        instruction = self.instructions[self.ip]
        if self.steps >= self.max_steps:
            raise self._error(
                RuntimeLimitError,
                f"stopped after {self.max_steps:,} steps",
                instruction,
                hint="the program may loop forever; raise the limit with --max-steps",
            )
        self.steps += 1
        if len(self.stack) < STACK_NEEDS[instruction.op]:
            raise self._error(
                StackUnderflow,
                f"'{instruction.op.value}' needs {STACK_NEEDS[instruction.op]} value(s) "
                f"but the stack has {len(self.stack)}",
                instruction,
            )
        self.ip += 1
        self._execute(instruction)

    def _execute(self, ins: Instruction) -> None:
        op, stack = ins.op, self.stack
        if op is Op.NOP:
            pass
        elif op is Op.PUSH:
            stack.append(ins.operand or 0)
        elif op is Op.POP:
            stack.pop()
        elif op in (Op.ADD, Op.SUB, Op.MUL):
            b, a = stack.pop(), stack.pop()
            result = a + b if op is Op.ADD else a - b if op is Op.SUB else a * b
            stack.append(self._checked(result, ins))
        elif op in (Op.DIV, Op.MOD):
            b, a = stack.pop(), stack.pop()
            if b == 0:
                raise self._error(DivisionByZero, f"'{op.value}' by zero", ins)
            stack.append(a // b if op is Op.DIV else a % b)
        elif op is Op.LOOP:
            if stack[-1] == 0:
                self.ip = ins.target + 1  # skip past the matching END
        elif op is Op.END:
            if stack[-1] != 0:
                self.ip = ins.target + 1  # back to the first phrase inside the loop
        elif op is Op.DUP:
            stack.append(stack[-1])
        elif op is Op.SWAP:
            stack[-1], stack[-2] = stack[-2], stack[-1]
        elif op is Op.OVER:
            stack.append(stack[-2])
        elif op is Op.OUTC:
            self.output.append(self._char(stack.pop(), ins))
        elif op is Op.OUTN:
            self.output.append(str(stack.pop()))
        elif op is Op.STORE:
            address, value = stack.pop(), stack.pop()
            self.memory[address] = value
        elif op is Op.LOAD:
            stack.append(self.memory.get(stack.pop(), 0))
        elif op is Op.READ:
            stack.append(self._read_char())
        elif op is Op.FN:
            self.ip = ins.target + 1  # a definition is skipped; only 'call' enters it
        elif op is Op.CALL:
            if len(self.calls) >= MAX_CALL_DEPTH:
                raise self._error(
                    RuntimeLimitError,
                    f"more than {MAX_CALL_DEPTH:,} nested calls",
                    ins,
                    hint="the recursion may never reach its base case",
                )
            self.calls.append(self.ip)
            self.ip = ins.target + 1
        elif op is Op.RET:
            self.ip = self.calls.pop()
        else:  # pragma: no cover - every Op is handled above
            raise AssertionError(f"unhandled op {op}")

    def _read_char(self) -> int:
        if self.input_pos >= len(self.input_text):
            return -1
        self.input_pos += 1
        return ord(self.input_text[self.input_pos - 1])

    def _char(self, value: int, ins: Instruction) -> str:
        if not 0 <= value <= MAX_CODE_POINT or value in SURROGATES:
            raise self._error(
                InvalidChar,
                f"{value} is not a printable character code",
                ins,
                hint="'outc' prints a Unicode code point (e.g. 72 = 'H'); use 'outn' for numbers",
            )
        return chr(value)

    def _checked(self, value: int, ins: Instruction) -> int:
        if value.bit_length() > MAX_VALUE_BITS:
            raise self._error(
                SargamRuntimeError, f"result is larger than {MAX_VALUE_BITS} bits", ins
            )
        return value

    def _error(
        self,
        kind: type[SargamRuntimeError],
        message: str,
        ins: Instruction,
        hint: str | None = None,
    ) -> SargamRuntimeError:
        phrase = ins.phrase
        return kind(
            message, line=phrase.line, col=phrase.col, length=phrase_width(phrase), hint=hint
        )


def run(
    instructions: list[Instruction], input_text: str = "", max_steps: int = DEFAULT_MAX_STEPS
) -> str:
    """Run a decoded program to completion and return everything it printed."""
    return Machine(instructions, input_text=input_text, max_steps=max_steps).run()
