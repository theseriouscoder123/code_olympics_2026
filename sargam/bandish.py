"""Bandish: a small high-level language that compiles to Sargam assembly (.sasm), then to any raga.

A *bandish* is the fixed composition a singer performs within a raga. Here it is the readable form
of a program: variables, functions with parameters and recursion, `if`/`elif`/`else`, `while`,
arrays and ordinary expressions. The compiler lowers it to the stack assembly that `sargam compose`
already turns into melody, so every raga can perform any bandish.

    fn fact(n) {
        if n <= 1 { return 1 }
        return n * fact(n - 1)
    }
    let i = 1
    while i <= 10 { println(i, "! = ", fact(i))  i = i + 1 }

How the pieces map onto a machine that only has a stack, a memory and `fn`/`call`/`ret`:

- Globals and arrays live at fixed memory addresses (1, 2, 3, ...).
- Each function call gets a *frame* of memory cells for its parameters and locals. Address 0 holds
  the frame pointer; frames start at FRAME_BASE and grow upward, so recursion works.
- Expressions are evaluated on the stack. Comparisons need a sign test, which the machine lacks:
  for any integer x, x // (x*x + 1) is -1 when x < 0 and 0 otherwise.
- `return` may appear anywhere: it stores the result and sets a per-call flag, and the statements
  after it (and loop conditions) are skipped while the flag is set, because the machine's `ret`
  can only end a function at its last phrase.

`and`/`or` evaluate both sides (there is no short-circuit); results are 1 or 0.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from sargam.errors import SargamError

FRAME_POINTER = 0  # memory address holding the current frame's top
FRAME_BASE = 3125  # 5**5: frames start here; globals and arrays must fit below it


class CompileError(SargamError):
    """A problem in a .bandish source."""

    kind = "bandish error"


# ---------------------------------------------------------------------------------------------
# Tokens
# ---------------------------------------------------------------------------------------------

KEYWORDS = {"fn", "let", "if", "elif", "else", "while", "return", "array", "and", "or", "not"}
BUILTINS = {"print": None, "println": None, "putc": 1, "read": 0}  # name -> arity (None: any)

_TOKEN_RE = re.compile(
    r"""
    (?P<space>[ \t\r]+)
  | (?P<comment>\#[^\n]*)
  | (?P<newline>\n)
  | (?P<number>\d+)
  | (?P<string>"(?:[^"\\\n]|\\.)*")
  | (?P<char>'(?:[^'\\\n]|\\.)')
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<op>==|!=|<=|>=|[-+*/%<>=(){}\[\],;])
  | (?P<bad>.)
    """,
    re.VERBOSE,
)
_ESCAPES = {"n": "\n", "t": "\t", "0": "\0", "\\": "\\", '"': '"', "'": "'"}


@dataclass(frozen=True)
class Tok:
    kind: str  # number | string | char | name | op | end
    text: str
    line: int
    col: int


def tokenize(text: str) -> list[Tok]:
    """Split source into tokens with positions; unknown characters are errors."""
    tokens: list[Tok] = []
    line, line_start = 1, 0
    for match in _TOKEN_RE.finditer(text):
        kind, value = match.lastgroup or "bad", match.group()
        col = match.start() - line_start + 1
        if kind == "newline":
            line, line_start = line + 1, match.end()
        elif kind == "bad":
            raise CompileError(f"unexpected character {value!r}", line=line, col=col)
        elif kind not in ("space", "comment"):
            if kind == "name" and value in KEYWORDS:
                kind = "op"
            tokens.append(Tok(kind, value, line, col))
    tokens.append(Tok("end", "end of file", line, len(text) - line_start + 1))
    return tokens


def _unescape(tok: Tok) -> str:
    body, out, i = tok.text[1:-1], [], 0
    while i < len(body):
        if body[i] == "\\":
            if body[i + 1] not in _ESCAPES:
                raise CompileError(
                    f"unknown escape '\\{body[i + 1]}'", line=tok.line, col=tok.col + i + 1
                )
            out.append(_ESCAPES[body[i + 1]])
            i += 2
        else:
            out.append(body[i])
            i += 1
    return "".join(out)


# ---------------------------------------------------------------------------------------------
# Syntax tree
# ---------------------------------------------------------------------------------------------


@dataclass
class Node:
    line: int
    col: int


@dataclass
class Num(Node):
    value: int


@dataclass
class Var(Node):
    name: str


@dataclass
class Index(Node):
    name: str
    index: Node


@dataclass
class Unary(Node):
    op: str
    operand: Node


@dataclass
class Binary(Node):
    op: str
    left: Node
    right: Node


@dataclass
class Call(Node):
    name: str
    args: list[Node]


@dataclass
class Text(Node):
    """A string literal; only allowed as an argument of print/println."""

    value: str


@dataclass
class Let(Node):
    name: str
    value: Node


@dataclass
class Assign(Node):
    name: str
    value: Node
    index: Node | None = None


@dataclass
class If(Node):
    branches: list[tuple[Node, list[Node]]]  # (condition, body); elif adds more
    otherwise: list[Node] | None


@dataclass
class While(Node):
    condition: Node
    body: list[Node]


@dataclass
class Return(Node):
    value: Node | None


@dataclass
class ExprStmt(Node):
    expr: Node


@dataclass
class ArrayDecl(Node):
    name: str
    size: int


@dataclass
class Function(Node):
    name: str
    params: list[str]
    body: list[Node]


@dataclass
class Module:
    functions: dict[str, Function]
    statements: list[Node]


# ---------------------------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------------------------

# Binary operators from loosest to tightest binding.
PRECEDENCE = [("or",), ("and",), ("==", "!=", "<", "<=", ">", ">="), ("+", "-"), ("*", "/", "%")]


class _Parser:
    def __init__(self, tokens: list[Tok]) -> None:
        self.tokens = tokens
        self.pos = 0

    @property
    def tok(self) -> Tok:
        return self.tokens[self.pos]

    def take(self) -> Tok:
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def at(self, text: str) -> bool:
        return self.tok.kind == "op" and self.tok.text == text

    def expect(self, text: str, what: str | None = None) -> Tok:
        if not self.at(text):
            raise self.error(f"expected {what or repr(text)}, found {self._describe(self.tok)}")
        return self.take()

    def name(self, what: str) -> Tok:
        if self.tok.kind != "name":
            raise self.error(f"expected {what}, found {self._describe(self.tok)}")
        return self.take()

    def error(self, message: str, tok: Tok | None = None, hint: str | None = None) -> CompileError:
        tok = tok or self.tok
        return CompileError(message, line=tok.line, col=tok.col, length=len(tok.text), hint=hint)

    @staticmethod
    def _describe(tok: Tok) -> str:
        return "the end of the file" if tok.kind == "end" else f"'{tok.text}'"

    # -- program and statements -----------------------------------------------------------

    def module(self) -> Module:
        functions: dict[str, Function] = {}
        statements: list[Node] = []
        while self.tok.kind != "end":
            if self.at("fn"):
                function = self.function()
                if function.name in functions:
                    raise CompileError(
                        f"function '{function.name}' is defined twice",
                        line=function.line,
                        col=function.col,
                    )
                functions[function.name] = function
            elif self.at("array"):
                statements.append(self.array())
            else:
                statements.append(self.statement())
        return Module(functions, statements)

    def function(self) -> Function:
        start = self.take()
        name = self.name("a function name")
        self.expect("(")
        params: list[str] = []
        while not self.at(")"):
            param = self.name("a parameter name")
            if param.text in params:
                raise self.error(f"parameter '{param.text}' appears twice", param)
            params.append(param.text)
            if not self.at(")"):
                self.expect(",", "',' or ')'")
        self.take()
        return Function(start.line, start.col, name.text, params, self.block())

    def array(self) -> ArrayDecl:
        start = self.take()
        name = self.name("an array name")
        self.expect("[")
        size = self.tok
        if size.kind != "number" or int(size.text) == 0:
            raise self.error("an array size must be a positive whole number")
        self.take()
        self.expect("]")
        return ArrayDecl(start.line, start.col, name.text, int(size.text))

    def block(self) -> list[Node]:
        self.expect("{", "'{' to start a block")
        body = []
        while not self.at("}"):
            if self.tok.kind == "end":
                raise self.error("this block is never closed: missing '}'")
            if self.at("fn") or self.at("array"):
                raise self.error(f"'{self.tok.text}' is only allowed at the top level")
            body.append(self.statement())
        self.take()
        return body

    def statement(self) -> Node:
        tok = self.tok
        while self.at(";"):
            self.take()
            tok = self.tok
        if self.at("let"):
            self.take()
            name = self.name("a variable name")
            self.expect("=", "'=' (every variable starts with a value)")
            return Let(tok.line, tok.col, name.text, self.expression())
        if self.at("if"):
            return self.if_statement()
        if self.at("while"):
            self.take()
            condition = self.expression()
            return While(tok.line, tok.col, condition, self.block())
        if self.at("return"):
            self.take()
            ends = self.at("}") or self.at(";") or self.tok.kind == "end"
            value = None if ends or self.tok.line != tok.line else self.expression()
            return Return(tok.line, tok.col, value)
        if tok.kind == "name" and self.tokens[self.pos + 1].text in ("=", "["):
            return self.assignment_or_expression()
        expr = self.expression()
        if not isinstance(expr, Call):
            raise self.error(
                "this expression does nothing on its own", tok, "assign it or print it"
            )
        return ExprStmt(tok.line, tok.col, expr)

    def assignment_or_expression(self) -> Node:
        tok = self.take()
        index = None
        if self.at("["):
            self.take()
            index = self.expression()
            self.expect("]")
        if not self.at("="):
            raise self.error("expected '=' to assign")
        self.take()
        return Assign(tok.line, tok.col, tok.text, self.expression(), index)

    def if_statement(self) -> If:
        start = self.take()
        branches = [(self.expression(), self.block())]
        otherwise = None
        while self.at("elif"):
            self.take()
            branches.append((self.expression(), self.block()))
        if self.at("else"):
            self.take()
            otherwise = self.block()
        return If(start.line, start.col, branches, otherwise)

    # -- expressions ----------------------------------------------------------------------

    def expression(self, level: int = 0) -> Node:
        if level == len(PRECEDENCE):
            return self.unary()
        if PRECEDENCE[level] == ("==", "!=", "<", "<=", ">", ">=") and self.at("not"):
            tok = self.take()
            return Unary(tok.line, tok.col, "not", self.expression(level))
        left = self.expression(level + 1)
        while self.tok.kind == "op" and self.tok.text in PRECEDENCE[level]:
            tok = self.take()
            left = Binary(tok.line, tok.col, tok.text, left, self.expression(level + 1))
        return left

    def unary(self) -> Node:
        tok = self.tok
        if self.at("-"):
            self.take()
            return Unary(tok.line, tok.col, "-", self.unary())
        return self.primary()

    def primary(self) -> Node:
        tok = self.take()
        if tok.kind == "number":
            return Num(tok.line, tok.col, int(tok.text))
        if tok.kind == "char":
            return Num(tok.line, tok.col, ord(_unescape(tok)))
        if tok.kind == "string":
            return Text(tok.line, tok.col, _unescape(tok))
        if tok.kind == "op" and tok.text == "(":
            inner = self.expression()
            self.expect(")")
            return inner
        if tok.kind == "name":
            if self.at("("):
                self.take()
                args = []
                while not self.at(")"):
                    args.append(self.expression())
                    if not self.at(")"):
                        self.expect(",", "',' or ')'")
                self.take()
                return Call(tok.line, tok.col, tok.text, args)
            if self.at("["):
                self.take()
                index = self.expression()
                self.expect("]")
                return Index(tok.line, tok.col, tok.text, index)
            return Var(tok.line, tok.col, tok.text)
        raise self.error(f"expected a value, found {self._describe(tok)}", tok)


def parse(text: str) -> Module:
    """Parse a .bandish source into a syntax tree; raises CompileError with a location."""
    return _Parser(tokenize(text)).module()


# ---------------------------------------------------------------------------------------------
# Code generation: syntax tree -> .sasm
# ---------------------------------------------------------------------------------------------


@dataclass
class _Scope:
    """Where names live while compiling one function (or the top level)."""

    function: Function | None
    locals: dict[str, int] = field(default_factory=dict)  # name -> slot in the frame

    @property
    def size(self) -> int:
        return len(self.locals)


SIGN = "dup dup mul push 1 add div neg"  # x -> 1 if x < 0 else 0 (see module docstring)


class _Compiler:
    def __init__(self, module: Module) -> None:
        self.module = module
        self.globals: dict[str, int] = {}
        self.arrays: dict[str, tuple[int, int]] = {}  # name -> (base address, size)
        self.next_address = 1
        self.lines: list[str] = []
        self.depth = 0
        self.scope = _Scope(None)

    def emit(self, code: str) -> None:
        self.lines.append("  " * self.depth + code)

    def compile(self) -> str:
        if self.module.functions:
            self.emit(f"push {FRAME_BASE} push {FRAME_POINTER} store   # frames start here")
        # Allocate every global first, so functions (compiled before the main code) can use them.
        for statement in self.module.statements:
            if isinstance(statement, ArrayDecl):
                self.declare_array(statement)
            elif isinstance(statement, Let):
                self.declare_global(statement)
        for function in self.module.functions.values():
            self.function(function)
        self.block([s for s in self.module.statements if not isinstance(s, ArrayDecl)])
        if self.next_address > FRAME_BASE:
            raise CompileError(
                f"globals and arrays need {self.next_address - 1} memory cells; "
                f"at most {FRAME_BASE - 1} fit",
                line=1,
                col=1,
            )
        return "\n".join(self.lines) + "\n"

    def declare_global(self, decl: Let) -> None:
        if decl.name in self.arrays or decl.name in self.globals:
            raise CompileError(f"'{decl.name}' is declared twice", line=decl.line, col=decl.col)
        self.globals[decl.name] = self.next_address
        self.next_address += 1

    def declare_array(self, decl: ArrayDecl) -> None:
        if decl.name in self.arrays or decl.name in self.globals:
            raise CompileError(f"'{decl.name}' is declared twice", line=decl.line, col=decl.col)
        self.arrays[decl.name] = (self.next_address, decl.size)
        self.next_address += decl.size

    # -- functions ------------------------------------------------------------------------

    def function(self, function: Function) -> None:
        # Frame layout: parameters, then locals, then the return value and the "returned" flag.
        self.scope = _Scope(function)
        for param in function.params:
            self.scope.locals[param] = len(self.scope.locals)
        for name in _local_names(function.body):
            if name not in self.scope.locals:
                self.scope.locals[name] = len(self.scope.locals)
        self.scope.locals["$result"] = len(self.scope.locals)
        self.scope.locals["$returned"] = len(self.scope.locals)
        size = self.scope.size
        signature = f"{function.name}({', '.join(function.params)})"
        self.emit(f"fn {_label(function.name)}   # line {function.line}: {signature}")
        self.depth += 1
        for param in reversed(function.params):  # the last argument is on top of the stack
            slot = self.scope.locals[param]
            offset = f" push {slot} add" if slot else ""
            self.emit(f"push {FRAME_POINTER} load{offset} store")
        self.emit(f"push {FRAME_POINTER} load push {size} add push {FRAME_POINTER} store")
        self.emit("push 0")
        self.store_local("$result")
        self.emit("push 0")
        self.store_local("$returned")
        self.block(function.body)
        self.load_local("$result")
        self.emit(f"push {FRAME_POINTER} load push {size} sub push {FRAME_POINTER} store")
        self.depth -= 1
        self.emit("ret")
        self.scope = _Scope(None)

    def load_local(self, name: str) -> None:
        offset = self.scope.size - self.scope.locals[name]
        self.emit(f"push {FRAME_POINTER} load push {offset} sub load")

    def store_local(self, name: str) -> None:
        offset = self.scope.size - self.scope.locals[name]
        self.emit(f"push {FRAME_POINTER} load push {offset} sub store")

    # -- statements -----------------------------------------------------------------------

    def block(self, statements: list[Node]) -> None:
        """Compile statements; after one that may `return`, guard the rest with the flag."""
        for index, statement in enumerate(statements):
            self.statement(statement)
            rest = statements[index + 1 :]
            if rest and _may_return(statement):
                self.load_local("$returned")
                self.emit("not if")
                self.depth += 1
                self.block(rest)
                self.depth -= 1
                self.emit("endif")
                return

    def statement(self, node: Node) -> None:
        self.emit(f"# line {node.line}")
        if isinstance(node, Let):
            if self.scope.function is None:
                if node.name not in self.globals:  # a 'let' inside a top-level if/while
                    self.declare_global(node)
                self.expr(node.value)
                self.emit(f"push {self.globals[node.name]} store")
            else:
                self.expr(node.value)
                self.store_local(node.name)
        elif isinstance(node, Assign):
            self.assign(node)
        elif isinstance(node, If):
            self.if_statement(node.branches, node.otherwise)
        elif isinstance(node, While):
            self.while_statement(node)
        elif isinstance(node, Return):
            self.return_statement(node)
        elif isinstance(node, ExprStmt):
            self.call(node.expr, statement=True)
        else:  # pragma: no cover - the parser only builds the nodes above
            raise AssertionError(node)

    def assign(self, node: Assign) -> None:
        if node.index is not None:
            self.expr(node.value)
            self.address(node.name, node.index, node)
            self.emit("store")
            return
        if node.name in self.scope.locals:
            self.expr(node.value)
            self.store_local(node.name)
        elif node.name in self.globals:
            self.expr(node.value)
            self.emit(f"push {self.globals[node.name]} store")
        else:
            raise self.unknown(node.name, node, "declare it first with 'let'")

    def if_statement(
        self, branches: list[tuple[Node, list[Node]]], otherwise: list[Node] | None
    ) -> None:
        # elif is an if nested in the else branch; each branch body is stack-neutral, as the
        # assembler's if/else macro requires.
        condition, body = branches[0]
        self.expr(condition)
        self.emit("if")
        self.depth += 1
        self.block(body)
        self.depth -= 1
        rest = branches[1:]
        if rest or otherwise is not None:
            self.emit("else")
            self.depth += 1
            if rest:
                self.if_statement(rest, otherwise)
            else:
                self.block(otherwise or [])
            self.depth -= 1
        self.emit("endif")

    def while_statement(self, node: While) -> None:
        # cond loop pop  body  cond end pop: the condition is on the stack only while tested.
        guarded = _may_return(node) and self.scope.function is not None
        self.condition(node.condition, guarded)
        self.emit("loop pop")
        self.depth += 1
        self.block(node.body)
        self.condition(node.condition, guarded)
        self.depth -= 1
        self.emit("end pop")

    def condition(self, condition: Node, guarded: bool) -> None:
        # 'loop'/'end' test for non-zero, so any value will do, unless it is combined with the flag.
        if not guarded:
            self.expr(condition)
            return
        self.truth(condition)
        if guarded:  # stop looping once the function has returned
            self.load_local("$returned")
            self.emit("not mul")

    def return_statement(self, node: Return) -> None:
        if self.scope.function is None:
            raise CompileError("'return' outside a function", line=node.line, col=node.col)
        if node.value is None:
            self.emit("push 0")
        else:
            self.expr(node.value)
        self.store_local("$result")
        self.emit("push 1")
        self.store_local("$returned")

    # -- expressions ----------------------------------------------------------------------

    def expr(self, node: Node) -> None:
        if isinstance(node, Num):
            self.emit(f"push {node.value}")
        elif isinstance(node, Var):
            self.variable(node)
        elif isinstance(node, Index):
            self.address(node.name, node.index, node)
            self.emit("load")
        elif isinstance(node, Unary):
            if node.op == "-":
                self.expr(node.operand)
                self.emit("neg")
            else:
                self.expr(node.operand)
                self.emit("not")
        elif isinstance(node, Binary):
            self.binary(node)
        elif isinstance(node, Call):
            self.call(node, statement=False)
        elif isinstance(node, Text):
            raise CompileError(
                "a string can only be printed",
                line=node.line,
                col=node.col,
                hint='use it in print("...") or println("...")',
            )
        else:  # pragma: no cover
            raise AssertionError(node)

    def truth(self, node: Node) -> None:
        """Push 1 or 0 for any expression (comparisons already give 1/0)."""
        self.expr(node)
        if not (isinstance(node, Binary) and node.op in COMPARISONS + ("and", "or")) and not (
            isinstance(node, Unary) and node.op == "not"
        ):
            self.emit("not not")

    def binary(self, node: Binary) -> None:
        op = node.op
        if op in ("and", "or"):
            self.truth(node.left)
            self.truth(node.right)
            self.emit("mul" if op == "and" else "add not not")
            return
        self.expr(node.left)
        self.expr(node.right)
        self.emit(BINARY_CODE[op])

    def variable(self, node: Var) -> None:
        if node.name in self.scope.locals:
            self.load_local(node.name)
        elif node.name in self.globals:
            self.emit(f"push {self.globals[node.name]} load")
        elif node.name in self.arrays:
            raise CompileError(
                f"'{node.name}' is an array",
                line=node.line,
                col=node.col,
                hint=f"use {node.name}[i]",
            )
        else:
            raise self.unknown(node.name, node, "declare it first with 'let'")

    def address(self, name: str, index: Node, node: Node) -> None:
        if name not in self.arrays:
            raise self.unknown(name, node, f"declare it with 'array {name}[size]'")
        base, size = self.arrays[name]
        if isinstance(index, Num) and index.value >= size:
            raise CompileError(
                f"index {index.value} is outside '{name}' (size {size})",
                line=index.line,
                col=index.col,
            )
        self.expr(index)
        self.emit(f"push {base} add")

    def call(self, node: Node, statement: bool) -> None:
        assert isinstance(node, Call)
        if node.name in ("print", "println"):
            if not statement:
                raise CompileError(f"'{node.name}' gives no value", line=node.line, col=node.col)
            for arg in node.args:
                if isinstance(arg, Text):
                    if arg.value:
                        self.emit(f"print {_sasm_string(arg.value)}")
                else:
                    self.expr(arg)
                    self.emit("outn")
            if node.name == "println":
                self.emit("push 10 outc")
            return
        if node.name in BUILTINS:
            self.check_arity(node, BUILTINS[node.name] or 0)
            if node.name == "putc":
                if not statement:
                    raise CompileError("'putc' gives no value", line=node.line, col=node.col)
                self.expr(node.args[0])
                self.emit("outc")
            else:  # read
                self.emit("read")
                if statement:
                    self.emit("pop")
            return
        function = self.module.functions.get(node.name)
        if function is None:
            raise self.unknown(node.name, node, "define it with 'fn'", self.module.functions)
        self.check_arity(node, len(function.params))
        for arg in node.args:
            self.expr(arg)
        self.emit(f"call {_label(node.name)}")
        if statement:
            self.emit("pop")

    def check_arity(self, node: Call, expected: int) -> None:
        if len(node.args) != expected:
            raise CompileError(
                f"'{node.name}' takes {expected} argument{'s' if expected != 1 else ''}, "
                f"got {len(node.args)}",
                line=node.line,
                col=node.col,
            )

    def unknown(
        self, name: str, node: Node, hint: str, candidates: object | None = None
    ) -> CompileError:
        from sargam.suggest import did_you_mean

        pool = candidates or {**self.scope.locals, **self.globals, **self.arrays}
        guess = did_you_mean(name, [n for n in pool if not n.startswith("$")])
        return CompileError(
            f"unknown name '{name}'",
            line=node.line,
            col=node.col,
            length=len(name),
            hint=f"did you mean '{guess}'?" if guess else hint,
        )


COMPARISONS = ("==", "!=", "<", "<=", ">", ">=")
BINARY_CODE: dict[str, str] = {
    "+": "add",
    "-": "sub",
    "*": "mul",
    "/": "div",
    "%": "mod",
    "==": "eq",
    "!=": "eq not",
    "<": f"sub {SIGN}",  # a - b < 0
    ">": f"swap sub {SIGN}",  # b - a < 0
    "<=": f"swap sub {SIGN} not",  # not (a > b)
    ">=": f"sub {SIGN} not",  # not (a < b)
}


def _label(name: str) -> str:
    # Prefixed so a function may share a name with an assembly instruction (e.g. 'add').
    return f"f_{name}"


def _sasm_string(text: str) -> str:
    escaped = "".join(
        {"\n": "\\n", "\t": "\\t", "\\": "\\\\", '"': '\\"', "\0": "\\0"}.get(c, c) for c in text
    )
    return f'"{escaped}"'


def _walk(statements: list[Node], visit: Callable[[Node], None]) -> None:
    for statement in statements:
        visit(statement)
        if isinstance(statement, If):
            for _, body in statement.branches:
                _walk(body, visit)
            if statement.otherwise:
                _walk(statement.otherwise, visit)
        elif isinstance(statement, While):
            _walk(statement.body, visit)


def _local_names(body: list[Node]) -> list[str]:
    names: list[str] = []
    _walk(body, lambda s: names.append(s.name) if isinstance(s, Let) else None)
    return names


def _may_return(statement: Node) -> bool:
    found = []
    _walk([statement], lambda s: found.append(s) if isinstance(s, Return) else None)
    return bool(found)


def compile_bandish(text: str) -> str:
    """Compile .bandish source to .sasm text (which `sargam compose` turns into a raga)."""
    return _Compiler(parse(text)).compile()
