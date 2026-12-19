"""Static stack analysis: stack bugs found before the program (and the music) runs."""

import random

import pytest
from test_bf import _random_bf

from sargam.analysis import analyze
from sargam.assembler import compose_source
from sargam.bf import bf_to_sasm
from sargam.cli import main
from sargam.decoder import decode
from sargam.errors import SargamWarning, StackError, StackUnderflow
from sargam.lexer import parse
from sargam.ragas import get_raga
from sargam.vm import Machine


def problems(sasm: str):
    return analyze(decode(parse(compose_source(sasm, get_raga("bhupali")))))


def messages(sasm: str) -> list[tuple[str, str]]:
    return [(type(p).__name__, p.message) for p in problems(sasm)]


@pytest.mark.parametrize(
    "sasm, expected",
    [
        ("add", [("StackError", "'add' needs 2 value(s) but the stack holds nothing here")]),
        (
            "push 1 add",
            [("StackError", "'add' needs 2 value(s) but the stack holds at most 1 here")],
        ),
        (
            "push 1 swap",
            [("StackError", "'swap' needs 2 value(s) but the stack holds at most 1 here")],
        ),
        (
            "push 1 loop push 2 end",
            [("SargamWarning", "each pass through this loop leaves the stack 1 deeper")],
        ),
        (
            "fn f pop ret call f",
            [("StackError", "'call' needs 1 value(s) but the stack holds nothing here")],
        ),
        ("fn g ret push 1 pop", [("SargamWarning", "function 0 is never called")]),
        (
            "push 3 loop push 1 sub dup end pop outn",
            [
                ("SargamWarning", "each pass through this loop leaves the stack 1 deeper"),
                (
                    "SargamWarning",
                    "'outn' needs 1 value(s) but the stack holds nothing on some paths here",
                ),
            ],
        ),
    ],
)
def test_finds_stack_bugs(sasm, expected):
    assert messages(sasm) == expected


@pytest.mark.parametrize(
    "sasm",
    [
        "push 1 push 2 add outn",
        "push 5 loop push 1 sub end pop",  # countdown: the body is stack-neutral
        'push 3 if print "y" endif',  # 'if' is a loop that never repeats: no balance warning
        'push 1 if print "a" else print "b" endif',
        "push 0 not outn push 4 push 4 eq outn",
        "fn sq dup mul ret push 3 call sq outn",
        "fn fact dup push 1 sub dup if call fact mul push 0 endif pop ret push 5 call fact outn",
        "read dup push 1 add loop pop outc read dup push 1 add end pop pop",  # cat
    ],
)
def test_correct_programs_are_clean(sasm):
    assert problems(sasm) == []


def test_every_example_is_clean():
    from pathlib import Path

    for path in sorted((Path(__file__).parent.parent / "examples").glob("*.sargam")):
        problems = analyze(decode(parse(path.read_text(encoding="utf-8"))))
        if path.name.startswith("quine"):
            # The quine drains its data with a loop that runs until it meets a 0 on the stack. The
            # analysis tracks depths, not values, so it rightly cannot prove the stack lasts; it may
            # warn, but must never call this correct program certainly broken.
            assert problems and all(isinstance(p, SargamWarning) for p in problems)
            assert problems[0].message == "each pass through this loop leaves the stack 1 shallower"
        else:
            assert problems == [], path.name


@pytest.mark.parametrize("seed", range(40))
def test_translated_brainfuck_is_clean(seed):
    code = _random_bf(random.Random(seed), 40)
    assert problems(bf_to_sasm(code)) == []


SOUP = ["push 1", "push 0", "push 3", "pop", "add", "sub", "dup", "swap", "over", "outn", "mul"]


def _random_sasm(rng: random.Random) -> str:
    parts, depth = [], 0
    for _ in range(rng.randint(1, 14)):
        roll = rng.random()
        if roll < 0.12:
            parts.append("loop")
            depth += 1
        elif roll < 0.24 and depth:
            parts.append("end")
            depth -= 1
        else:
            parts.append(rng.choice(SOUP))
    return " ".join(parts + ["end"] * depth)


@pytest.mark.parametrize("seed", range(300))
def test_stack_errors_are_never_false_alarms(seed):
    # Soundness: a phrase flagged "always fails" must really underflow whenever it is reached.
    sasm = _random_sasm(random.Random(seed))
    instructions = decode(parse(compose_source(sasm, get_raga("yaman"))))
    machine = Machine(instructions, max_steps=2_000)
    reached = set()
    try:
        while not machine.halted:
            reached.add(machine.ip)
            machine.step()
        failed_at = None
    except StackUnderflow:
        failed_at = machine.ip
    except Exception:  # other runtime errors (limits, division): fine, just stop
        failed_at = None
    for problem in analyze(instructions):
        if isinstance(problem, StackError):
            index = next(i for i, ins in enumerate(instructions) if ins.phrase.line == problem.line)
            assert index not in reached or index == failed_at, sasm


def test_check_cli_reports_warnings_without_failing(tmp_path, capsys):
    path = tmp_path / "w.sargam"
    path.write_text(compose_source("push 1 loop push 2 end", get_raga("yaman")), encoding="utf-8")
    assert main(["check", str(path)]) == 0
    captured = capsys.readouterr()
    assert "warning: each pass through this loop leaves the stack 1 deeper" in captured.err
    assert captured.out.strip().endswith("1 warning")


def test_check_cli_fails_on_stack_error(tmp_path, capsys):
    path = tmp_path / "e.sargam"
    path.write_text(compose_source("push 1 add", get_raga("yaman")), encoding="utf-8")
    assert main(["check", str(path)]) == 1
    assert "stack error: 'add' needs 2" in capsys.readouterr().err


def test_warnings_are_not_errors():
    assert issubclass(SargamWarning, Exception)
    assert not issubclass(SargamWarning, StackError)
