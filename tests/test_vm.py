import pytest
from helpers import assemble

from sargam.decoder import decode
from sargam.errors import (
    DivisionByZero,
    InvalidChar,
    RuntimeLimitError,
    SargamRuntimeError,
    StackUnderflow,
)
from sargam.lexer import parse
from sargam.ragas import RAGAS
from sargam.vm import Machine, run


def execute(ops, raga="bhupali", input_text="", max_steps=10_000):
    return run(decode(parse(assemble(raga, ops))), input_text=input_text, max_steps=max_steps)


def final_stack(ops, raga="bhupali"):
    machine = Machine(decode(parse(assemble(raga, ops))))
    machine.run()
    return machine.stack


@pytest.mark.parametrize("raga", list(RAGAS))
def test_hello_in_every_raga(raga):
    ops = []
    for char in "Hi!\n":
        ops += [("push", ord(char)), "outc"]
    assert execute(ops, raga) == "Hi!\n"


@pytest.mark.parametrize(
    "ops, stack",
    [
        ([("push", 7), ("push", 3), "add"], [10]),
        ([("push", 7), ("push", 3), "sub"], [4]),
        ([("push", 7), ("push", 3), "mul"], [21]),
        ([("push", 7), ("push", 2), "div"], [3]),
        ([("push", 0), ("push", 7), "sub", ("push", 2), "div"], [-4]),  # floor division
        ([("push", 7), ("push", 3), "mod"], [1]),
        ([("push", 7), "dup"], [7, 7]),
        ([("push", 1), ("push", 2), "swap"], [2, 1]),
        ([("push", 1), ("push", 2), "over"], [1, 2, 1]),
        ([("push", 1), "pop"], []),
        ([("push", 42), ("push", 5), "store", ("push", 5), "load", ("push", 6), "load"], [42, 0]),
        (["nop"], []),
        ([("push", 0)], [0]),
    ],
)
def test_ops(ops, stack):
    assert final_stack(ops) == stack


def test_outn_and_negative():
    assert execute([("push", 0), ("push", 12), "sub", "outn"]) == "-12"


def test_countdown_loop():
    ops = [("push", 3), "loop", "dup", "outn", ("push", 1), "sub", "end", "pop"]
    assert execute(ops) == "321"


def test_loop_skipped_when_zero():
    ops = [("push", 0), "loop", ("push", 9), "outn", "end", "pop", ("push", 1), "outn"]
    assert execute(ops) == "1"


def test_nested_loops():
    # for i in 2..1: for j in 2..1: print j
    inner = [("push", 2), "loop", "dup", "outn", ("push", 1), "sub", "end", "pop"]
    ops = [("push", 2), "loop"] + inner + [("push", 1), "sub", "end", "pop"]
    assert execute(ops) == "2121"


def test_read_echoes_input_until_eof():
    # read; loop while c+1 != 0: print c, read again. EOF is -1.
    ops = [
        "read",
        ("push", 1),
        "add",
        "loop",
        ("push", 1),
        "sub",
        "outc",
        "read",
        ("push", 1),
        "add",
        "end",
    ]
    assert execute(ops, input_text="ok\n") == "ok\n"


def test_read_eof_is_minus_one():
    assert final_stack(["read"]) == [-1]


def test_underflow_points_at_phrase():
    with pytest.raises(StackUnderflow, match="'add' needs 2 value") as info:
        execute([("push", 1), "add"])
    assert info.value.line == 4


@pytest.mark.parametrize("op", ["div", "mod"])
def test_division_by_zero(op):
    with pytest.raises(DivisionByZero):
        execute([("push", 1), ("push", 0), op])


@pytest.mark.parametrize("value", [0x110000, 0xD800])
def test_invalid_char(value):
    with pytest.raises(InvalidChar):
        execute([("push", value), "outc"])


def test_negative_char():
    with pytest.raises(InvalidChar):
        execute([("push", 0), ("push", 1), "sub", "outc"])


def test_step_limit():
    with pytest.raises(RuntimeLimitError, match="stopped after 50 steps"):
        execute([("push", 1), "loop", "end"], max_steps=50)


def test_huge_numbers_are_refused():
    ops = [("push", 2)] + ["dup", "mul"] * 20
    with pytest.raises(SargamRuntimeError, match="larger than"):
        execute(ops)


def test_output_kept_when_error_happens():
    machine = Machine(decode(parse(assemble("bhupali", [("push", 65), "outc", "pop"]))))
    with pytest.raises(StackUnderflow):
        machine.run()
    assert "".join(machine.output) == "A"
