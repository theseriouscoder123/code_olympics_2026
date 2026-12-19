"""Seeded fuzzing: whatever the input, Sargam either works or raises a SargamError, nothing else.

Every test is deterministic (fixed seeds) so a failure is reproducible.
"""

import random
import struct

import numpy as np
import pytest

from sargam.assembler import assemble, compose_source
from sargam.audio.synth import render
from sargam.audio.transcribe import transcribe_text
from sargam.audio.wavfile import write_wav
from sargam.bf import bf_to_sasm
from sargam.cli import main
from sargam.decoder import decode
from sargam.errors import SargamError
from sargam.formatter import canonical, render as render_source
from sargam.lexer import parse
from sargam.ragas import RAGAS, get_raga
from sargam.tihai import read_seal
from sargam.vm import run

# Building blocks for random inputs: valid tokens mixed with near-misses and junk.
NOTE_SOUP = "S r R g G m M P d D n N .S N' S' .D".split() + [
    ",",
    ",",
    " ",
    " ",
    "\n",
    "|",
    "#x",
    "s",
    "X",
    "..S",
    "S''",
    "'",
    ".",
    "\t",
    "\r\n",
]
HEADER_SOUP = [
    "raag bhupali", "raag yaman", "raag darbari", "RAAG Malkauns", "sa C#4", "sa H2", "sa C9",
    "tempo 0.2", "tempo -1", "tempo x", "taal teen", "raag", "", "#c", "---",
]  # fmt: skip
SASM_SOUP = (
    "push 1 -5 'a' '\\n' print \"hi\" \"x\\q\" dup pop add sub mul div mod".split()
    + "loop end if else endif".split()
    + 'set get v neg not eq outc outn read store load swap over nop @ # "open'.split()
    + "fn call ret f g fn call ret".split()
    + ["\n", "99999999999999999999"]
)


def must_be_clean(action):
    """Run `action`; a SargamError is fine, any other exception is a bug."""
    try:
        return action()
    except SargamError:
        return None


@pytest.mark.parametrize("seed", range(150))
def test_random_sargam_text(seed):
    rng = random.Random(seed)
    header = "\n".join(rng.choice(HEADER_SOUP) for _ in range(rng.randint(0, 4)))
    if rng.random() < 0.8:
        header = rng.choice(["raag bhupali", "raag yaman", "raag bhairav"]) + "\n" + header
    body = "".join(rng.choice(NOTE_SOUP) for _ in range(rng.randint(0, 80)))
    text = f"{header}\n---\n{body}" if rng.random() < 0.9 else body

    def pipeline():
        program = parse(text)
        assert canonical(parse(canonical(program))) == canonical(program)  # fmt is stable
        return run(decode(program), input_text="in", max_steps=5_000)

    must_be_clean(pipeline)


@pytest.mark.parametrize("seed", range(100))
def test_random_grammatical_programs_run_cleanly(seed):
    # Valid melodies (steps within the leap limit) exercise the VM with arbitrary instruction mixes.
    rng = random.Random(seed)
    raga = rng.choice(list(RAGAS.values()))
    phrases, position = [], 0
    for _ in range(rng.randint(1, 40)):
        phrase = []
        for _ in range(rng.randint(1, 5)):
            position = max(
                raga.lowest_position(), min(raga.highest_position(), position + rng.randint(-4, 4))
            )
            phrase.append(raga.note_at(position))
        phrases.append(phrase)
    text = render_source(raga.name, "C#4", 0.2, phrases)
    must_be_clean(lambda: run(decode(parse(text)), input_text="abc", max_steps=5_000))
    must_be_clean(lambda: read_seal(parse(text)))  # `check` and `listen` look for a tihai


@pytest.mark.parametrize("seed", range(150))
def test_random_sasm(seed):
    rng = random.Random(seed)
    text = " ".join(rng.choice(SASM_SOUP) for _ in range(rng.randint(0, 40)))
    raga = rng.choice(list(RAGAS.values()))

    def pipeline():
        assemble(text)
        return run(decode(parse(compose_source(text, raga))), max_steps=5_000)

    must_be_clean(pipeline)


@pytest.mark.parametrize("seed", range(60))
def test_random_brainfuck_text(seed):
    rng = random.Random(seed)
    text = "".join(rng.choice("+-<>.,[]  x\n") for _ in range(rng.randint(0, 60)))
    must_be_clean(
        lambda: run(
            decode(parse(compose_source(bf_to_sasm(text), get_raga("yaman")))), max_steps=5_000
        )
    )


@pytest.mark.parametrize("seed", range(30))
def test_random_bytes_as_files_through_cli(seed, tmp_path, capsys):
    rng = random.Random(seed)
    data = bytes(rng.randrange(256) for _ in range(rng.randint(0, 300)))
    for name, command in [
        ("x.sargam", ["run"]),
        ("x.sargam", ["check"]),
        ("x.sargam", ["explain", "--trace"]),
        ("x.sargam", ["fmt"]),
        ("x.sargam", ["play", "-o", str(tmp_path / "o.wav")]),
        ("x.sasm", ["compose", "--raag", "bhupali"]),
        ("x.bf", ["bf", "--raag", "bhupali"]),
        ("x.wav", ["listen"]),
    ]:
        path = tmp_path / name
        path.write_bytes(data)
        assert main([command[0], str(path), *command[1:]]) in (0, 1)
    assert "Traceback" not in capsys.readouterr().err


@pytest.mark.parametrize("seed", range(20))
def test_random_pcm_audio(seed, tmp_path):
    rng = np.random.default_rng(seed)
    kind = seed % 4
    rate = int(rng.choice([8000, 22050, 44100]))
    if kind == 0:  # noise bursts separated by silence
        samples = np.zeros((rate * 2, 2))
        for start in rng.integers(0, rate * 2 - 2000, 12):
            samples[start : start + 2000] = rng.normal(0, 8000, (2000, 2))
    elif kind == 1:  # random tones of random lengths
        parts = []
        for _ in range(rng.integers(1, 12)):
            t = np.arange(int(rng.integers(100, 8000))) / rate
            parts.append(np.sin(2 * np.pi * rng.uniform(40, 3000) * t) * 12000)
            parts.append(np.zeros(int(rng.integers(0, 6000))))
        mono = np.concatenate(parts)
        samples = np.stack([mono, mono], axis=1)
    elif kind == 2:  # clipped square-ish garbage
        samples = np.sign(rng.normal(0, 1, (rate, 2))) * 32767
    else:  # a real recording with a random slice removed
        source = render_source("bhupali", "C#4", 0.2, [[(0, 0), (2, 0)], [(4, 0)]])
        real, _ = render(parse(source), sample_rate=rate)
        cut = int(rng.integers(0, len(real) - 1))
        samples = np.delete(real, slice(cut, cut + int(rng.integers(1, rate))), axis=0)
    path = tmp_path / "f.wav"
    write_wav(path, np.clip(samples, -32768, 32767).astype(np.int16), rate)
    must_be_clean(lambda: transcribe_text(path))


@pytest.mark.parametrize("seed", range(10))
def test_random_wav_headers(seed, tmp_path):
    rng = random.Random(seed)
    channels, width = rng.choice([0, 1, 2, 7]), rng.choice([1, 2, 3, 4, 5])
    rate = rng.choice([0, 1, 8000, 44100, 10**9])
    data = bytes(rng.randrange(256) for _ in range(rng.randint(0, 500)))
    byte_rate = (rate * channels * width) & 0xFFFFFFFF
    fmt = struct.pack("<HHIIHH", 1, channels, rate, byte_rate, channels * width, width * 8)
    body = b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt
    body += b"data" + struct.pack("<I", len(data) + rng.choice([0, 100])) + data
    path = tmp_path / "h.wav"
    path.write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)
    must_be_clean(lambda: transcribe_text(path))


def test_cli_on_a_directory_and_empty_files(tmp_path, capsys):
    for command in (["run"], ["check"], ["explain"], ["fmt"], ["play"], ["listen"],
                    ["compose", "--raag", "yaman"], ["bf", "--raag", "yaman"]):  # fmt: skip
        assert main([command[0], str(tmp_path), *command[1:]]) == 1
        empty = tmp_path / "empty.txt"
        empty.write_bytes(b"")
        assert main([command[0], str(empty), *command[1:]]) in (0, 1)
    assert "Traceback" not in capsys.readouterr().err


def test_output_to_unwritable_path(tmp_path, capsys):
    source = tmp_path / "p.sasm"
    source.write_text("nop", encoding="utf-8")
    target = tmp_path / "no" / "such" / "dir" / "x.sargam"
    assert main(["compose", str(source), "--raag", "yaman", "-o", str(target)]) == 1
    assert "cannot write" in capsys.readouterr().err
