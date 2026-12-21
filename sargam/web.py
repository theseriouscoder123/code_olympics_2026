"""The commands as plain functions of text and bytes, for the browser playground.

The playground (docs/playground) runs this package in the browser with Pyodide. A page cannot
use a command line or a file system the way the CLI does, so these functions take source text
and WAV bytes and return text, bytes or HTML. Every SargamError becomes its formatted message,
exactly as the CLI prints it; nothing here raises one to the page.
"""

from __future__ import annotations

import json
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from sargam.audio.synth import render
from sargam.audio.transcribe import detect_phrases, transcribe_text
from sargam.audio.wavfile import read_wav, write_wav
from sargam.decoder import Op, decode, diagnose
from sargam.errors import SargamError, SargamWarning
from sargam.disasm import convert as convert_program
from sargam.explain import listing, walkthrough
from sargam.ragas import get_raga
from sargam.lexer import parse
from sargam.score import Recording, score_html
from sargam.tihai import read_seal
from sargam.vm import run as run_program

NAME = "playground.sargam"
MAX_STEPS = 1_000_000
SCORE_MAX_STEPS = 200_000


@dataclass(frozen=True)
class Result:
    """What a command produced: its output, its messages, and whether it succeeded."""

    ok: bool
    output: str = ""
    messages: str = ""


def check(text: str, name: str = NAME) -> Result:
    """`sargam check`: every problem with a caret under it, or a one-line all-clear."""
    problems = diagnose(text)
    messages = "\n\n".join(problem.render(text, name) for problem in problems)
    errors = [p for p in problems if not isinstance(p, SargamWarning)]
    warnings = len(problems) - len(errors)
    if errors:
        summary = _count(len(errors), "problem") + " found"
        summary += f" (and {_count(warnings, 'warning')})" if warnings else ""
        return Result(False, "", (messages + "\n\n" + summary).strip())
    program = parse(text)
    note = f", {_count(warnings, 'warning')}" if warnings else ""
    phrases = _count(len(program.phrases), "phrase")
    output = f"ok: {phrases} in {program.header.raga.title}, no besur notes{note}"
    found = read_seal(program)
    if found is not None:
        output += "\n" + found.describe()
        return Result(found.intact, output, messages)
    return Result(True, output, messages)


def run(text: str, input_text: str = "", name: str = NAME) -> Result:
    """`sargam run`: what the program prints."""
    try:
        return Result(True, run_program(decode(parse(text)), input_text, MAX_STEPS))
    except SargamError as err:
        return Result(False, "", err.render(text, name))


def explain(text: str, name: str = NAME) -> Result:
    """`sargam explain`: phrase, steps and instruction, one row per phrase."""
    try:
        program = parse(text)
        return Result(True, listing(program, decode(program)))
    except SargamError as err:
        return Result(False, "", err.render(text, name))


def explain_data(text: str, input_text: str = "", name: str = NAME) -> Result:
    """The visual explainer's data as JSON: a card per phrase, and the run replayed step by step."""
    try:
        program = parse(text)
        found = walkthrough(program, decode(program), input_text)
        return Result(True, json.dumps(asdict(found)))
    except SargamError as err:
        return Result(False, "", err.render(text, name))


def convert(text: str, raga: str, name: str = NAME) -> Result:
    """`sargam convert`: the same program performed in another raga (same Sa and tempo)."""
    try:
        program = parse(text)
        header = program.header
        return Result(
            True, convert_program(decode(program), get_raga(raga), header.sa, header.tempo)
        )
    except SargamError as err:
        return Result(False, "", err.render(text, name))


def play(text: str, meend: bool = False, human: int | None = None) -> tuple[Result, bytes]:
    """`sargam play`: the performance as WAV bytes (empty if the program is invalid)."""
    try:
        program = parse(text)
        decode(program)
        samples, rate = render(program, meend=meend, human=human)
    except SargamError as err:
        return Result(False, "", err.render(text, NAME)), b""
    seconds = len(samples) / rate
    title = f"{seconds:.1f} s, {program.header.raga.title}, Sa = {program.header.sa}"
    return Result(True, title), _wav_bytes(samples, rate)


def listen(wav: bytes) -> Result:
    """`sargam listen`: the source recovered from a recording."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "recording.wav"
        path.write_bytes(wav)
        try:
            return Result(True, transcribe_text(path))
        except SargamError as err:
            return Result(False, "", err.render())


def listen_samples(samples: list[float] | np.ndarray, rate: int) -> Result:
    """Like `listen`, for a microphone recording handed over as floats in [-1, 1]."""
    pcm = np.round(np.clip(np.asarray(samples, dtype=float), -1.0, 1.0) * 32767).astype(np.int16)
    return listen(_wav_bytes(pcm, int(rate)))


def score(text: str, wav: bytes | None = None, name: str = NAME) -> Result:
    """`sargam score`: the score as an HTML page (with a recording's spectrogram, if given)."""
    try:
        program = parse(text)
        instructions = decode(program)
        printed = None
        if not any(instruction.op is Op.READ for instruction in instructions):
            try:
                printed = run_program(instructions, "", SCORE_MAX_STEPS)
            except SargamError:
                printed = None  # drawn without its output
        recording = None
        if wav:
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "recording.wav"
                path.write_bytes(wav)
                samples, rate = read_wav(path)
            signal = samples[:, 0]
            recording = Recording(signal, rate, detect_phrases(signal, rate))
        return Result(True, score_html(program, instructions, name, recording, printed))
    except SargamError as err:
        return Result(False, "", err.render(text, name))


def _wav_bytes(samples: np.ndarray, rate: int) -> bytes:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "out.wav"
        write_wav(path, samples, rate)
        return path.read_bytes()


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" + ("" if number == 1 else "s")
