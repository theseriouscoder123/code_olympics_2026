import pytest

from sargam.assembler import assemble, compose_source
from sargam.decoder import Op, decode
from sargam.errors import AssemblyError
from sargam.lexer import parse
from sargam.ragas import RAGAS, get_raga
from sargam.vm import Machine

RAGA_NAMES = list(RAGAS)


def run_sasm(text, raga="bhupali", input_text=""):
    source = compose_source(text, get_raga(raga))
    machine = Machine(decode(parse(source)), input_text=input_text, max_steps=200_000)
    machine.run()
    return "".join(machine.output), machine.stack


@pytest.mark.parametrize("raga", RAGA_NAMES)
def test_hello_in_every_raga(raga):
    assert run_sasm('print "Hello, World!\\n"', raga) == ("Hello, World!\n", [])


@pytest.mark.parametrize("raga", RAGA_NAMES)
def test_composed_output_is_grammatical_and_decodes_to_same_ops(raga):
    text = "push 1234 push 0 push 4 loop dup outn push 1 sub end pop pop pop nop read pop"
    source = compose_source(text, get_raga(raga))
    decoded = [(i.op, i.operand) for i in decode(parse(source))]
    expected = [(i.op, i.operand) for i in assemble(text)]
    assert decoded == expected + [(Op.NOP, None)]  # the closing cadence on Sa


@pytest.mark.parametrize("raga", RAGA_NAMES)
def test_every_composition_ends_on_sa(raga):
    source = compose_source('print "x" push 7', get_raga(raga))
    assert source.endswith("\nS ,\n") or source.endswith("\nS' ,\n") or source.endswith("\n.S ,\n")


def test_push_variants():
    assert run_sasm("push 'A' push -7 push 0 push '\\n'")[1] == [65, -7, 0, 10]


@pytest.mark.parametrize("value, expected", [(0, 1), (5, 0), (-3, 0)])
def test_not(value, expected):
    assert run_sasm(f"push {value} not")[1] == [expected]


@pytest.mark.parametrize("a, b, expected", [(4, 4, 1), (4, 5, 0)])
def test_eq(a, b, expected):
    assert run_sasm(f"push {a} push {b} eq")[1] == [expected]


def test_neg():
    assert run_sasm("push 9 neg")[1] == [-9]


def test_variables():
    out, stack = run_sasm("push 3 set x push 4 set y get x get y mul outn get x")
    assert (out, stack) == ("12", [3])


@pytest.mark.parametrize("cond, expected", [(1, "yes"), (0, ""), (-2, "yes")])
def test_if_endif(cond, expected):
    assert run_sasm(f'push 7 push {cond} if print "yes" endif') == (expected, [7])


@pytest.mark.parametrize("cond, expected", [(1, "T"), (0, "F")])
def test_if_else(cond, expected):
    assert run_sasm(f'push 7 push {cond} if print "T" else print "F" endif') == (expected, [7])


def test_nested_if_else_inside_loop():
    text = """
    push 4 loop                     # counts 4..1
      dup push 2 mod
      if print "o" else
        dup push 4 eq if print "four" else print "e" endif
      endif
      push 1 sub
    end pop
    """
    assert run_sasm(text) == ("fouroeo", [])


def test_melody_stays_in_range_and_prefers_madhya():
    source = compose_source('print "smooth"', get_raga("yaman"))
    body = source.split("---\n")[1]
    marks = body.count("'") + body.count(".")
    assert marks < len(body.split()) // 4  # mostly middle octave


@pytest.mark.parametrize(
    "text, message, line, col",
    [
        ("push", "'push' needs a number", 1, 1),
        ("push x", "'push' needs a number", 1, 1),
        ("print 5", "'print' needs a \"string\"", 1, 1),
        ('print ""', "non-empty", 1, 7),
        ('print "abc', "unterminated string", 1, 7),
        ("dup\n  jump", "unknown instruction 'jump'", 2, 3),
        ("push 1 @", "'@' is not a mnemonic", 1, 8),
        ("42", "42 is not an instruction", 1, 1),
        ('"hi"', "is not an instruction", 1, 1),
        ("loop", "'loop' is never closed", 1, 1),
        ("end", "'end' does not match", 1, 1),
        ("if loop endif end", "'endif' does not match", 1, 9),
        ("else", "'else' does not match", 1, 1),
        ("if else else endif", "second 'else'", 1, 9),
        ("set dup", "is an instruction, not a variable", 1, 5),
        ("get", "needs a variable name", 1, 1),
        ('print "a\\qb"', "unknown escape", 1, 9),
    ],
)
def test_errors(text, message, line, col):
    with pytest.raises(AssemblyError, match=message.replace("(", r"\(")) as info:
        assemble(text)
    assert (info.value.line, info.value.col) == (line, col)


def test_variable_named_like_block_keyword_is_rejected():
    with pytest.raises(AssemblyError):
        assemble("set loop")


def test_comments_and_case():
    assert [i.op for i in assemble("DUP # comment\nPop")] == [Op.DUP, Op.POP]
