import pytest

from sargam.errors import BesurError
from sargam.grammar import check
from sargam.lexer import parse


def program(raga, body):
    return parse(f"raag {raga}\n---\n{body}\n")


@pytest.mark.parametrize(
    "raga, body",
    [
        ("bhupali", "S R G P D S' , .D S ,"),
        ("malkauns", "S g m d n S' ,"),
        ("yaman", "S R G M P D N ,"),
        ("bhairav", "S r G m P d N ,"),
    ],
)
def test_valid_phrases(raga, body):
    check(program(raga, body))


@pytest.mark.parametrize(
    "raga, body, bad",
    [
        ("bhupali", "S R M ,", "'M' (tivra Ma) is not in Raag Bhupali"),
        ("malkauns", "S G ,", "'G' (shuddha Ga) is not in Raag Malkauns"),
        ("yaman", "S m ,", "'m' (shuddha Ma) is not in Raag Yaman"),
        ("bhairav", "S R ,", "'R' (shuddha Re) is not in Raag Bhairav"),
    ],
)
def test_varjit_swar(raga, body, bad):
    with pytest.raises(BesurError, match=bad.replace("(", r"\(").replace(")", r"\)")):
        check(program(raga, body))


def test_varjit_hint_and_position():
    with pytest.raises(BesurError) as info:
        check(program("bhupali", "S R G ,\nP M ,"))
    err = info.value
    assert (err.line, err.col) == (4, 3)
    assert "'G' or 'P'" in err.hint


def test_leap_limit():
    with pytest.raises(BesurError, match="leap of 5 degrees from 'S' to 'S''") as info:
        check(program("bhupali", "S S' ,"))
    assert info.value.col == 3


def test_leap_of_four_is_allowed_and_octaves_count():
    check(program("bhupali", "S D , D S' ,"))  # 4 up, then 1 up across the octave
    with pytest.raises(BesurError, match="leap of 5"):
        check(program("yaman", ".N P ,"))


def test_no_grammar_across_phrase_boundary():
    check(program("bhupali", ".S , S' ,"))
