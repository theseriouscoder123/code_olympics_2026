"""Brainfuck translation: fixed programs plus differential tests against a reference interpreter."""

import random
from pathlib import Path

import pytest

from sargam.assembler import compose_source
from sargam.bf import bf_to_sasm, parse_bf
from sargam.cli import main
from sargam.decoder import decode
from sargam.errors import TranslationError
from sargam.lexer import parse
from sargam.ragas import RAGAS, get_raga
from sargam.vm import run


def run_bf_in_sargam(code: str, raga: str = "bhairav", input_text: str = "") -> str:
    source = compose_source(bf_to_sasm(code), get_raga(raga))
    return run(decode(parse(source)), input_text=input_text, max_steps=2_000_000)


def reference_bf(code: str, input_text: str = "", max_steps: int = 200_000) -> str | None:
    """A plain Brainfuck interpreter (8-bit wrapping cells, 0 at end of input, unbounded tape)."""
    jumps, stack = {}, []
    for i, c in enumerate(code):
        if c == "[":
            stack.append(i)
        elif c == "]":
            j = stack.pop()
            jumps[i], jumps[j] = j, i
    tape, ptr, pc, out, inp, steps = {}, 0, 0, [], list(input_text), 0
    while pc < len(code):
        steps += 1
        if steps > max_steps:
            return None  # too long to compare: skip
        c = code[pc]
        if c == ">":
            ptr += 1
        elif c == "<":
            ptr -= 1
        elif c == "+":
            tape[ptr] = (tape.get(ptr, 0) + 1) % 256
        elif c == "-":
            tape[ptr] = (tape.get(ptr, 0) - 1) % 256
        elif c == ".":
            out.append(chr(tape.get(ptr, 0)))
        elif c == ",":
            tape[ptr] = ord(inp.pop(0)) if inp else 0
        elif c == "[" and tape.get(ptr, 0) == 0:
            pc = jumps[pc]
        elif c == "]" and tape.get(ptr, 0) != 0:
            pc = jumps[pc]
        pc += 1
    return "".join(out)


@pytest.mark.parametrize("raga", list(RAGAS))
def test_hello_world_in_every_raga(raga):
    code = "++++++++[>+++++++++<-]>.<+++++[>++++++<-]>-.+++++++..+++."
    assert run_bf_in_sargam(code, raga) == "Hello"


def test_echo_until_end_of_input():
    assert run_bf_in_sargam(",[.,]", input_text="raga\n") == "raga\n"


def test_nested_loops():
    # 3 * 4 * 5 = 60 = '<', built with two nested loops
    code = "+++[>++++[>+++++<-]<-]>>."
    assert run_bf_in_sargam(code) == "<"


def test_cells_wrap_at_256():
    assert run_bf_in_sargam("-.") == chr(255)
    assert run_bf_in_sargam("-+.") == chr(0)


def test_tape_extends_left():
    assert run_bf_in_sargam("<<+++[>+++++++++++<-]>.") == "!"


def test_end_of_input_stores_zero():
    assert run_bf_in_sargam("+,.", input_text="") == chr(0)


def test_comments_are_ignored():
    assert run_bf_in_sargam("this prints A\n" + "+" * 65 + ". done") == "A"


def test_empty_program():
    assert run_bf_in_sargam("no commands at all") == ""


def test_runs_collapse():
    commands = parse_bf("+++>>--[-]")
    assert [(c.char, c.count) for c in commands] == [
        ("+", 3), (">", 2), ("-", 2), ("[", 1), ("-", 1), ("]", 1)
    ]  # fmt: skip


@pytest.mark.parametrize(
    "code, message, line, col",
    [
        ("+]", "']' without a matching '['", 1, 2),
        ("+\n[[]", "'[' is never closed", 2, 1),
    ],
)
def test_bracket_errors(code, message, line, col):
    with pytest.raises(
        TranslationError, match=message.replace("[", r"\[").replace("]", r"\]")
    ) as info:
        bf_to_sasm(code)
    assert (info.value.line, info.value.col) == (line, col)


def _random_bf(rng: random.Random, length: int) -> str:
    """A random balanced Brainfuck program; loops tend to terminate because '-' is common."""
    out, depth = [], 0
    for _ in range(length):
        choice = rng.choice("+++--><.[]")
        if choice == "[":
            out.append("[-")
            depth += 1
        elif choice == "]":
            if depth:
                out.append("]")
                depth -= 1
        else:
            out.append(choice)
    return "".join(out) + "]" * depth


@pytest.mark.parametrize(
    "seed",
    [seed if seed < 20 else pytest.param(seed, marks=pytest.mark.slow) for seed in range(80)],
)
def test_differential_against_reference_interpreter(seed):
    rng = random.Random(seed)
    while True:  # draw until the program halts; non-halting programs have nothing to compare
        code = _random_bf(rng, 40)
        expected = reference_bf(code, "xyz")
        if expected is not None:
            break
    raga = rng.choice(list(RAGAS))
    assert run_bf_in_sargam(code, raga, input_text="xyz") == expected


def test_bf_cli(tmp_path, capsys):
    path = tmp_path / "p.bf"
    path.write_text("+" * 66 + ".", encoding="utf-8")
    out = tmp_path / "p.sargam"
    assert main(["bf", str(path), "--raag", "malkauns", "-o", str(out)]) == 0
    assert main(["run", str(out)]) == 0
    assert capsys.readouterr().out == "B"
    assert main(["bf", str(path), "--raag", "malkauns", "--sasm"]) == 0
    assert "dup load push 66 add" in capsys.readouterr().out


def test_bf_cli_bracket_error(tmp_path, capsys):
    path = tmp_path / "bad.bf"
    path.write_text("++\n+]", encoding="utf-8")
    assert main(["bf", str(path), "--raag", "yaman"]) == 1
    err = capsys.readouterr().err
    assert "brainfuck error: ']' without a matching '['" in err and "bad.bf:2:2" in err


# ---------------------------------------------------------------------------------------------
# The other direction: a Brainfuck interpreter written in Bandish, running as a raga
# ---------------------------------------------------------------------------------------------

INTERPRETER = Path(__file__).resolve().parent.parent / "examples" / "bf_interpreter_malkauns.sargam"


@pytest.fixture(scope="module")
def interpreter():
    from sargam.lexer import parse as parse_sargam

    return decode(parse_sargam(INTERPRETER.read_text(encoding="utf-8")))


@pytest.mark.parametrize("seed", range(25))
def test_interpreter_in_sargam_matches_reference(interpreter, seed):
    rng = random.Random(1000 + seed)
    while True:
        code = _random_bf(rng, 30)
        expected = reference_bf(code, "xyz")
        if expected is not None:
            break
    assert run(interpreter, input_text=f"{code}!xyz") == expected


@pytest.mark.parametrize(
    "program, output",
    [("]", "unmatched ] at command 0\n"), ("[[]", "unmatched [\n"), (",[.,]!", "")],
)
def test_interpreter_in_sargam_edge_cases(interpreter, program, output):
    assert run(interpreter, input_text=program) == output
