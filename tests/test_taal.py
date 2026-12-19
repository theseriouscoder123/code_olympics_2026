"""Taal: the header, the rhythm grid, the tabla, recognising the taal, and landing on sam."""

import numpy as np
import pytest

from helpers import EXAMPLES_DIR
from sargam.assembler import compose_source
from sargam.audio.channel import Room
from sargam.audio.roundtrip import verify
from sargam.audio.synth import render
from sargam.cli import main
from sargam.decoder import decode, diagnose
from sargam.errors import LexError, SargamWarning
from sargam.formatter import canonical
from sargam.lexer import parse
from sargam.ragas import get_raga
from sargam.taal import TAALS, get_taal, matra_positions, padding, rest_matras
from sargam.vm import run

HELLO_SASM = (EXAMPLES_DIR / "hello.sasm").read_text(encoding="utf-8")


def with_taal(text: str, taal: str) -> str:
    return text.replace("\n---\n", f"\ntaal {taal}\n---\n", 1)


def test_every_taal_has_a_distinct_bayan_pattern():
    patterns = [taal.bayan for taal in TAALS.values()]
    assert len(set(patterns)) == len(patterns)
    assert all(any(p) and not all(p) for p in patterns)
    assert get_taal("teentaal").beats == 16 and get_taal("Rupak").beats == 7


def test_header_is_optional_canonical_and_checked():
    text = "raag bhupali\ntala Teentaal\n---\nS R G ,\n"
    with pytest.raises(LexError, match="unknown header key 'tala'"):
        parse(text)
    program = parse("raag bhupali\ntaal Teentaal\n---\nS R G ,\n")
    assert program.header.taal is get_taal("teentaal")
    assert "tempo 0.2\ntaal teentaal\n---" in canonical(program)
    with pytest.raises(LexError, match="unknown taal 'tinetaal'") as error:
        parse("raag bhupali\ntaal tinetaal\n---\nS R G ,\n")
    assert "did you mean 'teentaal'" in error.value.hint


def test_rests_are_whole_matras_and_the_grid_is_kept():
    assert rest_matras(0.2) == 1 and rest_matras(0.1) == 2 and rest_matras(1.0) == 1
    assert matra_positions([3, 2], 0.2) == [[0, 1, 2], [4, 5]]
    program = parse(with_taal((EXAMPLES_DIR / "hello_bhupali.sargam").read_text("utf-8"), "dadra"))
    plain = parse((EXAMPLES_DIR / "hello_bhupali.sargam").read_text("utf-8"))
    taal_audio, _ = render(program)
    plain_audio, _ = render(plain)
    assert np.array_equal(taal_audio[:, 0], plain_audio[:, 0])  # at 0.2 s a rest is one matra
    assert not np.array_equal(taal_audio[:, 1], plain_audio[:, 1])  # the tabla joins the drone


@pytest.mark.parametrize("taal", list(TAALS))
def test_padding_lands_on_sam(taal):
    for tempo in (0.1, 0.2, 0.5):
        for position in range(40):
            pads = padding(position, get_taal(taal), tempo)
            used = sum(length + rest_matras(tempo) for length in pads)
            assert (position + used) % get_taal(taal).beats == 0


@pytest.mark.parametrize("taal", list(TAALS))
def test_composed_programs_end_on_sam_and_keep_their_meaning(taal):
    source = compose_source(HELLO_SASM, get_raga("yaman"), taal=get_taal(taal))
    assert not any(isinstance(p, SargamWarning) for p in diagnose(source))
    assert run(decode(parse(source))) == "Hello, World!\n"


def test_missing_sam_is_a_warning():
    source = with_taal((EXAMPLES_DIR / "hello_bhupali.sargam").read_text("utf-8"), "rupak")
    warnings = [p for p in diagnose(source) if isinstance(p, SargamWarning)]
    assert len(warnings) == 1 and "not on sam" in warnings[0].message


@pytest.mark.parametrize(
    "taal",
    [t if t in ("teentaal", "rupak") else pytest.param(t, marks=pytest.mark.slow) for t in TAALS],
)
def test_listen_recognises_every_taal(taal):
    source = compose_source(HELLO_SASM, get_raga("bhupali"), taal=get_taal(taal))
    result = verify(source)
    assert result.identical, result.first_difference()


def test_listen_never_invents_a_taal():
    for name in ("countdown_malkauns",):
        text = (EXAMPLES_DIR / f"{name}.sargam").read_text(encoding="utf-8")
        assert "taal" not in verify(text).recovered


@pytest.mark.slow
@pytest.mark.parametrize("taal", ["teentaal", "rupak", "dadra"])
def test_taal_through_the_air(taal):
    source = compose_source(HELLO_SASM, get_raga("malkauns"), taal=get_taal(taal))
    result = verify(source, room=Room())
    assert result.identical, result.first_difference()


def test_cli_taals_and_compose(tmp_path, capsys):
    assert main(["taals"]) == 0
    assert "X dha dhin dhin dha" in capsys.readouterr().out
    sasm = tmp_path / "hello.sasm"
    sasm.write_text(HELLO_SASM, encoding="utf-8")
    out = tmp_path / "hello.sargam"
    args = ["compose", str(sasm), "--raag", "bhairav", "--taal", "jhaptaal", "-o", str(out)]
    assert main(args) == 0
    assert "taal jhaptaal" in out.read_text(encoding="utf-8")
    assert main(["compose", str(sasm), "--raag", "bhairav", "--taal", "teental"]) == 1
    assert "did you mean 'teentaal'" in capsys.readouterr().err


def test_a_drum_stroke_in_a_rest_is_not_a_note(tmp_path):
    # In teentaal a bayan stroke lands in a phrase rest on top of a drone pluck: in a mono mix it
    # briefly sounds as loud as a note. The prelude shows how long real notes last.
    from sargam.formatter import render as render_source
    from test_roundtrip import round_trip

    program = parse((EXAMPLES_DIR / "hello_gaud-sarang.sargam").read_text(encoding="utf-8"))
    phrases = [[(n.pc, n.octave) for n in phrase.notes] for phrase in program.phrases]
    text = render_source("gaud-sarang", "C#4", 0.2, phrases, "teentaal")
    mono = lambda s: np.round(s.astype(float).mean(axis=1)).astype(np.int16)  # noqa: E731
    assert round_trip(text, tmp_path, transform=mono) == text
