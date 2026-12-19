import pytest
from helpers import phrase_for_steps, source

from sargam.decoder import OP_TO_STEPS, OPERAND_OPS, Op, decode, decode_phrase
from sargam.errors import BesurError, DecodeError
from sargam.lexer import parse
from sargam.ragas import RAGAS

RAGA_NAMES = list(RAGAS)
ALL_OPS = list(Op)


def decode_body(raga, body):
    return decode(parse(source(raga, body)))


@pytest.mark.parametrize("raga", RAGA_NAMES)
@pytest.mark.parametrize("op", ALL_OPS, ids=lambda op: op.value)
def test_every_op_in_every_raga(raga, op):
    # One phrase at a time: whole programs also need matching loops and defined functions.
    moves = list(OP_TO_STEPS[op])
    program = parse(source(raga, phrase_for_steps(raga, 5, moves) + " ,"))
    instruction = decode_phrase(program.phrases[0], program.header.raga)
    assert instruction.op is op
    if op in OPERAND_OPS:
        assert instruction.operand == 0  # no digits -> 0


@pytest.mark.parametrize("raga", RAGA_NAMES)
def test_loop_and_end_match(raga):
    loop = phrase_for_steps(raga, 5, [4])
    end = phrase_for_steps(raga, 5, [-4])
    nop = phrase_for_steps(raga, 5, [])
    instructions = decode_body(raga, f"{loop} , {loop} , {nop} , {end} , {end} ,")
    assert [i.target for i in instructions] == [4, 3, None, 1, 0]


def test_push_digits_spec_example():
    # SPEC 6.3: in Bhupali 72 = G D G, phrase S R G D G
    [instruction] = decode_body("bhupali", "S R G D G ,")
    assert (instruction.op, instruction.operand) == (Op.PUSH, 72)


def test_push_digits_ignore_octave():
    [instruction] = decode_body("bhupali", "S R .D S ,")  # .D=4, S=0 -> 20
    assert instruction.operand == 20


def test_same_shape_same_meaning_in_every_raga():
    ops = {
        name: [i.op for i in decode_body(name, phrase_for_steps(name, 3, [0, 3]))] for name in RAGAS
    }
    assert set(map(tuple, ops.values())) == {(Op.OUTC,)}


def test_non_digit_note_in_seven_note_raga():
    with pytest.raises(DecodeError, match="'D' is not a digit in Raag Yaman") as info:
        decode_body("yaman", "S R D ,")
    assert info.value.col == 5
    assert "S R G M P" in info.value.hint


def test_extra_notes_after_op():
    with pytest.raises(DecodeError, match="'add' takes no operand") as info:
        decode_body("bhupali", "S G P D ,")
    assert info.value.col == 5
    assert "'P D'" in info.value.hint


def test_repeat_needs_third_note():
    with pytest.raises(DecodeError, match="incomplete"):
        decode_body("bhupali", "S S ,")


def test_repeat_op_takes_no_operand():
    with pytest.raises(DecodeError, match="'dup' takes no operand"):
        decode_body("bhupali", "S S R G ,")


def test_unmatched_end():
    with pytest.raises(DecodeError, match="'end' without a matching 'loop'") as info:
        decode_body("bhupali", "S R , D S ,")
    assert (info.value.col, info.value.length) == (7, 3)


def test_unclosed_loop():
    with pytest.raises(DecodeError, match="'loop' is never closed"):
        decode_body("bhupali", "S D , S D , D S ,")


def test_decode_runs_grammar_first():
    with pytest.raises(BesurError):
        decode_body("bhupali", "S M ,")
