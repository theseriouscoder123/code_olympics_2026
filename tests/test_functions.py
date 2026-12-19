"""Functions: `fn n ... ret` defines, `call n` runs. Sustained note (three alike), then a move."""

import pytest
from helpers import source

from sargam.assembler import assemble, compose_source
from sargam.decoder import Op, decode, decode_phrase, diagnose
from sargam.disasm import disassemble
from sargam.errors import AssemblyError, DecodeError, RuntimeLimitError
from sargam.lexer import parse
from sargam.ragas import RAGAS, get_raga
from sargam.vm import MAX_CALL_DEPTH, run

FACTORIAL = """
fn fact                 # n -> n!
  dup push 1 sub
  dup if
    call fact mul push 0
  endif
  pop
ret
push 10 call fact outn
"""


def program(text, raga="bhupali"):
    return decode(parse(compose_source(text, get_raga(raga))))


@pytest.mark.parametrize("raga", list(RAGAS))
def test_recursion_in_every_raga(raga):
    assert run(program(FACTORIAL, raga)) == "3628800"


def test_sustained_note_phrases():
    # Bhupali: S S S G = fn (+2), G G G R = ret (-1), S S S R = call (+1); digits follow like push.
    body = "S S S G R , G G G R , S S S R R , S S S R ,"
    program = parse(source("bhupali", body))
    raga = program.header.raga
    ops = [(i.op, i.operand) for i in map(lambda p: decode_phrase(p, raga), program.phrases)]
    assert ops == [(Op.FN, 1), (Op.RET, None), (Op.CALL, 1), (Op.CALL, 0)]


def test_definition_is_skipped_until_called():
    text = 'fn f print "in f" ret print "main " call f call f'
    assert run(program(text)) == "main in fin f"


def test_functions_can_be_called_before_they_are_defined():
    assert run(program('call later fn later print "ok" ret')) == "ok"


def test_runaway_recursion_stops_cleanly():
    with pytest.raises(RuntimeLimitError, match=f"more than {MAX_CALL_DEPTH:,} nested calls"):
        run(program("fn f call f ret call f"))


@pytest.mark.parametrize(
    "body, message",
    [
        ("S S S R ,", "there is no function 0"),
        ("G G G R ,", "'ret' outside a function"),
        ("S S S G , S S S G ,", "functions cannot be defined inside a function"),
        ("S S S G , G G G R , S S S G , G G G R ,", "function 0 is defined twice"),
        ("S S S G ,", "function is never closed with 'ret'"),
        ("S D , S S S G , D S , G G G R ,", "'end' without a matching 'loop'"),
        ("S S S G , S D , G G G R ,", "'loop' is not closed before 'ret'"),
        ("S S S P ,", "step of +3 degrees has no instruction here"),
    ],
)
def test_structure_errors(body, message):
    problems = diagnose(source("bhupali", body))
    assert message in [p.message for p in problems]
    with pytest.raises(DecodeError):
        decode(parse(source("bhupali", body)))


@pytest.mark.parametrize(
    "text, message",
    [
        ("call nowhere", "there is no function 'nowhere'"),
        ("fn fact ret call fcat", "did you mean 'fact'?"),
        ("fn f ret fn f ret", "function 'f' is defined twice"),
        ("push 1 loop fn f ret end", "functions cannot be defined inside"),
        ("fn f fn g ret ret", "functions cannot be defined inside"),
        ("fn f push 1 loop ret", "does not match"),
        ("fn f", "'fn' is never closed"),
        ("ret", "does not match"),
        ("fn loop ret", "is an instruction, not a function name"),
        ("call", "needs a function name"),
    ],
)
def test_assembler_errors(text, message):
    with pytest.raises(AssemblyError) as info:
        assemble(text)
    assert message in info.value.message or message in (info.value.hint or "")


def test_disassembly_names_and_indents_functions():
    text = disassemble(program("fn twice dup add ret push 4 call twice outn"))
    assert text == "fn f0\n  dup\n  add\nret\npush 4\ncall f0\nouten\n".replace("outen", "outn")
    assert run(program(text)) == "8"
