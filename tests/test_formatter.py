from sargam.formatter import canonical, format_tempo, render
from sargam.lexer import parse


def test_canonical_drops_comments_and_layout():
    messy = "# hi\nRAAG Bhupali\ntempo 0.25 # slow\n---\nS R G D G,| S S P\n\n .D S' ,"
    assert canonical(parse(messy)) == (
        "raag bhupali\nsa C#4\ntempo 0.25\n---\nS R G D G ,\nS S P .D S' ,\n"
    )


def test_canonical_is_idempotent():
    text = canonical(parse("raag yaman\nsa Db4\n---\nS R , N' ,"))
    assert canonical(parse(text)) == text


def test_render_empty_program():
    assert render("malkauns", "C#4", 0.2, []) == "raag malkauns\nsa C#4\ntempo 0.2\n---\n"


def test_tempo_rounds_to_hundredths():
    assert format_tempo(0.2) == "0.2"
    assert format_tempo(0.123) == "0.12"
    assert format_tempo(1.0) == "1"
