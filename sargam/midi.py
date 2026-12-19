"""Write a program's performance as a Standard MIDI File, so any notation or music program opens it.

The WAV from `sargam play` is for listening and for `sargam listen`; a MIDI file is for musicians:
it opens in MuseScore, GarageBand or a DAW as editable notes. It carries the same performance as
the WAV, event for event:

* track 1, the melody (General MIDI reed organ, the nearest to a harmonium): the prelude, then
  every phrase, with the same timing as `play`, and with meend glides as pitch bends;
* track 2, the tanpura drone (GM sitar), plucked in the same cycle as the synthesised one;
* track 3, with a taal, the theka on the percussion channel: the dayan as bongo and conga strokes,
  the bayan as a low conga (General MIDI has no tabla).

The file is written by hand (the format is simple) to keep numpy the only dependency. One beat
is set to one second, so a tick is simply 1/480 s.
"""

from __future__ import annotations

import struct
from math import cos, pi
from dataclasses import dataclass

from sargam.audio.synth import ARTICULATION_GAP, MEEND_SEMITONES, MEEND_SHARE
from sargam.lexer import Program
from sargam.performance import timeline
from sargam.pitch import parse_note_name

TICKS = 480  # per beat; the tempo below makes a beat one second
MICROSECONDS_PER_BEAT = 1_000_000
REED_ORGAN, SITAR = 20, 104  # General MIDI programs (0-based)
MELODY, DRONE, DRUMS = 0, 1, 9  # channels; 9 is General MIDI percussion
BEND_RANGE = 12  # semitones, set by RPN 0 so a glide of any size within an octave fits
PLUCK_EVERY, PLUCK_LENGTH = 1.13, 1.1  # seconds, as the synthesised tanpura
DAYAN_KEYS = {"na": 60, "ta": 60, "tin": 62, "ti": 63}  # hi bongo, mute and open hi conga
BAYAN_KEY = 64  # low conga
BEND_STEPS = 8  # pitch-bend messages per glide


@dataclass(frozen=True)
class Event:
    """A MIDI message at a time in seconds. `order` breaks ties: note-offs before note-ons."""

    seconds: float
    order: int
    data: bytes


def to_midi(program: Program, meend: bool = False) -> bytes:
    """The performance of `program` (as `sargam play` renders it) as a type-1 MIDI file."""
    header = program.header
    title = f"Raag {header.raga.title}, Sa = {header.sa}" + (
        f", {header.taal.title}" if header.taal else ""
    )
    melody, end, body_start = _melody(program, meend)
    tracks = [
        _track([_meta(0x03, title), _meta(0x51, MICROSECONDS_PER_BEAT.to_bytes(3, "big"))], end),
        _track(_named("melody (harmonium)", MELODY, REED_ORGAN) + melody, end),
        _track(_named("tanpura", DRONE, SITAR) + _drone(header.sa, end), end),
    ]
    if header.taal:
        tracks.append(_track([_meta(0x03, "tabla")] + _tabla(program, body_start), end))
    return b"MThd" + struct.pack(">IHHH", 6, 1, len(tracks), TICKS) + b"".join(tracks)


def _melody(program: Program, meend: bool) -> tuple[list[Event], float, float]:
    """Melody events, the end of the performance and the start of the body, in seconds."""
    performed = timeline(program)
    events = _bend_range()
    for note in performed.prelude:
        events += _note(note.start, note.length, note.key)
    for phrase in performed.phrases:
        keys = [note.key for note in phrase]
        events += _phrase(phrase[0].start, performed.beat, keys, meend)
    return events, performed.end, performed.body_start


def _phrase(start: float, beat: float, keys: list[int], meend: bool) -> list[Event]:
    """One phrase. With meend, each group of close notes is one held key, bent from note to note."""
    events: list[Event] = []
    for first, last in _groups(keys, meend):
        at = start + first * beat
        length = (last - first + 1) * beat - ARTICULATION_GAP
        events += _note(at, length, keys[first])
        for index in range(first + 1, last + 1):
            frm, to = keys[index - 1] - keys[first], keys[index] - keys[first]
            events += _bends(start + index * beat, MEEND_SHARE * beat, frm, to)
        if last > first:
            events.append(_bend_event(at + length, 0))  # straight again for the next note
    return events


def _groups(keys: list[int], meend: bool) -> list[tuple[int, int]]:
    """(first, last) indices of notes sung in one breath, as the synthesiser groups them.

    A group also ends where the pitch would drift beyond the bend range from its held key; the
    WAV would glide on there, the MIDI file re-strikes the note.
    """
    groups: list[tuple[int, int]] = []
    first = 0
    for index in range(1, len(keys) + 1):
        joined = (
            meend
            and index < len(keys)
            and 0 < abs(keys[index] - keys[index - 1]) <= MEEND_SEMITONES
            and abs(keys[index] - keys[first]) <= BEND_RANGE
        )
        if not joined:
            groups.append((first, index - 1))
            first = index
    return groups


def _bends(start: float, length: float, frm: int, to: int) -> list[Event]:
    """A raised-cosine glide from `frm` to `to` semitones, as the synthesiser's meend."""
    return [
        _bend_event(
            start + length * step / BEND_STEPS,
            frm + (to - frm) * (0.5 - 0.5 * cos(pi * step / BEND_STEPS)),
        )
        for step in range(BEND_STEPS + 1)
    ]


def _bend_event(seconds: float, semitones: float) -> Event:
    value = max(0, min(16383, 8192 + round(semitones / BEND_RANGE * 8192)))
    return Event(seconds, 1, bytes([0xE0 | MELODY, value & 0x7F, value >> 7]))


def _bend_range() -> list[Event]:
    """RPN 0 (pitch-bend sensitivity) = BEND_RANGE semitones on the melody channel."""
    cc = 0xB0 | MELODY
    data = [(101, 0), (100, 0), (6, BEND_RANGE), (38, 0), (101, 127), (100, 127)]
    return [Event(0.0, 0, bytes([cc, number, value])) for number, value in data]


def _drone(sa_name: str, end: float) -> list[Event]:
    sa = parse_note_name(sa_name)
    assert sa is not None
    strings = (sa - 5, sa, sa, sa - 12)  # Pa below Sa, Sa, Sa, low Sa: as the synthesised tanpura
    events: list[Event] = []
    for index in range(int(end / PLUCK_EVERY) + 1):
        at = index * PLUCK_EVERY
        events += _note(at, min(PLUCK_LENGTH, end - at), strings[index % 4], DRONE, velocity=50)
    return events


def _tabla(program: Program, body_start: float) -> list[Event]:
    from sargam.audio.tabla import BOLS
    from sargam.taal import matra_positions

    header = program.header
    taal = header.taal
    assert taal is not None
    lengths = [len(phrase.notes) for phrase in program.phrases]
    last = max((p[-1] for p in matra_positions(lengths, header.tempo) if p), default=0)
    events: list[Event] = []
    for beat in range(last + 1):
        at = body_start + beat * header.tempo
        dayan, bayan = BOLS[taal.theka[beat % taal.beats]]
        accent = 100 if beat % taal.beats == 0 else 80  # sam is struck hardest
        if dayan:
            events += _note(at, 0.1, DAYAN_KEYS[dayan], DRUMS, accent)
        if bayan:
            events += _note(at, 0.1, BAYAN_KEY, DRUMS, accent)
    return events


def _note(at: float, length: float, key: int, channel: int = MELODY, velocity: int = 90):
    return [
        Event(at, 2, bytes([0x90 | channel, key, velocity])),
        Event(at + length, 0, bytes([0x80 | channel, key, 0])),
    ]


def _named(name: str, channel: int, program: int) -> list[Event]:
    return [_meta(0x03, name), Event(0.0, 0, bytes([0xC0 | channel, program]))]


def _meta(kind: int, data: str | bytes) -> Event:
    payload = data.encode("utf-8") if isinstance(data, str) else data
    return Event(0.0, 0, bytes([0xFF, kind]) + _varlen(len(payload)) + payload)


def _track(events: list[Event], end: float) -> bytes:
    body = bytearray()
    now = 0
    for event in sorted(events, key=lambda e: (round(e.seconds * TICKS), e.order)):
        tick = round(event.seconds * TICKS)
        body += _varlen(tick - now) + event.data
        now = tick
    body += _varlen(max(0, round(end * TICKS) - now)) + b"\xff\x2f\x00"  # end of track
    return b"MTrk" + struct.pack(">I", len(body)) + bytes(body)


def _varlen(value: int) -> bytes:
    """MIDI's variable-length quantity: 7 bits per byte, high bit set on all but the last."""
    out = [value & 0x7F]
    value >>= 7
    while value:
        out.append(0x80 | (value & 0x7F))
        value >>= 7
    return bytes(reversed(out))
