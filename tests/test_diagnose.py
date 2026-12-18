"""`sargam check` reports every problem at once, and misspellings get suggestions."""

import pytest

from sargam.assembler import assemble
from sargam.cli import main
from sargam.decoder import decode, diagnose
from sargam.errors import AssemblyError, BesurError, DecodeError, LexError
from sargam.lexer import parse

MANY = "raag bhupali\n---\nS R G D G ,\nS M P , S X R ,\nS D S S' ,\nG G , ,\nS D ,\n"


def test_every_problem_is_reported_in_order():
    problems = diagnose(MANY)
    assert [(type(p), p.line, p.col) for p in problems] == [
        (BesurError, 4, 3),  # M not in Bhupali
        (LexError, 4, 11),  # X is not a note
        (BesurError, 5, 7),  # leap of 5
        (DecodeError, 6, 3),  # 'G G' incomplete
        (LexError, 6, 7),  # empty phrase
        (DecodeError, 7, 1),  # loop never closed
    ]


def test_clean_program_has_no_problems():
    assert diagnose("raag yaman\n---\nS R G P G , G G D ,\n") == []


def test_header_problem_stops_checking():
    [problem] = diagnose("raag darbari\n---\nS M X ,\n")
    assert "unknown raga" in problem.message


def test_a_broken_phrase_does_not_cascade():
    # The bad token removes its whole phrase, so the following phrase is still judged on its own.
    problems = diagnose("raag bhupali\n---\nS X R , S R G ,\n")
    assert len(problems) == 1


def test_limit():
    body = "S M ,\n" * 80
    assert len(diagnose("raag bhupali\n---\n" + body, limit=50)) == 50


def test_strict_mode_still_stops_at_first_error():
    with pytest.raises(BesurError) as info:
        decode(parse("raag bhupali\n---\nS R ,\nS M ,\nS M ,\n"))
    assert info.value.line == 4


def test_check_cli_prints_all_and_counts(tmp_path, capsys):
    path = tmp_path / "many.sargam"
    path.write_text(MANY, encoding="utf-8")
    assert main(["check", str(path)]) == 1
    err = capsys.readouterr().err
    assert err.count("-->") == 6
    assert err.rstrip().endswith("6 problems found")


@pytest.mark.parametrize(
    "source, hint",
    [
        ("raag bhupaali\n---\n", "did you mean 'bhupali'?"),
        ("raga yaman\n---\n", "did you mean 'raag'?"),
        ("tonic C4\nraag yaman\n---\n", "did you mean 'sa'?"),
        ("tempoo 0.2\nraag yaman\n---\n", "did you mean 'tempo'?"),
        ("raag yaman\n---\nSa Re ,", "'Sa' is 'S'"),
        ("raag yaman\n---\nS dha ,", "'dha' is 'D'"),
    ],
)
def test_source_suggestions(source, hint):
    with pytest.raises(LexError) as info:
        parse(source)
    assert hint in info.value.hint


@pytest.mark.parametrize(
    "text, guess", [("pusj 1", "push"), ('prnt "x"', "print"), ("edif", "endif")]
)
def test_assembler_suggestions(text, guess):
    with pytest.raises(AssemblyError) as info:
        assemble(text)
    assert f"did you mean '{guess}'?" in info.value.hint


def test_no_suggestion_for_nonsense():
    with pytest.raises(AssemblyError) as info:
        assemble("xyzzy")
    assert info.value.hint.startswith("instructions:")
