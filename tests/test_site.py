"""The website in docs/: generated from site/ and the package, complete, and internally linked."""

import importlib.util
import re
import wave
from pathlib import Path

import pytest

from sargam.audio.transcribe import transcribe_text
from sargam.ragas import RAGAS

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"


def load_builder():
    spec = importlib.util.spec_from_file_location("build_site", ROOT / "tools" / "build_site.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


BUILDER = load_builder()
PAGES = [DOCS / output for _, output, _, _ in BUILDER.PAGES]


def links(page: Path) -> list[str]:
    text = page.read_text(encoding="utf-8")
    return re.findall(r'(?:href|src)="([^"]+)"', text)


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.relative_to(DOCS).as_posix())
def test_every_page_links_only_to_files_that_exist(page):
    for target in links(page):
        if re.match(r"(https?:|data:|mailto:|#)", target):
            continue
        path = target.split("#")[0].split("?")[0]
        resolved = (page.parent / path).resolve()
        if path.endswith("/") or resolved.is_dir():
            resolved = resolved / "index.html"
        assert resolved.is_file(), f"{page.name} links to {target}, which does not exist"


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.relative_to(DOCS).as_posix())
def test_every_page_has_the_navigation(page):
    text = page.read_text(encoding="utf-8")
    for _, _, _, label in BUILDER.PAGES:
        assert f">{label}</a>" in text
    assert "assets/style.css" in text


def test_every_raga_and_example_is_on_the_site():
    ragas = (DOCS / "ragas.html").read_text(encoding="utf-8")
    for name, raga in RAGAS.items():
        assert f'id="{name}"' in ragas and raga.title in ragas
        assert BUILDER.hour_of(raga) == re.split(r"[;,]", raga.mood)[-1].strip()  # a known hour
    gallery = (DOCS / "examples.html").read_text(encoding="utf-8")
    for path in (ROOT / "examples").glob("*.sargam"):
        assert f'id="{path.stem}"' in gallery
        assert f"?example={path.name}" in gallery


def test_the_demo_recording_is_small_and_is_the_program():
    wav = DOCS / "assets" / "hello_bhupali.wav"
    assert wav.stat().st_size < 1024 * 1024
    with wave.open(str(wav)) as clip:
        assert (clip.getnchannels(), clip.getframerate()) == (1, BUILDER.DEMO_RATE)
    source = (ROOT / "examples" / "hello_bhupali.sargam").read_text(encoding="utf-8")
    assert transcribe_text(str(wav)) == source


def test_demo_beads_follow_the_performance():
    block = BUILDER.demo_block()
    starts = [float(t) for t in re.findall(r'data-t="([\d.]+)"', block)]
    assert starts == sorted(starts) and len(starts) > 100
    printed = re.findall(r'data-out="([^"]*)"', block)
    assert printed[-1] == "Hello, World!\n"


def test_walkthrough_runners_embed_their_programs():
    block = BUILDER.try_block(
        "convert examples/hello_yaman.sargam raag=malkauns expect=examples/hello_malkauns.sargam"
    )
    assert 'data-action="convert"' in block and 'data-raag="malkauns"' in block
    assert 'data-name="hello_yaman.sargam"' in block
    assert block.count("raag yaman") == 1 and block.count("raag malkauns") == 1  # program, expected
    judges = (DOCS / "judges.html").read_text(encoding="utf-8")
    assert judges.count('class="try"') >= 12 and judges.count('class="terminal"') >= 10
    with pytest.raises(AssertionError):
        BUILDER.try_block("dance examples/hello_yaman.sargam")


def test_consoles_show_real_output():
    block = BUILDER.console("sargam check examples/errors/besur.sargam ;; make test")
    assert "besur: &#x27;M&#x27; (tivra Ma) is not in Raag Bhupali" in block
    assert block.count('<span class="prompt">') == 2  # make is shown, not run


@pytest.mark.slow
def test_the_site_is_up_to_date():
    for path, data in BUILDER.build().items():
        assert path.read_bytes() == data, f"{path.name} is stale: run python tools/build_site.py"
