import pytest

from sargam.errors import LexError
from sargam.lexer import DEFAULT_TEMPO, parse

HEADER = "raag bhupali\n---\n"


def notes(program):
    return [[(n.pc, n.octave) for n in phrase.notes] for phrase in program.phrases]


def test_minimal_program():
    program = parse(HEADER + "S R G D G ,\n")
    assert program.header.raga.name == "bhupali"
    assert program.header.sa == "C#4"
    assert program.header.tempo == DEFAULT_TEMPO
    assert notes(program) == [[(0, 0), (2, 0), (4, 0), (9, 0), (4, 0)]]


def test_every_token_and_octave_mark():
    program = parse(HEADER + "S r R g G m M P d D n N , .N S' ,")
    assert [n.pc for n in program.phrases[0].notes] == list(range(12))
    assert notes(program)[1] == [(11, -1), (0, 1)]


def test_positions_are_one_based():
    program = parse(HEADER + "S R ,\n  .D P ,")
    first, second = program.phrases
    assert (first.notes[1].line, first.notes[1].col) == (3, 3)
    assert (second.notes[0].line, second.notes[0].col) == (4, 3)


def test_comments_bars_and_commas_without_spaces():
    program = parse("# hello\nraag Bhupali # comment\n---\nS R,| G P , # trailing\n# full line\nD")
    assert notes(program) == [[(0, 0), (2, 0)], [(4, 0), (7, 0)], [(9, 0)]]


def test_header_options_and_crlf():
    program = parse("raag yaman\r\nsa Db4\r\ntempo 0.25\r\n---\r\nS ,\r\n")
    assert program.header.raga.name == "yaman"
    assert program.header.sa == "C#4"  # canonical sharp spelling
    assert program.header.tempo == 0.25


def test_empty_body_is_a_program_with_no_phrases():
    assert parse(HEADER).phrases == ()


@pytest.mark.parametrize(
    "body, col, hint_part",
    [
        ("S s ,", 3, "no komal"),
        ("S X ,", 3, "notes are"),
        ("..S ,", 1, "three octaves"),
        ("S'' ,", 1, "three octaves"),
    ],
)
def test_bad_tokens(body, col, hint_part):
    with pytest.raises(LexError) as info:
        parse(HEADER + body)
    assert (info.value.line, info.value.col) == (3, col)
    assert hint_part in info.value.hint


def test_both_octave_marks():
    with pytest.raises(LexError, match="both lower"):
        parse(HEADER + ".S' ,")


def test_empty_phrase():
    with pytest.raises(LexError, match="empty phrase") as info:
        parse(HEADER + "S R , ,")
    assert info.value.col == 7


@pytest.mark.parametrize(
    "source, message",
    [
        ("", "missing '---'"),
        ("raag bhupali\nS R ,", "missing '---'"),
        ("---\nS ,", "must name a raga"),
        ("raag darbari\n---\n", "unknown raga"),
        ("raag bhupali\nraag yaman\n---\n", "given twice"),
        ("raag bhupali\nkey C\n---\n", "unknown header key"),
        ("raag\n---\n", "needs a value"),
        ("raag bhupali\nsa H4\n---\n", "not a note name"),
        ("raag bhupali\nsa C7\n---\n", "outside the playable range"),
        ("raag bhupali\ntempo fast\n---\n", "tempo"),
        ("raag bhupali\ntempo 0\n---\n", "tempo"),
        ("raag bhupali\ntempo nan\n---\n", "tempo"),
    ],
)
def test_header_errors(source, message):
    with pytest.raises(LexError, match=message):
        parse(source)


def test_unknown_raga_points_at_value():
    with pytest.raises(LexError) as info:
        parse("raag  darbari\n---\n")
    assert (info.value.line, info.value.col, info.value.length) == (1, 7, 7)


def test_sharp_in_sa_is_not_a_comment():
    program = parse("raag bhupali\nsa C#4 # tonic\n---\n")
    assert program.header.sa == "C#4"
    assert parse("raag bhupali\nsa F#3\n---\n").header.sa == "F#3"
