"""Golden tests: every example is freshly generated and prints exactly its expected output."""

import importlib.util
from pathlib import Path

import pytest

from sargam.decoder import decode
from sargam.formatter import canonical
from sargam.lexer import parse
from sargam.vm import run

EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "examples"


def _load_generator():
    spec = importlib.util.spec_from_file_location("generate", EXAMPLES_DIR / "generate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GENERATED = _load_generator().generated_files()
SARGAM_FILES = sorted(EXAMPLES_DIR.glob("*.sargam"))


def test_every_example_is_listed_in_the_generator():
    assert set(SARGAM_FILES) == {path for path in GENERATED if path.suffix == ".sargam"}


@pytest.mark.parametrize("path", SARGAM_FILES, ids=lambda p: p.name)
def test_example_matches_composer(path):
    assert path.read_bytes() == GENERATED[path].encode("utf-8"), "run 'make examples'"


@pytest.mark.parametrize("path", SARGAM_FILES, ids=lambda p: p.name)
def test_example_is_canonical(path):
    text = path.read_text(encoding="utf-8")
    assert canonical(parse(text)) == text


@pytest.mark.parametrize("path", SARGAM_FILES, ids=lambda p: p.name)
def test_example_output(path):
    name = path.stem.rsplit("_", 1)[0]
    input_file = EXAMPLES_DIR / f"{name}.in"
    input_text = input_file.read_text(encoding="utf-8") if input_file.exists() else ""
    expected = (EXAMPLES_DIR / f"{name}.out").read_text(encoding="utf-8")
    program = decode(parse(path.read_text(encoding="utf-8")))
    assert run(program, input_text=input_text) == expected
