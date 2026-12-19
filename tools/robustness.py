"""Measure how far the audio round trip holds, and write docs/ROBUSTNESS.md.

Every trial plays a program, damages the recording in one controlled way, listens, and compares the
recovered source with the original byte for byte. One axis is varied at a time from the defaults
(a stereo recording, or the standard simulated room), so each table shows where that one thing
breaks the round trip. Everything is deterministic: the same run always writes the same report.

    python tools/robustness.py            # about ten minutes
    python tools/robustness.py --quick    # one program per cell, for a fast look
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sargam.audio.channel import Room, over_the_air  # noqa: E402
from sargam.audio.synth import render  # noqa: E402
from sargam.audio.transcribe import transcribe_text  # noqa: E402
from sargam.audio.wavfile import write_wav  # noqa: E402
from sargam.errors import SargamError  # noqa: E402
from sargam.formatter import render as render_source  # noqa: E402
from sargam.lexer import Program, parse  # noqa: E402

PROGRAMS = ["hello_bhupali", "hello_malkauns", "fizzbuzz_yaman", "hello_gaud-sarang"]
Damage = Callable[[np.ndarray, int], np.ndarray]


@dataclass
class Trial:
    """One way of performing and recording: how the source is changed, played and damaged."""

    label: str
    damage: Damage | None = None
    sa: str | None = None
    tempo: float | None = None
    taal: str | None = None
    meend: bool = False
    rate: int = 44_100
    default: bool = False


def mono(samples: np.ndarray, rate: int) -> np.ndarray:
    return np.round(samples.astype(float).mean(axis=1)).astype(np.int16)


def room(**changes: float) -> Damage:
    return lambda samples, rate: over_the_air(samples, rate, replace(Room(), **changes))


def recast(program: Program, trial: Trial) -> str:
    """The program's source with the trial's tonic, tempo and taal."""
    header = program.header
    phrases = [[(note.pc, note.octave) for note in phrase.notes] for phrase in program.phrases]
    return render_source(
        header.raga.name,
        trial.sa or header.sa,
        trial.tempo or header.tempo,
        phrases,
        trial.taal,
    )


def attempt(name: str, trial: Trial, wav: Path) -> str | None:
    """None if the round trip is exact, otherwise a short reason."""
    text = recast(parse((ROOT / "examples" / f"{name}.sargam").read_text("utf-8")), trial)
    samples, rate = render(parse(text), sample_rate=trial.rate, meend=trial.meend)
    if trial.damage is not None:
        samples = trial.damage(samples, rate)
    write_wav(wav, samples, rate)
    try:
        heard = transcribe_text(wav)
    except SargamError as err:
        return err.message.split(" (")[0][:70]
    if heard == text:
        return None
    wrong = sum(a != b for a, b in zip(text.splitlines(), heard.splitlines()))
    lines = abs(len(text.splitlines()) - len(heard.splitlines()))
    return f"{wrong + lines} line(s) differ"


SECTIONS: dict[str, tuple[str, list[Trial]]] = {
    "Recording": (
        "How the recording was made. Stereo keeps the melody alone on the left channel; "
        "a mono mix puts "
        "the drone (and tabla) on top of it, so pitch must be found under the accompaniment.",
        [
            Trial("stereo, 44.1 kHz", default=True),
            Trial("mono mix, 44.1 kHz", mono),
            Trial("mono mix, 16 kHz", mono, rate=16_000),
            Trial("mono mix, 8 kHz (telephone)", mono, rate=8_000),
            Trial("stereo, legato (meend)", meend=True),
            Trial("mono mix, legato (meend)", mono, meend=True),
            Trial("stereo, in teentaal (tabla)", taal="teentaal"),
            Trial("mono mix, in teentaal (tabla)", mono, taal="teentaal"),
        ],
    ),
    "Tonic and tempo (mono mix)": (
        "Low tonics put the melody among the drone's partials; "
        "fast tempos leave little sound per note.",
        [
            Trial(f"Sa {sa}, {tempo} s per note", mono, sa=sa, tempo=tempo)
            for sa in ("C3", "F#3", "C4", "B4")
            for tempo in (0.1, 0.2, 1.0)
        ],
    ),
    "Noise (simulated room)": (
        "Pink noise at the given signal-to-noise ratio; the other room settings at their defaults.",
        [
            Trial(f"{db} dB SNR", room(noise_db=db), default=db == 30)
            for db in (40, 30, 20, 15, 12, 10)
        ],
    ),
    "Reverberation (simulated room)": (
        "RT60 is how long the room takes to fall silent; "
        "0.3 s is a furnished room, 0.8 s a bare one.",
        [Trial(f"RT60 {rt} s", room(rt60=rt), default=rt == 0.3) for rt in (0.3, 0.5, 0.8, 1.2)],
    ),
    "Distance (simulated room)": (
        "Echo-to-direct energy: it grows as the microphone moves away from the speaker.",
        [Trial(f"echo/direct {w}", room(wet=w), default=w == 0.25) for w in (0.25, 0.5, 1.0)],
    ),
    "Small speakers (simulated room)": (
        "A small speaker cannot play low frequencies: everything below the cut is removed.",
        [
            Trial(f"bass cut at {hz} Hz", room(bass_cut=hz), default=hz == 200)
            for hz in (200, 400, 600, 800)
        ],
    ),
    "Clock drift (simulated room)": (
        "The recorder's clock runs fast against the player's: every pitch and duration is scaled.",
        [
            Trial(f"{d * 100:g}% drift", room(drift=d), default=d == 0.002)
            for d in (0.002, 0.01, 0.02, 0.05)
        ],
    ),
}


def run(quick: bool) -> str:
    programs = PROGRAMS[:1] if quick else PROGRAMS
    lines = [
        "# Robustness of the audio round trip",
        "",
        "Generated by `python tools/robustness.py`; do not edit by hand. Each row plays "
        f"{len(programs)} program(s) ({', '.join(programs)}), "
        "changes one thing about the recording, and counts how many come back "
        "**byte for byte**. A failure is always reported (an error, or a source that differs); "
        "the column shows the first reason. Rows marked * are the defaults.",
        "",
    ]
    started = time.monotonic()
    with tempfile.TemporaryDirectory() as folder:
        wav = Path(folder) / "trial.wav"
        for title, (intro, trials) in SECTIONS.items():
            lines += [f"## {title}", "", intro, "", "| Condition | Exact | First failure |"]
            lines.append("| --- | --- | --- |")
            for trial in trials:
                reasons = [attempt(name, trial, wav) for name in programs]
                passed = reasons.count(None)
                failure = next((r for r in reasons if r is not None), "")
                mark = "*" if trial.default else ""
                lines.append(f"| {trial.label}{mark} | {passed}/{len(programs)} | {failure} |")
                print(f"{title}: {trial.label}: {passed}/{len(programs)}", file=sys.stderr)
            lines.append("")
    minutes = (time.monotonic() - started) / 60
    print(f"done in {minutes:.1f} minutes", file=sys.stderr)
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--quick", action="store_true", help="one program per condition")
    parser.add_argument("-o", "--output", default=str(ROOT / "docs" / "ROBUSTNESS.md"))
    args = parser.parse_args()
    Path(args.output).write_text(run(args.quick), encoding="utf-8", newline="\n")
    print(f"wrote {args.output}", file=sys.stderr)


if __name__ == "__main__":
    main()
