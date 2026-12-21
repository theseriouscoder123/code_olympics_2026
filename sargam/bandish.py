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

Parsing lives in `sargam.bandish_syntax`; this module is the code generator.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from sargam.bandish_syntax import (
    BUILTINS,
    ArrayDecl,
    Assign,
    Binary,
    Call,
    CompileError,
    ExprStmt,
    Function,
    If,
    Index,
    Let,
    Module,
    Node,
    Num,
    Return,
    Text,
    Unary,
    Var,
    While,
    parse,
)

__all__ = ["CompileError", "compile_bandish", "parse"]

FRAME_POINTER = 0  # memory address holding the current frame's top
FRAME_BASE = 3125  # 5**5: frames start here; globals and arrays must fit below it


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
    try:
        return _Compiler(parse(text)).compile()
    except RecursionError:
        # Parser and compiler recurse once per nesting level; Python's stack runs out long before
        # any program a person would write, so report it instead of crashing.
        raise CompileError(
            "the program nests too deeply to compile",
            hint="flatten deeply nested brackets, ifs or loops (about 150 levels always compile)",
        ) from None
