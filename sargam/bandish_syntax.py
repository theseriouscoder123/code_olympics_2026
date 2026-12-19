"""The front end of Bandish: tokens, the syntax tree, and a recursive-descent parser.

Kept apart from code generation (`sargam.bandish`) so each half can be read on its own: this module
knows what a bandish *says*; the compiler decides how a stack machine *does* it. Every error carries
the line and column of the token that caused it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sargam.errors import SargamError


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
