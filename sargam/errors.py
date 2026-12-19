"""Error types for every stage of Sargam.

Every problem a user can cause (bad notation, a besur note, a runtime fault, a broken WAV) is raised
as a subclass of SargamError. The CLI catches only SargamError and prints it with `render`; anything
else that escapes is a bug in Sargam, not in the user's program.
"""

from __future__ import annotations


class SargamError(Exception):
    """Base class: a message plus an optional source location and a hint on how to fix it."""

    kind = "error"

    def __init__(
        self,
        message: str,
        line: int | None = None,
        col: int | None = None,
        hint: str | None = None,
        length: int = 1,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.line = line
        self.col = col
        self.hint = hint
        # How many characters the caret should underline (e.g. a whole note token like ".N").
        self.length = max(1, length)
        # Where the line/col refer to, when that is not the file the user named (e.g. source
        # recovered from a recording). Set by whoever knows; used only to display the error.
        self.source_text: str | None = None
        self.source_name: str | None = None

    def __str__(self) -> str:
        where = f" (line {self.line}, col {self.col})" if self.line is not None else ""
        return f"{self.kind}: {self.message}{where}"

    def render(self, source: str | None = None, filename: str | None = None) -> str:
        """Format the error for humans, compiler-style, with a caret under the offending text."""
        out = [f"{self.kind}: {self.message}"]
        if self.line is not None:
            location = f"{filename or '<input>'}:{self.line}"
            if self.col is not None:
                location += f":{self.col}"
            out.append(f"  --> {location}")
            source_line = _line_of(source, self.line)
            if source_line is not None:
                gutter = " " * len(str(self.line))
                out.append(f" {gutter} |")
                out.append(f" {self.line} | {source_line}")
                if self.col is not None:
                    out.append(f" {gutter} | {' ' * (self.col - 1)}{'^' * self.length}")
        if self.hint:
            out.append(f"  = hint: {self.hint}")
        return "\n".join(out)


def _line_of(source: str | None, line: int) -> str | None:
    if source is None:
        return None
    lines = source.replace("\r\n", "\n").split("\n")
    if 1 <= line <= len(lines):
        return lines[line - 1].expandtabs(1)
    return None


def report(error: SargamError, errors: list[SargamError] | None) -> None:
    """Raise `error`, or record it and carry on when the caller is collecting every problem.

    Normal compilation stops at the first error. `sargam check` passes a list instead, so one run
    can report every besur note in a file, the way a real compiler does.
    """
    if errors is None:
        raise error
    errors.append(error)


class LexError(SargamError):
    """The text is not valid Sargam notation (bad token, bad header, missing '---')."""

    kind = "syntax error"


class BesurError(SargamError):
    """A note or move that breaks the raga's rules: the raga-specific syntax error."""

    kind = "besur"


class DecodeError(SargamError):
    """Valid notes whose phrase shape does not form an instruction (or unbalanced loops)."""

    kind = "decode error"


class AssemblyError(SargamError):
    """A problem in a .sasm source or while composing it into notes."""

    kind = "assembly error"


class TranslationError(SargamError):
    """A Brainfuck source that cannot be translated (unbalanced brackets)."""

    kind = "brainfuck error"


class SargamRuntimeError(SargamError):
    """A fault while the program runs; carries the position of the phrase that failed."""

    kind = "runtime error"


class StackUnderflow(SargamRuntimeError):
    """An instruction needed more values than the stack holds."""


class DivisionByZero(SargamRuntimeError):
    """DIV or MOD with a zero divisor."""


class InvalidChar(SargamRuntimeError):
    """OUTC with a value that is not a Unicode code point."""


class RuntimeLimitError(SargamRuntimeError):
    """The step limit was reached; protects users from programs that never halt."""


class AudioError(SargamError):
    """A recording could not be read or transcribed."""

    kind = "audio error"


class StackError(SargamError):
    """Found by static analysis: this phrase will run out of stack values whenever it is reached."""

    kind = "stack error"


class SargamWarning(SargamError):
    """Found by static analysis: probably a bug, but the program may still be correct.

    Warnings are reported by `sargam check` without failing it, and never stop a program running.
    """

    kind = "warning"
