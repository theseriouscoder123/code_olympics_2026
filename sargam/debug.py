"""An interactive debugger: step through a raga phrase by phrase, watching the stack.

`sargam explain --trace` prints a whole run; this lets you stop where you choose. Breakpoints are
source lines, and every stop shows the phrase being sung (with a caret under it in the source),
the instruction it means, and the stack, so the music and the machine are seen side by side.

Commands are read from a stream, not the terminal directly, so a session can be scripted and
tested: `sargam debug prog.sargam < commands.txt`.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TextIO

from sargam.decoder import Instruction
from sargam.errors import SargamRuntimeError
from sargam.vm import DEFAULT_MAX_STEPS, Machine

HELP = """commands (an empty line repeats the last one):
  s, step [N]     run one phrase (or N)
  n, next         run one phrase, stepping over a whole function call
  c, continue     run to the next breakpoint or the end
  b, break LINE   stop before any phrase on source line LINE; 'b' alone lists breakpoints
  d, delete LINE  remove a breakpoint
  p, stack        show the stack (top on the right)
  m, memory       show the memory cells in use
  o, output       show everything printed so far
  l, list         show the source around the current phrase
  w, where        show the function calls in progress
  q, quit         stop debugging"""


class Debugger:
    """One debugging session over a decoded program."""

    def __init__(
        self,
        source: str,
        instructions: list[Instruction],
        input_text: str = "",
        out: TextIO | None = None,
    ) -> None:
        self.lines = source.splitlines()
        self.instructions = instructions
        self.machine = Machine(instructions, input_text=input_text, max_steps=DEFAULT_MAX_STEPS)
        self.breakpoints: set[int] = set()
        self.out = out
        self.finished = False
        self.commands: dict[str, Callable[[str], None]] = {
            "s": self.step,
            "step": self.step,
            "n": self.next,
            "next": self.next,
            "c": self.cont,
            "continue": self.cont,
            "b": self.add_break,
            "break": self.add_break,
            "d": self.delete_break,
            "delete": self.delete_break,
            "p": lambda _: self.say(f"stack: {self.machine.stack}"),
            "stack": lambda _: self.say(f"stack: {self.machine.stack}"),
            "m": self.memory,
            "memory": self.memory,
            "o": lambda _: self.say(f"output so far: {''.join(self.machine.output)!r}"),
            "output": lambda _: self.say(f"output so far: {''.join(self.machine.output)!r}"),
            "l": lambda _: self.listing(),
            "list": lambda _: self.listing(),
            "w": self.where,
            "where": self.where,
            "h": lambda _: self.say(HELP),
            "help": lambda _: self.say(HELP),
        }

    def say(self, text: str) -> None:
        print(text, file=self.out)

    def session(self, commands: TextIO, prompt: bool = False) -> None:
        """Read and obey commands until `quit`, the end of the commands, or the program ends."""
        self.say(f"{len(self.instructions)} phrases; type 'h' for help")
        self.show()
        last = "s"
        while not self.finished:
            if prompt:
                print("(sargam) ", end="", file=self.out, flush=True)
            line = commands.readline()
            if not line:
                break
            words = line.split() or last.split()
            last = " ".join(words)
            name, argument = words[0], " ".join(words[1:])
            if name in ("q", "quit"):
                break
            handler = self.commands.get(name)
            if handler is None:
                self.say(f"unknown command '{name}'; type 'h' for help")
                continue
            handler(argument)

    # --- running -------------------------------------------------------------------------------

    def step(self, argument: str) -> None:
        count = self._number(argument, default=1)
        for _ in range(count or 0):
            if not self._advance():
                return
        self.show()

    def next(self, _: str) -> None:
        depth = len(self.machine.calls)
        if not self._advance():
            return
        while len(self.machine.calls) > depth:
            if self._at_breakpoint() or not self._advance():
                break
        if not self.finished:
            self.show()

    def cont(self, _: str) -> None:
        if not self._advance():
            return
        while not self._at_breakpoint():
            if not self._advance():
                return
        self.say(f"breakpoint, line {self._current().phrase.line}")
        self.show()

    def _advance(self) -> bool:
        """Run one phrase. False (after saying why) once the program has ended or failed."""
        if self.machine.halted:
            return self._end()
        before = len(self.machine.output)
        try:
            self.machine.step()
        except SargamRuntimeError as err:
            self.say(f"runtime error: {err.message}")
            self.finished = True
            return False
        printed = "".join(self.machine.output[before:])
        if printed:
            self.say(f"  printed {printed!r}")
        return True if not self.machine.halted else self._end()

    def _end(self) -> bool:
        self.say(f"program finished after {self.machine.steps} steps")
        self.say(f"output: {''.join(self.machine.output)!r}")
        self.finished = True
        return False

    def _at_breakpoint(self) -> bool:
        return not self.machine.halted and self._current().phrase.line in self.breakpoints

    # --- breakpoints ---------------------------------------------------------------------------

    def add_break(self, argument: str) -> None:
        if not argument:
            listed = ", ".join(map(str, sorted(self.breakpoints))) or "none"
            self.say(f"breakpoints: {listed}")
            return
        line = self._number(argument)
        if line is None:
            return
        if not any(i.phrase.line == line for i in self.instructions):
            self.say(f"line {line} has no phrase to stop at")
            return
        self.breakpoints.add(line)
        self.say(f"breakpoint at line {line}")

    def delete_break(self, argument: str) -> None:
        line = self._number(argument)
        if line is not None:
            self.breakpoints.discard(line)
            self.say(f"no breakpoint at line {line}")

    # --- looking -------------------------------------------------------------------------------

    def show(self) -> None:
        """Where we are: the next phrase to sing, its meaning, and the stack."""
        if self.machine.halted:
            self._end()
            return
        instruction = self._current()
        notes = " ".join(note.text for note in instruction.phrase.notes)
        place = f"{instruction.phrase.line}:{instruction.phrase.col}"
        self.say(f"-> {place:<7} {notes:<20} {instruction!s:<12} stack {self.machine.stack}")

    def listing(self) -> None:
        if self.machine.halted:
            self.say("the program has finished")
            return
        phrase = self._current().phrase
        first = max(1, phrase.line - 2)
        for number in range(first, min(len(self.lines), phrase.line + 2) + 1):
            marker = "->" if number == phrase.line else "  "
            self.say(f"{marker} {number:>4} | {self.lines[number - 1]}")
            if number == phrase.line:
                last = phrase.notes[-1]
                width = last.col + len(last.text) - phrase.col
                self.say(f"        | {' ' * (phrase.col - 1)}{'^' * width}")

    def memory(self, _: str) -> None:
        cells = self.machine.memory
        if not cells:
            self.say("memory: empty")
            return
        self.say("memory: " + ", ".join(f"[{key}]={cells[key]}" for key in sorted(cells)))

    def where(self, _: str) -> None:
        if not self.machine.calls:
            self.say("in the main program")
            return
        for address in reversed(self.machine.calls):
            caller = self.instructions[address - 1]
            self.say(f"  called by {caller} at line {caller.phrase.line}")

    # --- helpers -------------------------------------------------------------------------------

    def _current(self) -> Instruction:
        return self.instructions[self.machine.ip]

    def _number(self, argument: str, default: int | None = None) -> int | None:
        if not argument and default is not None:
            return default
        try:
            value = int(argument)
        except ValueError:
            self.say(f"expected a number, not '{argument}'")
            return None
        if value < 1:
            self.say("expected a positive number")
            return None
        return value
