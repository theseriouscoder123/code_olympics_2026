"""Assembler and composer: readable .sasm -> Sargam notes in any raga.

Writing notes by hand is the fun part of Sargam but not the practical one, so programs are written
as stack-machine mnemonics and *composed* into a raga. Assembling turns text and macros into plain
instructions; composing picks the actual notes. Because an instruction is a melodic shape (a step
pattern), the composer is free to choose where each phrase starts: it stays close to where the last
phrase ended and prefers the middle octave, which is what makes the output sound like a melody
instead of random jumps. The same .sasm therefore composes into every raga.

Macros (all expand to plain instructions, see SPEC section 8):
    push N | push -N | push 'c'    numbers, negatives and character codes
    print "text"                    push and outc every character
    neg  not  eq                    arithmetic negate, logical not (0 -> 1, else 0), equality
    set NAME  get NAME              named memory cells (addresses 0, 1, 2 ... in order of use)
    if ... [else ...] endif         consumes the top value; runs the first branch if it is non-zero.
                                    With 'else', the first branch must leave the stack unchanged.
    fn NAME ... ret   call NAME     functions (numbered 0, 1, 2 ... in order of first mention);
                                    arguments and results travel on the stack
"""

from __future__ import annotations

import functools

import re
from collections.abc import Iterator
from dataclasses import dataclass, replace

from sargam.decoder import OP_TO_STEPS, OPERAND_OPS, Op
from sargam.errors import AssemblyError
from sargam.formatter import NoteSpec, render
from sargam.grammar import MAX_LEAP
from sargam.lexer import DEFAULT_TEMPO
from sargam.pitch import DEFAULT_SA
from sargam.ragas import DIGIT_BASE, MAX_OCTAVE, MIN_OCTAVE, Raga
from sargam.suggest import did_you_mean
from sargam.taal import Taal, padding, rest_matras

PRIMITIVES = {op.value: op for op in Op if op not in OPERAND_OPS}
MACROS = {"push", "print", "neg", "not", "eq", "set", "get", "if", "else", "endif", "fn", "call"}
NAMED = ("set", "get", "fn", "call")  # words whose argument is a name
RESERVED = set(PRIMITIVES) | MACROS

_TOKEN_RE = re.compile(
    r"""
    (?P<space>[ \t]+)
  | (?P<comment>\#[^\n]*)
  | (?P<newline>\n)
  | (?P<string>"(?:[^"\\\n]|\\.)*")
  | (?P<char>'(?:[^'\\\n]|\\.)')
  | (?P<number>-?\d+)
  | (?P<word>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<bad>"[^\n]*|\S+)
    """,
    re.VERBOSE,
)
_ESCAPES = {"n": "\n", "t": "\t", "0": "\0", "\\": "\\", '"': '"', "'": "'"}


@dataclass(frozen=True)
class Token:
    kind: str  # string | char | number | word
    text: str
    line: int
    col: int


@dataclass(frozen=True)
class AsmInstruction:
    """A plain instruction plus the .sasm position it came from (for error messages)."""

    op: Op
    operand: int | None = None
    line: int = 0
    col: int = 0


# ---------------------------------------------------------------------------------------------
# Assembling: text -> instructions
# ---------------------------------------------------------------------------------------------


def tokenize(text: str) -> list[Token]:
    """Split .sasm into words, numbers, 'c' chars and "strings", each with its line and column."""
    tokens: list[Token] = []
    line, line_start = 1, 0
    text = text.replace("\r\n", "\n")
    for match in _TOKEN_RE.finditer(text):
        kind, value = match.lastgroup, match.group()
        col = match.start() - line_start + 1
        if kind == "newline":
            line, line_start = line + 1, match.end()
        elif kind == "bad":
            raise _bad_token(value, line, col)
        elif kind not in ("space", "comment"):
            tokens.append(Token(kind, value, line, col))
    return tokens


def _bad_token(value: str, line: int, col: int) -> AssemblyError:
    if value.startswith('"'):
        return AssemblyError("unterminated string", line=line, col=col, hint='close it with "')
    return AssemblyError(
        f"'{value}' is not a mnemonic, number, 'char' or \"string\"",
        line=line,
        col=col,
        length=len(value),
    )


def assemble(text: str) -> list[AsmInstruction]:
    """Parse .sasm text and expand macros. Raises AssemblyError with .sasm positions."""
    return _Assembler(tokenize(text)).run()


class _Assembler:
    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.pos = 0
        self.out: list[AsmInstruction] = []
        self.variables: dict[str, int] = {}
        self.functions: dict[str, int] = {}
        self.defined: set[str] = set()
        self.called: dict[str, Token] = {}  # first call of each function, for error messages
        self.has_else = _match_blocks(tokens)

    def run(self) -> list[AsmInstruction]:
        """Expand every token (and macro) into primitive instructions, in order."""
        while self.pos < len(self.tokens):
            token = self._next()
            if token.kind != "word":
                raise _stray_literal(token)
            self._word(token)
        for name, token in self.called.items():
            if name not in self.defined:
                guess = did_you_mean(name, self.defined)
                raise AssemblyError(
                    f"there is no function '{name}'",
                    line=token.line,
                    col=token.col,
                    hint=(
                        f"did you mean '{guess}'?"
                        if guess
                        else f"define it with 'fn {name}' ... 'ret'"
                    ),
                )
        return self.out

    def _next(self) -> Token:
        token = self.tokens[self.pos]
        self.pos += 1
        return token

    def _argument(self, after: Token, kinds: tuple[str, ...], what: str) -> Token:
        if self.pos >= len(self.tokens) or self.tokens[self.pos].kind not in kinds:
            raise AssemblyError(
                f"'{after.text}' needs {what}",
                line=after.line,
                col=after.col,
                length=len(after.text),
            )
        return self._next()

    def _emit(self, at: Token, *ops: Op | tuple[Op, int]) -> None:
        for op in ops:
            op, operand = op if isinstance(op, tuple) else (op, None)
            self.out.append(AsmInstruction(op, operand, at.line, at.col))

    def _word(self, token: Token) -> None:
        name = token.text.lower()
        if name in PRIMITIVES:
            self._emit(token, PRIMITIVES[name])
        elif name == "push":
            self._push(token, self._argument(token, ("number", "char"), "a number or 'c'"))
        elif name == "print":
            self._print(token, self._argument(token, ("string",), 'a "string"'))
        elif name == "neg":
            self._emit(token, (Op.PUSH, 0), Op.SWAP, Op.SUB)
        elif name == "not":
            self._not(token)
        elif name == "eq":
            self._emit(token, Op.SUB)
            self._not(token)
        elif name in ("set", "get"):
            self._variable(token)
        elif name in ("fn", "call"):
            self._function(token, name)
        elif name in ("if", "else", "endif"):
            self._block(token, name)
        else:
            guess = did_you_mean(token.text, RESERVED)
            raise AssemblyError(
                f"unknown instruction '{token.text}'",
                line=token.line,
                col=token.col,
                length=len(token.text),
                hint=(
                    f"did you mean '{guess}'?"
                    if guess
                    else "instructions: " + " ".join(sorted(RESERVED))
                ),
            )

    def _push(self, at: Token, arg: Token) -> None:
        value = int(arg.text) if arg.kind == "number" else ord(_unescape(arg)[0])
        if value >= 0:
            self._emit(at, (Op.PUSH, value))
        else:
            self._emit(at, (Op.PUSH, 0), (Op.PUSH, -value), Op.SUB)

    def _print(self, at: Token, arg: Token) -> None:
        text = _unescape(arg)
        if not text:
            raise AssemblyError("print needs a non-empty string", line=arg.line, col=arg.col)
        for char in text:
            self._emit(at, (Op.PUSH, ord(char)), Op.OUTC)

    def _not(self, at: Token) -> None:
        # x -> 1 if x == 0 else 0, using the loop as a conditional (see SPEC section 8).
        self._emit(at, (Op.PUSH, 1), Op.SWAP, Op.LOOP, Op.POP, Op.POP)
        self._emit(at, (Op.PUSH, 0), (Op.PUSH, 0), Op.END, Op.POP)

    def _name(self, at: Token, what: str) -> str:
        arg = self._argument(at, ("word",), f"a {what} name")
        name = arg.text.lower()
        if name in RESERVED:
            raise AssemblyError(
                f"'{arg.text}' is an instruction, not a {what} name",
                line=arg.line,
                col=arg.col,
                length=len(arg.text),
            )
        return name

    def _function(self, at: Token, word: str) -> None:
        name = self._name(at, "function")
        if word == "fn":
            if name in self.defined:
                raise AssemblyError(f"function '{name}' is defined twice", line=at.line, col=at.col)
            self.defined.add(name)
        else:
            self.called.setdefault(name, self.tokens[self.pos - 1])
        label = self.functions.setdefault(name, len(self.functions))
        self._emit(at, (Op.FN if word == "fn" else Op.CALL, label))

    def _variable(self, at: Token) -> None:
        name = self._name(at, "variable")
        address = self.variables.setdefault(name, len(self.variables))
        self._emit(at, (Op.PUSH, address), Op.STORE if at.text.lower() == "set" else Op.LOAD)

    def _block(self, at: Token, name: str) -> None:
        # if          -> loop pop                 (if/endif)
        # if          -> dup not swap loop pop    (if/else/endif: keeps !cond for the else branch)
        # else        -> push 0 end pop loop pop
        # endif       -> push 0 end pop
        if name == "if":
            if self.has_else[self.pos - 1]:
                self._emit(at, Op.DUP)
                self._not(at)
                self._emit(at, Op.SWAP)
            self._emit(at, Op.LOOP, Op.POP)
        elif name == "else":
            self._emit(at, (Op.PUSH, 0), Op.END, Op.POP, Op.LOOP, Op.POP)
        else:
            self._emit(at, (Op.PUSH, 0), Op.END, Op.POP)


def _match_blocks(tokens: list[Token]) -> dict[int, bool]:
    """Check loop/end and if/else/endif nesting up front; map each 'if' index -> has an else."""
    has_else: dict[int, bool] = {}
    stack: list[tuple[str, int]] = []
    for index, token in enumerate(tokens):
        word = token.text.lower() if token.kind == "word" else ""
        previous = tokens[index - 1].text.lower() if index else ""
        if previous in NAMED:
            continue  # a variable or function name, never a keyword
        if word == "fn":
            if stack:
                opener = stack[-1][0]
                raise AssemblyError(
                    "functions cannot be defined inside 'loop', 'if' or another function",
                    line=token.line,
                    col=token.col,
                    hint=f"close the open '{opener}' first, or move the function out",
                )
            stack.append((word, index))
        elif word == "ret":
            if not stack or stack[-1][0] != "fn":
                raise _nesting_error(token, "fn", tokens, stack)
            stack.pop()
        elif word in ("loop", "if"):
            stack.append((word, index))
            has_else[index] = False
        elif word in ("end", "endif", "else"):
            opener = "loop" if word == "end" else "if"
            if not stack or stack[-1][0] != opener:
                raise _nesting_error(token, opener, tokens, stack)
            if word == "else":
                if has_else[stack[-1][1]]:
                    raise AssemblyError("second 'else' in one 'if'", line=token.line, col=token.col)
                has_else[stack[-1][1]] = True
            else:
                stack.pop()
    if stack:
        word, index = stack[-1]
        closer = {"loop": "end", "if": "endif", "fn": "ret"}[word]
        token = tokens[index]
        raise AssemblyError(
            f"'{word}' is never closed",
            line=token.line,
            col=token.col,
            length=len(word),
            hint=f"add a matching '{closer}'",
        )
    return has_else


def _nesting_error(
    token: Token, opener: str, tokens: list[Token], stack: list[tuple[str, int]]
) -> AssemblyError:
    if stack:
        word, index = stack[-1]
        inner = tokens[index]
        closer = {"loop": "end", "if": "endif", "fn": "ret"}[word]
        hint = f"the '{word}' at line {inner.line} must be closed with '{closer}' first"
    else:
        hint = f"there is no open '{opener}' here"
    return AssemblyError(
        f"'{token.text}' does not match", line=token.line, col=token.col, hint=hint
    )


def _stray_literal(token: Token) -> AssemblyError:
    hint = "strings go after 'print'" if token.kind == "string" else "values go after 'push'"
    return AssemblyError(
        f"{token.text} is not an instruction",
        line=token.line,
        col=token.col,
        length=len(token.text),
        hint=hint,
    )


def _unescape(token: Token) -> str:
    body = token.text[1:-1]
    out, i = [], 0
    while i < len(body):
        if body[i] == "\\":
            code = body[i + 1]
            if code not in _ESCAPES:
                raise AssemblyError(
                    f"unknown escape '\\{code}'",
                    line=token.line,
                    col=token.col + i + 1,
                    length=2,
                    hint="escapes are \\n \\t \\0 \\\\ \\\" \\'",
                )
            out.append(_ESCAPES[code])
            i += 2
        else:
            out.append(body[i])
            i += 1
    return "".join(out)


# ---------------------------------------------------------------------------------------------
# Composing: instructions -> notes
# ---------------------------------------------------------------------------------------------


def compose(
    instructions: list[AsmInstruction],
    raga: Raga,
    taal: Taal | None = None,
    tempo: float = DEFAULT_TEMPO,
) -> list[list[NoteSpec]]:
    """Choose notes for every instruction so the melody is valid in `raga` and moves smoothly.

    The melody starts from Sa and ends on Sa: a raga performance resolves to the tonic, so the
    composer adds a final one-note phrase on the Sa nearest the last note. A one-note phrase is a
    `nop`, so the cadence changes the music, not the program.

    In a taal, the final Sa should also fall on sam, so no-op phrases are added before it.
    """
    composer = _Composer(raga)
    phrases = []
    for instruction in instructions:
        for singable in composer.singable(instruction):
            phrases.append(composer.phrase(singable))
    if taal is not None:
        position = sum(len(phrase) for phrase in phrases) + len(phrases) * rest_matras(tempo)
        for length in padding(position, taal, tempo) or []:
            filler = AsmInstruction(Op.PUSH, 0) if length == 2 else AsmInstruction(Op.NOP)
            phrases.append(composer.phrase(filler))
    phrases.append(composer.cadence())
    return phrases


class _Composer:
    def __init__(self, raga: Raga) -> None:
        self.raga = raga
        self.low = raga.lowest_position()
        self.high = raga.highest_position()
        self.anchor = 0  # where the previous phrase ended; the melody starts on Sa

    def phrase(self, instruction: AsmInstruction) -> list[NoteSpec]:
        """The cheapest valid phrase for `instruction`: near the last note, in the middle octave."""
        best: list[int] | None = None
        best_cost = 0
        for positions in self._candidates(instruction):
            cost = abs(positions[0] - self.anchor) + 3 * sum(map(self._outside_madhya, positions))
            if best is None or cost < best_cost:
                best, best_cost = positions, cost
        if best is None:  # pragma: no cover - `singable` only passes instructions that fit
            raise AssemblyError(f"cannot fit '{instruction.op.value}' in {self.raga.title}")
        self.anchor = best[-1]
        return [self.raga.note_at(position) for position in best]

    def singable(self, instruction: AsmInstruction) -> list[AsmInstruction]:
        """`instruction`, or an equivalent sequence the raga can sing.

        Every shape fits a symmetric raga, but an asymmetric one can rule out a number: Khamaj only
        reaches Re from above, so the digits 0 then 1 (Sa then Re) cannot be sung in one phrase.
        Such a constant is pushed as two that can be sung, then added, as a compiler picks other
        instructions when one is unavailable.
        """
        if next(self._candidates(instruction), None) is not None:
            return [instruction]
        value = instruction.operand or 0
        if instruction.op is not Op.PUSH:  # a function label: renumbering is the user's choice
            raise AssemblyError(
                f"function number {value} cannot be sung in {self.raga.title}",
                line=instruction.line,
                col=instruction.col,
                hint="use fewer functions, or a symmetric raga",
            )
        split = self._split(value)
        if split is not None:
            pieces = [replace(instruction, operand=part) for part in split]
            if all(next(self._candidates(piece), None) is not None for piece in pieces):
                return [*pieces, replace(instruction, op=Op.ADD, operand=None)]
        raise AssemblyError(  # pragma: no cover - no raga in the registry gets here
            f"cannot sing 'push {value}' in {self.raga.title}",
            line=instruction.line,
            col=instruction.col,
        )

    def _split(self, value: int) -> tuple[int, int] | None:
        """Two numbers adding up to `value` whose digits the raga can sing one after another.

        Digit by digit from the most significant, choosing a pair of digits and whether a carry
        comes up from below, like long addition done backwards. Only adjacent digits interact,
        so remembering the last digit of each number is enough, and the search is linear in the
        number of digits (trying every split one by one is not: 10^20 has a lot of them).
        """
        target = _base5_digits(value)

        @functools.cache
        def solve(index: int, carry: int, last_a: int, last_b: int) -> tuple | None:
            # `carry` must come out of the remaining positions; -1 marks "no digit written yet"
            if index == len(target):
                return ((), ()) if carry == 0 else None
            for carry_in in (0, 1):
                for a in range(DIGIT_BASE):
                    b = target[index] + DIGIT_BASE * carry - carry_in - a
                    if not 0 <= b < DIGIT_BASE:
                        continue
                    if not (self._digits_follow(last_a, a) and self._digits_follow(last_b, b)):
                        continue
                    next_a = a if last_a >= 0 or a else -1
                    next_b = b if last_b >= 0 or b else -1
                    rest = solve(index + 1, carry_in, next_a, next_b)
                    if rest is not None:
                        return ((a, *rest[0]), (b, *rest[1]))
            return None

        found = solve(0, 0, -1, -1)
        solve.cache_clear()
        if found is None:
            return None
        a, b = (int("".join(map(str, digits)) or "0", DIGIT_BASE) for digits in found)
        return (max(a, b), min(a, b)) if a and b else None  # the big part first, as one writes it

    def _digits_follow(self, previous: int, digit: int) -> bool:
        """May `digit` come right after `previous` in a number? (-1: nothing written yet.)"""
        if previous < 0 or previous == digit:
            return True
        return self._may_move(previous, digit)

    def _candidates(self, instruction: AsmInstruction) -> Iterator[list[int]]:
        """Every valid phrase for `instruction`, one per possible first note."""
        for start in range(self.low, self.high + 1):
            positions = self._positions(instruction, start)
            if positions is not None:
                yield positions

    def cadence(self) -> list[NoteSpec]:
        """A final Sa: middle Sa unless upper or lower Sa is closer to where the melody ended."""
        sa_positions = [octave * self.raga.size for octave in range(MIN_OCTAVE, MAX_OCTAVE + 1)]
        nearest = min(sa_positions, key=lambda p: (abs(p - self.anchor), abs(p)))
        return [self.raga.note_at(nearest)]

    def _positions(self, instruction: AsmInstruction, start: int) -> list[int] | None:
        positions = [start]
        for step in OP_TO_STEPS[instruction.op]:
            positions.append(positions[-1] + step)
        if not all(self.low <= p <= self.high for p in positions):
            return None
        if not all(self._may_move(a, b) for a, b in zip(positions, positions[1:])):
            return None
        if instruction.op in OPERAND_OPS:
            for digit in _base5_digits(instruction.operand or 0):
                position = self._digit_position(digit, positions[-1])
                if position is None:
                    return None
                positions.append(position)
        return positions

    def _digit_position(self, digit: int, previous: int) -> int | None:
        """The octave of `digit` closest to the previous note, within range and the leap limit."""
        options = [
            octave * self.raga.size + digit
            for octave in range(MIN_OCTAVE, MAX_OCTAVE + 1)
            if self.low <= octave * self.raga.size + digit <= self.high
        ]
        options = [
            p for p in options if abs(p - previous) <= MAX_LEAP and self._may_move(previous, p)
        ]
        if not options:
            return None
        return min(options, key=lambda p: (abs(p - previous), self._outside_madhya(p), p))

    def _may_move(self, start: int, end: int) -> bool:
        """Does the raga allow this move's direction? (Always true in symmetric ragas.)"""
        return self.raga.allows_move(
            self.raga.note_at(start)[0], self.raga.note_at(end)[0], end - start
        )

    def _outside_madhya(self, position: int) -> int:
        """How far a note strays outside the middle octave; keeps melodies in a singable range."""
        if position < 0:
            return -position
        return max(0, position - (self.raga.size - 1))


def _base5_digits(value: int) -> list[int]:
    digits: list[int] = []
    while value:
        value, digit = divmod(value, DIGIT_BASE)
        digits.insert(0, digit)
    return digits


def compose_source(
    text: str,
    raga: Raga,
    sa: str = DEFAULT_SA,
    tempo: float = DEFAULT_TEMPO,
    taal: Taal | None = None,
) -> str:
    """Assemble .sasm text and compose it into canonical Sargam source."""
    phrases = compose(assemble(text), raga, taal, tempo)
    return render(raga.name, sa, tempo, phrases, taal.name if taal else None)
