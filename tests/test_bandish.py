"""Bandish, the high-level language: compiled to .sasm, composed into a raga, run on the VM."""

import random

import pytest

from sargam.analysis import analyze
from sargam.assembler import compose_source
from sargam.bandish import CompileError, compile_bandish, parse
from sargam.cli import main
from sargam.decoder import decode
from sargam.lexer import parse as parse_sargam
from sargam.ragas import RAGAS, get_raga
from sargam.vm import run


def execute(source: str, raga: str = "yaman", input_text: str = "") -> str:
    sargam = compose_source(compile_bandish(source), get_raga(raga))
    return run(decode(parse_sargam(sargam)), input_text=input_text)


@pytest.mark.parametrize(
    "source, output",
    [
        ('println("hi")', "hi\n"),
        ("print(1 + 2 * 3, (1 + 2) * 3)", "79"),
        ("print(7 / 2, -7 / 2, 7 % 3, -7 % 3)", "3-41" + "2"),
        ("print(-3, - -3)", "-33"),
        ("print(2 < 3, 3 < 2, 2 <= 2, 3 >= 4, 5 > 1, 1 == 1, 1 != 1)", "1010110"),
        ("print(1 and 0, 1 or 0, not 5, not 0, 2 and 3)", "01011"),
        ("let x = 4 x = x * x print(x)", "16"),
        ("let c = 'A' putc(c + 2)", "C"),
        ("if 0 { print(1) } elif 0 { print(2) } else { print(3) }", "3"),
        ("if 0 { print(1) } elif 7 { print(2) } else { print(3) }", "2"),
        ("let i = 0 while i < 4 { print(i) i = i + 1 }", "0123"),
        ("array a[3] a[0] = 5 a[2] = a[0] * 2 print(a[0], a[1], a[2])", "5010"),
        ("fn add(a, b) { return a + b } print(add(2, 3))", "5"),
        ("fn f(n) { return } print(f(1))", "0"),
        (
            "fn sign(n) { if n < 0 { return -1 } if n > 0 { return 1 } return 0 } "
            "print(sign(-9), sign(0), sign(4))",
            "-101",
        ),
        ("let g = 10 fn bump() { g = g + 1 return g } bump() print(bump(), g)", "1212"),
        (
            "fn fib(n) { if n < 2 { return n } return fib(n - 1) + fib(n - 2) } print(fib(15))",
            "610",
        ),
        (
            "fn first(n) { let i = 0 while 1 { if i * i > n { return i } i = i + 1 } } "
            "print(first(50))",
            "8",
        ),
        ("let c = read() while c != -1 { putc(c) c = read() }", "abc"),
    ],
)
def test_programs(source, output):
    assert execute(source, input_text="abc") == output


def test_locals_are_private_to_each_call():
    # A recursive function's locals must not be clobbered by the call it makes.
    source = 'fn f(n) { let mine = n * 10 if n > 0 { f(n - 1) } print(mine, " ") } f(3)'
    assert execute(source) == "0 10 20 30 "


@pytest.mark.parametrize("raga", list(RAGAS))
def test_every_raga(raga):
    assert execute("fn sq(x) { return x * x } println(sq(12))", raga) == "144\n"


def _random_expression(rng: random.Random, depth: int = 0) -> tuple[str, str]:
    """A random expression as (Bandish source, the same meaning in Python)."""
    if depth > 3 or rng.random() < 0.3:
        number = str(rng.randint(0, 30))
        return number, number
    if rng.random() < 0.15:
        source, python = _random_expression(rng, depth + 1)
        return f"(-{source})", f"(-{python})"
    (left, py_left), (right, py_right) = (_random_expression(rng, depth + 1) for _ in range(2))
    op = rng.choice(["+", "-", "*", "/", "%", "<", "<=", ">", ">=", "==", "!=", "and", "or"])
    source = f"({left} {op} {right})"
    if op in ("and", "or"):  # Bandish logic gives 1 or 0
        return source, f"int(bool({py_left}) {'&' if op == 'and' else '|'} bool({py_right}))"
    py_op = {"/": "//"}.get(op, op)
    return source, f"int({py_left} {py_op} {py_right})"


@pytest.mark.parametrize("seed", range(120))
def test_expressions_match_python(seed):
    rng = random.Random(seed)
    while True:
        source, python = _random_expression(rng)
        try:
            expected = eval(python, {}, {})  # noqa: S307 - test-only, generated above
        except ZeroDivisionError:
            continue
        break
    assert execute(f"print({source})") == str(expected), source


def test_compiled_programs_pass_static_analysis():
    source = "fn f(a, b) { while a > b { a = a - b } return a } println(f(100, 7))"
    sargam = compose_source(compile_bandish(source), get_raga("bhupali"))
    assert analyze(decode(parse_sargam(sargam))) == []


@pytest.mark.parametrize(
    "source, message, line, col",
    [
        ("print(x)", "unknown name 'x'", 1, 7),
        ("let total = 1 print(totl)", "did you mean 'total'?", 1, 21),
        ("let a = 1 let a = 2", "'a' is declared twice", 1, 11),
        ("fn f() { return 1 } fn f() { return 2 }", "function 'f' is defined twice", 1, 21),
        ("fn f(a, a) { return a }", "parameter 'a' appears twice", 1, 9),
        ("fn f(a) { return a } f(1, 2)", "'f' takes 1 argument, got 2", 1, 22),
        ("g()", "unknown name 'g'", 1, 1),
        ("return 1", "'return' outside a function", 1, 1),
        ('let s = "text"', "a string can only be printed", 1, 9),
        ("let x = print(1)", "'print' gives no value", 1, 9),
        ("1 + 2", "this expression does nothing on its own", 1, 1),
        ("if 1 { print(1)", "this block is never closed", 1, 16),
        ("let x = (1 + 2", "expected ')'", 1, 15),
        ("array a[0]", "an array size must be a positive whole number", 1, 9),
        ("array a[2] a[5] = 1", "index 5 is outside 'a' (size 2)", 1, 14),
        ("array a[2] print(a)", "'a' is an array", 1, 18),
        ("let x = 1 $ 2", "unexpected character '$'", 1, 11),
        ("while 1 { fn f() { return 1 } }", "'fn' is only allowed at the top level", 1, 11),
        ('print("\\q")', "unknown escape", 1, 8),
        ("let", "expected a variable name", 1, 4),
    ],
)
def test_errors_have_locations(source, message, line, col):
    with pytest.raises(CompileError) as info:
        compile_bandish(source)
    error = info.value
    assert message in error.message or message in (error.hint or "")
    assert (error.line, error.col) == (line, col)


def test_parse_builds_functions_and_statements():
    module = parse("fn f(a) { return a } let x = f(1)")
    assert list(module.functions) == ["f"]
    assert len(module.statements) == 1


def test_compose_cli_compiles_bandish(tmp_path, capsys):
    source = tmp_path / "p.bandish"
    source.write_text('println("ok ", 6 * 7)', encoding="utf-8")
    out = tmp_path / "p.sargam"
    assert main(["compose", str(source), "--raag", "malkauns", "-o", str(out)]) == 0
    assert main(["run", str(out)]) == 0
    assert capsys.readouterr().out == "ok 42\n"
    assert main(["compose", str(source), "--raag", "malkauns", "--sasm"]) == 0
    assert 'print "ok "' in capsys.readouterr().out


def test_compose_cli_reports_bandish_errors(tmp_path, capsys):
    source = tmp_path / "bad.bandish"
    source.write_text("let x = 1\nprintln(y)\n", encoding="utf-8")
    assert main(["compose", str(source), "--raag", "yaman"]) == 1
    err = capsys.readouterr().err
    assert "bandish error: unknown name 'y'" in err
    assert "bad.bandish:2:9" in err
