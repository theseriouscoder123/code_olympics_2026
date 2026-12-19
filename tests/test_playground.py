"""The browser playground: its bundle is current, and the functions it calls behave like the CLI."""

import importlib.util
import zipfile
from pathlib import Path

from helpers import EXAMPLES_DIR
from sargam import web

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "docs" / "playground" / "index.html"
HELLO = (EXAMPLES_DIR / "hello_bhupali.sargam").read_text(encoding="utf-8")


def load_builder():
    spec = importlib.util.spec_from_file_location("build", ROOT / "tools" / "build_playground.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_bundle_is_up_to_date():
    builder = load_builder()
    with zipfile.ZipFile(builder.BUNDLE) as archive:
        bundled = sorted((name, archive.read(name)) for name in archive.namelist())
    assert bundled == builder.bundle_files(), "run: python tools/build_playground.py"
    assert builder.build() == builder.BUNDLE.read_bytes()  # deterministic


def test_the_page_loads_what_it_needs():
    page = PAGE.read_text(encoding="utf-8")
    assert "pyodide/v0.26.4/full/pyodide.js" in page  # pinned, so the page keeps working
    assert 'fetch("sargam.zip")' in page
    for name in ("check", "run", "explain", "play", "listen", "listen_samples", "score"):
        assert f"web.{name}(" in page
        assert callable(getattr(web, name))


def test_check_run_and_explain():
    assert web.check(HELLO).ok and "no besur notes" in web.check(HELLO).output
    bad = web.check("raag bhupali\n---\nS R m G ,\n")
    assert (
        not bad.ok and "playground.sargam:3:5" in bad.messages and "1 problem found" in bad.messages
    )
    assert web.run(HELLO) == web.Result(True, "Hello, World!\n")
    failed = web.run("raag bhupali\n---\nS .D ,\n")
    assert not failed.ok and "error" in failed.messages
    assert "push 72" in web.explain(HELLO).output


def test_play_listen_and_score_round_trip():
    played, wav = web.play(HELLO)
    assert played.ok and wav[:4] == b"RIFF"
    assert web.listen(wav) == web.Result(True, HELLO)
    page = web.score(HELLO, wav)
    assert page.ok and page.output.count('class="heard"') > 100


def test_microphone_samples_are_heard(tmp_path):
    import numpy as np

    from sargam.audio.wavfile import read_wav

    _, wav = web.play(HELLO, human=2)
    path = tmp_path / "mic.wav"
    path.write_bytes(wav)
    samples, rate = read_wav(path)
    mono = samples.mean(axis=1).astype(np.float32)  # what a microphone in the room delivers
    assert web.listen_samples(mono, rate).output == HELLO


def test_bad_input_never_raises():
    played, wav = web.play("raag nowhere\n---\nS ,\n")
    assert not played.ok and wav == b"" and "raag" in played.messages
    heard = web.listen(b"not a wav file")
    assert not heard.ok and heard.messages
    assert not web.listen_samples([0.0] * 4410, 44100).ok  # silence
    assert not web.score("raag bhupali\n---\nS m ,\n").ok
