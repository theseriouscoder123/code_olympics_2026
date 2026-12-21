"""The browser playground: its bundle is current, and the functions it calls behave like the CLI."""

import importlib.util
import json
import zipfile
from pathlib import Path

from helpers import EXAMPLES_DIR
from sargam import web

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "docs" / "playground" / "index.html"
RUNTIME = ROOT / "docs" / "assets" / "sargam.js"  # loads the package; shared with the walkthrough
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
    runtime = RUNTIME.read_text(encoding="utf-8")
    assert "pyodide/v0.26.4/full/pyodide.js" in runtime  # pinned, so the page keeps working
    names = ("check", "run", "explain_data", "convert", "play", "listen", "listen_samples", "score")
    for name in names:
        assert f"web.{name}(" in runtime
        assert callable(getattr(web, name))
    assert 'loadSargam("sargam.zip")' in PAGE.read_text(encoding="utf-8")
    judges = (ROOT / "docs" / "judges.html").read_text(encoding="utf-8")
    assert 'mountRunners("playground/sargam.zip")' in judges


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
    assert not web.explain_data("raag bhupali\n---\nS m ,\n").ok
    assert "unknown raga" in web.convert(HELLO, "nowhere").messages


def test_explain_data_is_json_for_the_visual_explainer():
    result = web.explain_data(HELLO)
    data = json.loads(result.output)
    assert result.ok and data["title"].startswith("Raag Bhupali")
    assert data["cards"][0]["instruction"] == "push 72"
    assert "".join(moment["printed"] for moment in data["moments"]) == "Hello, World!\n"


def test_convert_gives_the_checked_in_malkauns_hello():
    yaman = (EXAMPLES_DIR / "hello_yaman.sargam").read_text(encoding="utf-8")
    malkauns = (EXAMPLES_DIR / "hello_malkauns.sargam").read_text(encoding="utf-8")
    assert web.convert(yaman, "malkauns").output == malkauns
