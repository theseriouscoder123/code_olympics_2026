"""The visual score: one drawn note per performed note, instruction labels, taal marks, and a
recording's spectrogram with what `listen` heard."""

import base64
import re
import struct
import zlib

from helpers import EXAMPLES_DIR
from sargam.audio.synth import render
from sargam.audio.wavfile import write_wav
from sargam.cli import main
from sargam.decoder import decode
from sargam.lexer import parse
from sargam.score import score_html

HELLO = (EXAMPLES_DIR / "hello_bhupali.sargam").read_text(encoding="utf-8")


def page_for(text: str) -> tuple[str, int]:
    program = parse(text)
    notes = len(program.header.raga.prelude) + sum(len(p.notes) for p in program.phrases)
    return score_html(program, decode(program), "hello.sargam", output="Hello"), notes


def test_every_note_and_instruction_is_drawn():
    page, notes = page_for(HELLO)
    assert page.count('class="note"') == notes
    assert ">push 72</text>" in page and ">outc</text>" in page
    assert "Prints: <code>Hello</code>" in page
    assert "<image" not in page  # no recording, no spectrogram


def test_taal_marks_sam_and_khali():
    page, _ = page_for(HELLO.replace("\n---\n", "\ntaal teentaal\n---\n", 1))
    marks = re.findall(r'class="tala"[^>]*>([^<]+)<', page)
    assert marks[:4] == ["X", "2", "0", "3"]
    assert 'class="matra sam"' in page


def test_spectrogram_is_a_valid_png_and_heard_notes_are_outlined(tmp_path, capsys):
    samples, rate = render(parse(HELLO))
    wav = tmp_path / "hello.wav"
    write_wav(wav, samples, rate)
    out = tmp_path / "hello.html"
    args = ["score", str(EXAMPLES_DIR / "hello_bhupali.sargam"), "--listen", str(wav)]
    assert main(args + ["-o", str(out)]) == 0
    page = out.read_text(encoding="utf-8")
    _, notes = page_for(HELLO)
    assert page.count('class="heard"') == notes  # listen heard every note
    for encoded in re.findall(r"base64,([A-Za-z0-9+/=]+)", page):
        png = base64.b64decode(encoded)
        assert png[:8] == b"\x89PNG\r\n\x1a\n"
        width, height = struct.unpack(">II", png[16:24])
        (size,) = struct.unpack(">I", png[33:37])
        assert png[37:41] == b"IDAT"
        assert len(zlib.decompress(png[41 : 41 + size])) == height * (1 + 3 * width)


def test_bad_input_is_a_clean_error(tmp_path, capsys):
    source = str(EXAMPLES_DIR / "hello_bhupali.sargam")
    assert main(["score", source, "--listen", str(tmp_path / "missing.wav")]) == 1
    assert "cannot find file" in capsys.readouterr().err
    besur = tmp_path / "besur.sargam"
    besur.write_text("raag bhupali\n---\nS m G ,\n", encoding="utf-8")
    assert main(["score", str(besur), "-o", str(tmp_path / "x.html")]) == 1
