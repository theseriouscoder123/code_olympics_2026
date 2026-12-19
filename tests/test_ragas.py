import pytest

from sargam.errors import BesurError, SargamError
from sargam.pitch import hz_to_midi, midi_to_hz, midi_to_name, parse_note_name
from sargam.ragas import RAGAS, get_raga, note_token


def test_registry_has_the_builtin_ragas():
    assert set(RAGAS) == {"bhupali", "malkauns", "yaman", "bhairav", "khamaj", "gaud-sarang"}


def test_bhupali_positions_match_spec_example():
    bhupali = get_raga("bhupali")
    # SPEC 6.1: S=0, R=1, G=2, P=3, D=4, S'=5, .D=-1
    assert bhupali.position(0, 0) == 0
    assert bhupali.position(9, 0) == 4
    assert bhupali.position(0, 1) == 5
    assert bhupali.position(9, -1) == -1


@pytest.mark.parametrize("raga", list(RAGAS.values()), ids=list(RAGAS))
def test_note_at_inverts_position(raga):
    for position in range(raga.lowest_position(), raga.highest_position() + 1):
        pc, octave = raga.note_at(position)
        assert raga.position(pc, octave) == position


def test_lookup_is_case_insensitive():
    assert get_raga(" Yaman ").name == "yaman"


def test_unknown_raga_is_clean_error():
    with pytest.raises(SargamError) as info:
        get_raga("darbari")
    assert "bhupali" in info.value.hint


def test_neighbours_for_besur_hints():
    bhupali = get_raga("bhupali")
    assert bhupali.neighbours(6) == [4, 7]  # tivra Ma -> G or P
    assert bhupali.neighbours(11) == [9, 0]  # Ni -> D or S (wraps)


def test_note_token_octave_marks():
    assert note_token(11, -1) == ".N"
    assert note_token(0, 1) == "S'"
    assert note_token(7, 0) == "P"


def test_pitch_names_round_trip():
    assert parse_note_name("C#4") == 61
    assert parse_note_name("Db4") == 61
    assert parse_note_name("A4") == 69
    assert parse_note_name("H4") is None
    assert midi_to_name(61) == "C#4"
    assert midi_to_hz(69) == 440.0
    assert round(hz_to_midi(277.18)) == 61


def test_error_render_points_at_column():
    source = "raag bhupali\n---\nS R M ,"
    err = BesurError("'M' is not in Raag Bhupali", line=3, col=5, hint="try 'G' or 'P'")
    text = err.render(source, "x.sargam")
    assert "besur: 'M' is not in Raag Bhupali" in text
    assert "x.sargam:3:5" in text
    assert " 3 | S R M ," in text
    assert "   |     ^" in text
    assert "hint: try 'G' or 'P'" in text
