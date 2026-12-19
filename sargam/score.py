"""Draw a program as a score: an HTML page that shows the music and the program at once.

Each row is a stretch of the performance. Notes are drawn where they sound (time across, pitch
up), on staff lines for the raga's own notes, so the raga's shape is visible; under each phrase
is the instruction it means, coloured by kind. With a taal, the matras are marked, sam with X
and khali with 0, as in Indian notation.

With a recording (`sargam score FILE --listen F.wav`), its spectrogram is drawn behind the notes
on the same pitch axis, and the notes `listen` heard are outlined on top. It shows what the
transcriber sees, and where a damaged recording goes wrong.

The page is self-contained (inline SVG, the spectrogram as an embedded PNG), so it can be
opened anywhere or attached to an issue.
"""

from __future__ import annotations

import base64
import html
import struct
import zlib
from dataclasses import dataclass
from math import log2

import numpy as np

from sargam.audio.transcribe import Segment
from sargam.decoder import Instruction, Op
from sargam.lexer import Program
from sargam.performance import TimedNote, Timeline, timeline
from sargam.pitch import parse_note_name
from sargam.ragas import note_token

ROW_SECONDS = 10.0
PX_PER_SECOND = 100
PX_PER_SEMITONE = 9
LEFT = 44  # room for the staff labels
NOTE_TOP_PAD, INSTRUCTION_BAND = 14, 22
SPECTRUM_FLOOR_DB = -60.0

KINDS: dict[str, tuple[str, set[Op]]] = {
    "stack": ("#3b6fb6", {Op.PUSH, Op.POP, Op.DUP, Op.SWAP, Op.OVER}),
    "arithmetic": ("#2f8f5b", {Op.ADD, Op.SUB, Op.MUL, Op.DIV, Op.MOD}),
    "control": ("#8a4fbf", {Op.LOOP, Op.END, Op.FN, Op.CALL, Op.RET}),
    "memory": ("#1f8a99", {Op.STORE, Op.LOAD}),
    "input/output": ("#c4512f", {Op.OUTC, Op.OUTN, Op.READ}),
    "rest (nop)": ("#8c8c8c", {Op.NOP}),
}
PRELUDE_COLOUR = "#b08a2e"


@dataclass(frozen=True)
class Recording:
    """A recording to draw behind the score: the channel `listen` reads, and what it heard."""

    signal: np.ndarray  # floats in [-1, 1]
    rate: int
    heard: list[list[Segment]]


def score_html(
    program: Program,
    instructions: list[Instruction],
    name: str,
    recording: Recording | None = None,
    output: str | None = None,
) -> str:
    """The whole page."""
    performed = timeline(program)
    by_phrase = {id(instruction.phrase): instruction for instruction in instructions}
    meanings = [by_phrase.get(id(phrase)) for phrase in program.phrases]
    keys = [n.key for n in performed.prelude] + [n.key for p in performed.phrases for n in p]
    if recording is not None:
        keys += [round(s.midi) for phrase in recording.heard for s in phrase]
    low, high = min(keys) - 2, max(keys) + 2
    length = max(performed.end, len(recording.signal) / recording.rate if recording else 0.0)
    image = _spectrogram(recording, low, high, length) if recording is not None else None
    rows = [
        _row(program, performed, meanings, recording, image, low, high, start)
        for start in np.arange(0.0, length, ROW_SECONDS)
    ]
    return _page(program, name, rows, output, recording is not None)


def _row(
    program: Program,
    performed: Timeline,
    meanings: list[Instruction | None],
    recording: Recording | None,
    image: np.ndarray | None,
    low: int,
    high: int,
    start: float,
) -> str:
    end = start + ROW_SECONDS
    plot = (high - low) * PX_PER_SEMITONE
    height = NOTE_TOP_PAD + plot + INSTRUCTION_BAND
    width = LEFT + int(ROW_SECONDS * PX_PER_SECOND)
    sa = parse_note_name(program.header.sa)
    assert sa is not None

    def x(seconds: float) -> float:
        return LEFT + (seconds - start) * PX_PER_SECOND

    def y(key: float) -> float:
        return NOTE_TOP_PAD + (high - key) * PX_PER_SEMITONE

    parts = [f'<svg viewBox="0 0 {width} {height}">']
    parts.append(f'<text class="time" x="2" y="10">{start:.0f} s</text>')
    if image is not None:
        first, last = int(start * PX_PER_SECOND), int(end * PX_PER_SECOND)
        piece = image[:, first:last]
        if piece.shape[1]:
            parts.append(
                f'<image x="{LEFT}" y="{NOTE_TOP_PAD}" width="{piece.shape[1]}" height="{plot}" '
                f'preserveAspectRatio="none" href="data:image/png;base64,{_png(piece)}"/>'
            )
    parts += _staff(program, sa, low, high, x(start), width, y)
    if program.header.taal:
        parts += _matras(program, performed, start, end, x, NOTE_TOP_PAD, NOTE_TOP_PAD + plot)
    in_row = [n for n in performed.prelude if start <= n.start < end]
    parts += [_note(n, PRELUDE_COLOUR, x, y, "prelude") for n in in_row]
    if in_row:
        parts.append(_label(x(in_row[0].start), height - 6, "prelude", PRELUDE_COLOUR))
    for phrase, meaning in zip(performed.phrases, meanings):
        if not start <= phrase[0].start < end:
            continue
        colour = _colour(meaning)
        parts += [_note(n, colour, x, y, str(meaning or "")) for n in phrase]
        parts.append(_label(x(phrase[0].start), height - 6, str(meaning or "?"), colour))
    if recording is not None:
        for phrase in recording.heard:
            parts += [_heard(s, x, y) for s in phrase if start <= s.start < end]
    parts.append("</svg>")
    return "\n".join(parts)


def _staff(program, sa: int, low: int, high: int, left: float, width: int, y) -> list[str]:
    """A line for every note of the raga in range, labelled; Sa lines stronger."""
    parts = []
    raga = program.header.raga
    for key in range(low, high + 1):
        pc, octave = (key - sa) % 12, (key - sa) // 12
        if pc not in raga.scale or not -1 <= octave <= 1:
            continue
        cls = "staff sa" if pc == 0 else "staff"
        parts.append(f'<line class="{cls}" x1="{left}" x2="{width}" y1="{y(key)}" y2="{y(key)}"/>')
        label = html.escape(note_token(pc, octave))
        parts.append(f'<text class="swara" x="{LEFT - 6}" y="{y(key) + 3}">{label}</text>')
    return parts


def _matras(program, performed: Timeline, start: float, end: float, x, top, bottom) -> list[str]:
    """Matra lines from sam onwards, with the taal's clap (X, 2, 3) and wave (0) signs."""
    taal = program.header.taal
    marks = taal.marks()
    parts = []
    count = int((performed.end - performed.body_start) / performed.beat) + 1
    for beat in range(count):
        at = performed.body_start + beat * performed.beat
        if not start <= at < end:
            continue
        mark = marks.get(beat % taal.beats)
        cls = "matra sam" if beat % taal.beats == 0 else ("matra vibhag" if mark else "matra")
        parts.append(f'<line class="{cls}" x1="{x(at)}" x2="{x(at)}" y1="{top}" y2="{bottom}"/>')
        if mark:
            parts.append(f'<text class="tala" x="{x(at) + 2}" y="{top - 3}">{mark}</text>')
    return parts


def _note(note: TimedNote, colour: str, x, y, meaning: str) -> str:
    token = html.escape(note_token(note.pc, note.octave))
    top = y(note.key) - PX_PER_SEMITONE / 2
    width = max(1.0, note.length * PX_PER_SECOND)
    title = f"<title>{token} at {note.start:.2f} s ({html.escape(meaning)})</title>"
    rect = (
        f'<rect class="note" x="{x(note.start):.1f}" y="{top:.1f}" width="{width:.1f}" '
        f'height="{PX_PER_SEMITONE}" rx="2" fill="{colour}">{title}</rect>'
    )
    if width < 12:
        return rect
    return (
        rect + f'<text class="token" x="{x(note.start) + 1:.1f}" y="{top - 2:.1f}">{token}</text>'
    )


def _heard(segment: Segment, x, y) -> str:
    top = y(segment.midi) - PX_PER_SEMITONE / 2 - 1
    width = max(1.0, (segment.end - segment.start) * PX_PER_SECOND)
    return (
        f'<rect class="heard" x="{x(segment.start):.1f}" y="{top:.1f}" width="{width:.1f}" '
        f'height="{PX_PER_SEMITONE + 2}" rx="2"/>'
    )


def _label(left: float, baseline: float, text: str, colour: str) -> str:
    return (
        f'<text class="op" x="{left:.1f}" y="{baseline}" fill="{colour}">{html.escape(text)}</text>'
    )


def _colour(instruction: Instruction | None) -> str:
    if instruction is None:
        return KINDS["rest (nop)"][0]
    return next(colour for colour, ops in KINDS.values() if instruction.op in ops)


def _spectrogram(recording: Recording, low: int, high: int, length: float) -> np.ndarray:
    """Loudness in dB (0 = loudest) on the score's own axes: a column every 1/PX_PER_SECOND s,
    a row every 1/PX_PER_SEMITONE semitone from `high` down to `low`."""
    signal, rate = recording.signal, recording.rate
    window = 1 << int(round(log2(0.09 * rate)))  # ~90 ms: fine enough to separate low semitones
    hop = rate / PX_PER_SECOND
    columns = int(length * PX_PER_SECOND)
    padded = np.concatenate([np.zeros(window // 2), signal, np.zeros(window)])
    starts = (np.arange(columns) * hop).astype(int)
    frames = padded[starts[:, None] + np.arange(window)[None, :]] * np.hanning(window)
    power = np.abs(np.fft.rfft(frames, axis=1)) ** 2
    rows = (high - low) * PX_PER_SEMITONE
    keys = high - (np.arange(rows) + 0.5) / PX_PER_SEMITONE
    bins = 440.0 * 2 ** ((keys - 69) / 12) * window / rate
    lower = np.clip(np.floor(bins).astype(int), 0, power.shape[1] - 2)
    fraction = np.clip(bins - lower, 0.0, 1.0)
    image = power[:, lower] * (1 - fraction) + power[:, lower + 1] * fraction
    db = 10 * np.log10(image.T + 1e-12)
    return np.clip(db - db.max(), SPECTRUM_FLOOR_DB, 0.0)


def _png(db: np.ndarray) -> str:
    """A light colour map (paper white to deep indigo), PNG-encoded by hand, base64."""
    level = (db - SPECTRUM_FLOOR_DB) / -SPECTRUM_FLOOR_DB  # 0 silent .. 1 loudest
    paper, ink = np.array([252, 250, 245]), np.array([70, 60, 150])
    rgb = (paper + (ink - paper) * level[..., None] ** 2).round().astype(np.uint8)
    raw = b"".join(b"\x00" + row.tobytes() for row in rgb)  # filter type 0 on every row

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        )

    header = struct.pack(">IIBBBBB", rgb.shape[1], rgb.shape[0], 8, 2, 0, 0, 0)
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
    data += chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")
    return base64.b64encode(data).decode("ascii")


def _page(program: Program, name: str, rows: list[str], output: str | None, heard: bool) -> str:
    header = program.header
    raga = header.raga
    facts = [f"Sa = {header.sa}", f"{header.tempo:g} s per note"]
    if header.taal:
        facts.append(f"{header.taal.title} ({header.taal.beats} matras): {header.taal.notation()}")
    legend = "".join(
        f'<span class="key" style="background:{colour}"></span>{kind}'
        for kind, (colour, _) in [("prelude", (PRELUDE_COLOUR, set())), *KINDS.items()]
    )
    if heard:
        legend += '<span class="key heardkey"></span>heard by <code>listen</code>'
    prints = f"<p>Prints: <code>{html.escape(output)}</code></p>" if output is not None else ""
    return PAGE.format(
        title=html.escape(f"{name}: {raga.title}"),
        raga=html.escape(raga.title),
        mood=html.escape(raga.mood),
        aaroh=html.escape(" ".join(note_token(pc, o) for pc, o in raga.prelude)),
        facts=html.escape(" · ".join(facts)),
        legend=legend,
        prints=prints,
        rows="\n".join(f'<div class="row">{row}</div>' for row in rows),
    )


PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{title}</title>
<style>
  body {{ font: 14px/1.5 system-ui, sans-serif; color: #2b2622; background: #fcfaf5;
         margin: 2rem auto; max-width: 1080px; padding: 0 1rem; }}
  h1 {{ font-weight: 600; margin-bottom: .2rem; }}
  .facts {{ color: #6b6158; margin-top: 0; }}
  .legend {{ display: flex; flex-wrap: wrap; gap: .3rem 1rem; align-items: center;
             margin: 1rem 0; }}
  .key {{ display: inline-block; width: 14px; height: 9px; border-radius: 2px; margin-right: 4px; }}
  .heardkey {{ border: 1.5px solid #111; background: none; }}
  .row {{ border-top: 1px solid #e8e1d6; padding: 4px 0; }}
  svg {{ display: block; width: 100%; height: auto; }}
  .staff {{ stroke: #e6ded2; stroke-width: 1; }}
  .staff.sa {{ stroke: #cdbfa9; stroke-width: 1.5; }}
  .swara {{ font-size: 10px; fill: #8a7d6f; text-anchor: end; }}
  .token {{ font-size: 9px; fill: #4a423b; }}
  .op {{ font: 11px ui-monospace, monospace; }}
  .time {{ font-size: 10px; fill: #a89b8c; }}
  .matra {{ stroke: #efe8dc; }}
  .matra.vibhag {{ stroke: #d9ccb8; }}
  .matra.sam {{ stroke: #c0563b; stroke-width: 1.5; }}
  .tala {{ font-size: 10px; fill: #c0563b; font-weight: 600; }}
  .note {{ opacity: .9; }}
  .heard {{ fill: none; stroke: #111; stroke-width: 1.2; }}
</style>
</head>
<body>
<h1>{title}</h1>
<p class="facts">{raga}: {mood}<br>Opening phrase: {aaroh}<br>{facts}</p>
{prints}
<div class="legend">{legend}</div>
{rows}
</body>
</html>
"""
