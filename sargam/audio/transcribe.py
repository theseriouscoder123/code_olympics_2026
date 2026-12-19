"""Recording -> program: find the notes, measure their pitch, rebuild the exact source.

Steps (SPEC section 7.2):

1. Read the WAV and keep the melody channel (left, or the only one).
2. Segment by loudness: a sounding stretch is a note; a short silence separates notes, a long one
   (>= PHRASE_GAP) separates phrases.
3. Measure each note's pitch with YIN, a standard autocorrelation-style pitch detector.
4. The first phrase is the calibration prelude (the raga's scale, Sa to upper Sa). It gives the
   tonic, which raga it is, and the tempo; every other note is read relative to that tonic.
5. Write the result in canonical form, so it can be compared with the original byte for byte.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from sargam.errors import AudioError
from sargam.formatter import render
from sargam.lexer import MAX_TEMPO, MIN_TEMPO, Program, parse
from sargam.pitch import MAX_SA_MIDI, MIN_SA_MIDI, hz_to_midi, midi_to_hz, midi_to_name
from sargam.ragas import MAX_OCTAVE, MIN_OCTAVE, RAGAS, Raga, note_token
from sargam.taal import Taal, matra_positions

from .rhythm import detect_taal
from .spectral import QUIET_MIN, BackgroundPitch
from .wavfile import read_wav

# Silence longer than this is a phrase boundary; shorter is just the gap between two notes. It sits
# between the synth's articulation gap (25 ms) and its phrase rest (200 ms) with margin both ways.
PHRASE_GAP = 0.11
MIN_NOTE = 0.03  # sounding stretches shorter than this are clicks or noise, not notes
HOP = 0.002  # loudness envelope resolution
LOUDNESS_WINDOW = (
    0.010  # at least ~2/3 of a period of the lowest note (65 Hz), so a note never flickers
)
# A frame is "sounding" when it rises this far from the background towards a typical note's level.
# The background is the quietest loudness nearby: zero for a clean stereo melody channel, or the
# drone's level when a mono export has mixed the drone in.
SOUNDING_RATIO = 0.3
# ... and a note must, at its loudest, rise at least this far: a drone string's pluck swells above
# the background for a moment but never reaches the level of a sung or played note.
NOTE_PEAK_RATIO = 0.5
# A new note starts where loudness rises this much within ONSET_SPAN (a note's attack takes 8 ms).
ONSET_DB = 4.0
ONSET_SPAN = 0.03  # an attack, blurred by the smoothing window and by echoes
ONSET_DIP_DB = 3.5  # ... and the level just before it must be at least this far below the note's
ONSET_WINDOW = 0.02  # longer than one period of the lowest note (65 Hz = 15 ms)
# Notes joined by a glide (meend) are separated by the beat, as measured on the prelude.
BLIP_SHARE = 0.4  # a body sound shorter than this share of a prelude note is not a note
GLIDE_SKIP = 0.3  # share of a beat to skip at the start of a note reached by a glide
BACKGROUND_WINDOW = 2.2  # longer than the longest note (tempo <= 2 s), so it always spans a gap
# Gaps quieter than this (relative to the notes) count as silence: the melody is alone.
ACCOMPANIED = 0.01

MIN_HZ = 55.0  # below mandra Sa of the lowest allowed tonic (C3 -> C2 = 65 Hz)
MAX_HZ = 2100.0  # above taar Ni of the highest allowed tonic (B4 -> A#6 = 1865 Hz)
YIN_THRESHOLD = 0.15
# The tuning reference follows the notes of the last few seconds (at least a few notes): long
# enough that one wayward note barely moves it, short enough to keep up with a drifting singer.
TUNING_SECONDS = 2.5
RAGA_PULL = 0.6  # a pitch this close to a raga note, with a non-raga note on its other side
TUNING_NOTES = 3
MAX_DETUNE = 0.4  # semitones a note may sit away from the expected pitch before we give up


@dataclass(frozen=True)
class Segment:
    """One detected note: where it sounds (seconds) and its pitch as a fractional MIDI number."""

    start: float
    end: float
    midi: float


def transcribe(path: str | Path) -> Program:
    """Read a recording made by `sargam play` and return the program it encodes."""
    return parse(transcribe_text(path))


def transcribe_text(path: str | Path) -> str:
    """Like `transcribe`, but return the canonical source text."""
    samples, rate = read_wav(path)
    melody = samples[:, 0]
    phrases = detect_phrases(melody, rate)
    if not phrases:
        raise AudioError(f"'{path}' is silent: no notes found")
    prelude, body = phrases[0], phrases[1:]
    sa, raga = calibrate(prelude)
    tempo = measure_tempo(phrases)
    tuning = Tuning(sa, prelude, raga.scale)
    notes = [[tuning.note(segment) for segment in phrase] for phrase in body]
    taal = _hear_taal(samples, rate, body, tempo)
    return render(raga.name, midi_to_name(round(sa)), tempo, notes, taal.name if taal else None)


def _hear_taal(
    samples: np.ndarray, rate: int, body: list[list[Segment]], tempo: float
) -> Taal | None:
    """The taal the tabla plays (on the accompaniment channel, or in the mix), if any."""
    if not body:
        return None
    stereo = samples.shape[1] > 1
    accompaniment = samples[:, 1] if stereo else samples[:, 0]
    # In a mono recording the melody shares the bass band with the bayan: listen only below the
    # lowest note it plays (a slightly flat note still stays out).
    lowest = min(segment.midi for phrase in body for segment in phrase)
    ceiling = None if stereo else midi_to_hz(lowest - 1)
    positions = matra_positions([len(phrase) for phrase in body], tempo)
    # If there is a taal, every note sits on a matra: fit the grid to the onsets themselves, which
    # absorbs the rounding of the tempo and any drift between the player's and recorder's clocks.
    matras = np.array([k for phrase in positions for k in phrase], dtype=float)
    onsets = np.array([segment.start for phrase in body for segment in phrase])
    if len(onsets) >= 2 and np.ptp(matras) > 0:
        matra, sam = np.polyfit(matras, onsets, 1)
    else:
        matra, sam = tempo, onsets[0]
    return detect_taal(accompaniment, rate, float(sam), float(matra), int(matras[-1]) + 1, ceiling)


# ---------------------------------------------------------------------------------------------
# Segmentation
# ---------------------------------------------------------------------------------------------


def detect_phrases(signal: np.ndarray, rate: int) -> list[list[Segment]]:
    """Split the melody into phrases of notes, each with its measured pitch."""
    hop = _hop_samples(rate)
    loud = _loudness(signal, rate)
    if loud.size == 0 or np.max(loud) <= 1e-4:
        return []
    # A typical note's loudness, robust to a few louder or quieter notes and to long silences.
    level = np.percentile(loud[loud > 0.05 * np.max(loud)], 75)
    background = _rolling_min(loud, max(1, int(BACKGROUND_WINDOW * rate / hop)))
    # A recording with no gaps at all is one long sound, not silence: never let the background
    # estimate climb to the level of the notes themselves.
    background = np.minimum(background, 0.5 * level)
    sounding = loud > background + SOUNDING_RATIO * np.maximum(level - background, 0)
    measure = _pitch_method(signal, rate, sounding, background, level)

    phrases: list[list[Segment]] = []
    current: list[Segment] = []
    previous_end = None
    for start, end, firm in _split_at_onsets(_runs(sounding), signal, len(loud), rate):
        # Convert with the hop actually used (a whole number of samples), or times drift.
        start_s, end_s = start * hop / rate, end * hop / rate
        if end_s - start_s < MIN_NOTE:
            continue
        floor = background[start:end].mean()
        if loud[start:end].max() < floor + NOTE_PEAK_RATIO * max(level - floor, 0):
            continue
        if previous_end is not None and start_s - previous_end >= PHRASE_GAP and current:
            phrases.append(current)
            current = []
        a, b = int(start_s * rate), int(end_s * rate)
        segment = Segment(start_s, end_s, measure(a, b, start_s))
        if not firm and current and _same_note(current[-1], segment, previous_end):
            # A swell without a dip and without a change of pitch: the same note, beating.
            current[-1] = Segment(current[-1].start, end_s, current[-1].midi)
        else:
            current.append(segment)
        previous_end = end_s
    if current:
        phrases.append(current)
    if not phrases:
        return phrases
    return _split_legato(_drop_blips(phrases), measure, rate)


def _drop_blips(phrases: list[list[Segment]]) -> list[list[Segment]]:
    """Remove sounds far shorter than any note, then regroup the phrases around the gaps left.

    A drum stroke landing on a drone pluck can, for a moment, sound as loud as a note. But every
    note sounds for most of a beat, and the prelude (always clean and first) shows how long that
    is in this recording, so anything much shorter in the body is not a note.
    """
    prelude, body = phrases[0], [segment for phrase in phrases[1:] for segment in phrase]
    if len(prelude) < 2 or not body:
        return phrases
    sounding = float(np.median([note.end - note.start for note in prelude]))
    kept = [s for s in body if s.end - s.start >= BLIP_SHARE * sounding]
    regrouped: list[list[Segment]] = []
    for segment in kept:
        if regrouped and segment.start - regrouped[-1][-1].end < PHRASE_GAP:
            regrouped[-1].append(segment)
        else:
            regrouped.append([segment])
    return [prelude] + regrouped


def _split_legato(
    phrases: list[list[Segment]], measure: Callable[[int, int, float], float], rate: int
) -> list[list[Segment]]:
    """Separate notes that sound as one long stretch: joined by a meend, or by an echo.

    No gap and no attack separates them, but every note still lasts one beat, and the prelude
    says how long a beat is (the median gap between its onsets, which one merged pair cannot
    move), and how much of it sounds in this recording (echoes lengthen notes; quiet tails shorten
    them). So a stretch that sounds for n beats is cut into n pieces, each measured after its
    glide. Neighbouring pieces with the same pitch are joined again: a single note held long by an
    echo stays one note. The prelude itself is split the same way, before the raga is identified.
    """
    prelude = phrases[0]
    if len(prelude) < 2:
        return phrases
    beat = float(np.median(np.diff([note.start for note in prelude])))
    silent = beat - float(np.median([note.end - note.start for note in prelude[:-1]]))
    return [_split_stretches(phrase, beat, silent, measure, rate) for phrase in phrases]


def _split_stretches(
    phrase: list[Segment],
    beat: float,
    silent: float,
    measure: Callable[[int, int, float], float],
    rate: int,
) -> list[Segment]:
    notes: list[Segment] = []
    for index, segment in enumerate(phrase):
        # Up to the next stretch's start if there is one: that is exact, whatever the echo.
        if index + 1 < len(phrase):
            span = phrase[index + 1].start - segment.start
        else:
            span = segment.end - segment.start + silent
        count = max(1, int(round(span / beat)))
        notes += _legato_notes(segment, count, beat, measure, rate)
    return notes


def _legato_notes(
    segment: Segment,
    count: int,
    beat: float,
    measure: Callable[[int, int, float], float],
    rate: int,
) -> list[Segment]:
    if count < 2:
        return [segment]
    notes: list[Segment] = []
    for index in range(count):
        start = segment.start + index * beat
        end = segment.end if index == count - 1 else start + beat
        # Skip the glide, but keep at least half a beat to measure: the last note of a stretch
        # can sound for less than a beat when its release is quick.
        skip = min(GLIDE_SKIP * beat, max(0.0, end - start - beat / 2)) if index else 0.0
        try:
            midi = measure(int((start + skip) * rate), int(end * rate), start)
        except AudioError:
            if not notes:
                raise
            midi = notes[-1].midi  # nothing clear to hear: the echo of the note before
        if notes and abs(midi - notes[-1].midi) < 0.5:
            notes[-1] = Segment(notes[-1].start, end, notes[-1].midi)
        else:
            notes.append(Segment(start, end, midi))
    return notes


def _same_note(previous: Segment, segment: Segment, previous_end: float | None) -> bool:
    joined = previous_end is not None and abs(segment.start - previous_end) < 1e-9
    return joined and abs(segment.midi - previous.midi) < 0.5


def _pitch_method(
    signal: np.ndarray, rate: int, sounding: np.ndarray, background: np.ndarray, level: float
) -> Callable[[int, int, float], float]:
    """YIN when the gaps between notes are silent; background subtraction when they are not.

    A clean melody channel keeps the exact, well-tested YIN path. A mono mix (melody and drone) or
    a recording made with a microphone has a background, and gets the method built for that.
    """
    hop = _hop_samples(rate)
    if np.median(background) <= ACCOMPANIED * level:
        return lambda a, b, at: _note_pitch(signal[a:b], rate, at)
    quiet = [(a * hop, b * hop) for a, b in _runs(~sounding) if (b - a) * hop >= QUIET_MIN * rate]
    return BackgroundPitch(signal, rate, quiet, MIN_HZ, MAX_HZ).pitch


def _split_at_onsets(
    runs: list[tuple[int, int]], signal: np.ndarray, frames: int, rate: int
) -> list[tuple[int, int, bool]]:
    """Split sounding stretches where a new note starts inside them: (start, end, firm).

    In a room, reverberation fills the short gap between two notes, so they sound as one stretch.
    A note's attack still stands out as a sudden rise in loudness (the direct sound reaches the
    microphone before the echoes), so split there. A clean recording has no such rise inside a
    stretch, and is left as it was.

    A rise out of a dip is a *firm* onset: a new note, even the same note again. A note beating
    against the drone also swells without a dip, so a rise without one is only a candidate, kept
    by the caller if the pitch changes across it.
    """
    hop = _hop_samples(rate)
    lag = max(1, int(ONSET_SPAN * rate / hop))
    shortest = int(MIN_NOTE * rate / hop)
    # Loudness over a full period of the lowest note, so a low note's own ripple is not an attack;
    # shifted so its frames are centred where the segmentation's frames are.
    smooth = _loudness(signal, rate, ONSET_WINDOW)
    shift = int(round((ONSET_WINDOW - LOUDNESS_WINDOW) / 2 * rate / hop))
    smooth = np.concatenate([np.full(shift, smooth[0] if len(smooth) else 0.0), smooth])
    smooth = np.pad(smooth[:frames], (0, max(0, frames - len(smooth))), mode="edge")
    level_db = 20 * np.log10(smooth + 1e-9)
    rise = np.zeros_like(level_db)
    rise[lag:] = level_db[lag:] - level_db[:-lag]
    # Frames where the rise peaks above the threshold (the steepest moment of an attack).
    peaks = np.zeros_like(rise, dtype=bool)
    peaks[1:-1] = (rise[1:-1] >= ONSET_DB) & (rise[1:-1] >= rise[:-2]) & (rise[1:-1] > rise[2:])
    candidates = np.flatnonzero(peaks)
    split: list[tuple[int, int, bool]] = []
    for start, end in runs:
        onsets, firm = [start], [True]
        typical = np.median(level_db[start:end])
        lo, hi = np.searchsorted(candidates, [start + shortest, end - shortest])
        for frame in candidates[lo:hi]:
            # An attack rises out of a dip (a gap, or an echo dying away). A note beating against
            # the drone swells and fades too, but never sinks far below its usual level.
            if frame - onsets[-1] >= shortest:
                onsets.append(int(frame) - lag // 2)  # the rise is centred half a lag back
                firm.append(level_db[frame - lag : frame].min() <= typical - ONSET_DIP_DB)
        bounds = onsets + [end]
        split += list(zip(bounds[:-1], bounds[1:], firm))
    return split


def _hop_samples(rate: int) -> int:
    return max(1, int(HOP * rate))


def _loudness(signal: np.ndarray, rate: int, seconds: float = LOUDNESS_WINDOW) -> np.ndarray:
    hop = _hop_samples(rate)
    window = max(hop, int(seconds * rate))
    power = np.concatenate([[0.0], np.cumsum(signal**2)])
    starts = np.arange(0, max(0, len(signal) - window + 1), hop)
    return np.sqrt((power[starts + window] - power[starts]) / window)


def _rolling_min(values: np.ndarray, width: int) -> np.ndarray:
    """Minimum over a centred window of `width` frames (edges padded with the edge value)."""
    padded = np.pad(values, (width // 2, width - 1 - width // 2), mode="edge")
    return np.lib.stride_tricks.sliding_window_view(padded, width).min(axis=1)


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """(start, end) index pairs of consecutive True values."""
    padded = np.concatenate([[False], mask, [False]]).astype(np.int8)
    edges = np.flatnonzero(np.diff(padded))
    return list(zip(edges[::2], edges[1::2]))


# ---------------------------------------------------------------------------------------------
# Pitch (YIN)
# ---------------------------------------------------------------------------------------------


def _note_pitch(note: np.ndarray, rate: int, at: float) -> float:
    """Median YIN pitch over the steady middle of a note, as a fractional MIDI number."""
    max_lag = int(rate / MIN_HZ)
    window = max_lag + 64
    trim = len(note) // 5  # skip attack and release
    steady = note[trim : len(note) - trim]
    if len(steady) < window + max_lag:
        steady = note  # short note: use all of it
    if len(steady) < window + max_lag:
        raise AudioError(
            f"note at {at:.2f}s is too short to measure",
            hint="render with a slower tempo (e.g. 'sargam play --tempo 0.25')",
        )
    hop = max(1, (len(steady) - window - max_lag) // 4)
    estimates = []
    for start in range(0, len(steady) - window - max_lag + 1, hop):
        hz = yin(steady[start : start + window + max_lag], rate, window, max_lag)
        if hz is not None:
            estimates.append(hz_to_midi(hz))
    if not estimates:
        raise AudioError(f"no clear pitch in the note at {at:.2f}s")
    return float(np.median(estimates))


def yin(frame: np.ndarray, rate: int, window: int, max_lag: int) -> float | None:
    """Fundamental frequency of one frame (de Cheveigne & Kawahara, 2002), or None if unvoiced."""
    min_lag = max(2, int(rate / MAX_HZ))
    x = frame - np.mean(frame)
    if np.sqrt(np.mean(x**2)) < 1e-4:
        return None  # silence has no pitch
    # Difference function d(tau) = sum (x[j] - x[j+tau])^2, via energies and an FFT correlation.
    size = 1 << int(np.ceil(np.log2(window + max_lag + 1)))
    spectrum_a = np.fft.rfft(x[:window], size)
    spectrum_b = np.fft.rfft(x[: window + max_lag], size)
    cross = np.fft.irfft(np.conj(spectrum_a) * spectrum_b, size)[: max_lag + 1]
    energy = np.concatenate([[0.0], np.cumsum(x**2)])
    lags = np.arange(max_lag + 1)
    diff = energy[window] + (energy[lags + window] - energy[lags]) - 2 * cross
    # Cumulative mean normalisation makes the threshold independent of loudness.
    normalised = np.ones_like(diff)
    running = np.cumsum(diff[1:])
    normalised[1:] = diff[1:] * lags[1:] / np.where(running == 0, 1, running)

    candidates = np.flatnonzero(normalised[min_lag:] < YIN_THRESHOLD)
    if candidates.size == 0:
        return None
    tau = candidates[0] + min_lag
    while tau + 1 <= max_lag and normalised[tau + 1] < normalised[tau]:
        tau += 1  # walk down to the bottom of the dip
    if 1 <= tau < max_lag:  # parabolic interpolation for sub-sample accuracy
        a, b, c = normalised[tau - 1], normalised[tau], normalised[tau + 1]
        denominator = a - 2 * b + c
        offset = 0.5 * (a - c) / denominator if denominator else 0.0
    else:
        offset = 0.0
    return rate / (tau + offset)


# ---------------------------------------------------------------------------------------------
# Calibration and note naming
# ---------------------------------------------------------------------------------------------


def calibrate(prelude: list[Segment]) -> tuple[float, Raga]:
    """From the opening phrase: Sa's pitch (fractional MIDI, absorbs small detuning) and the raga.

    Each raga has a unique opening phrase (its aaroh, or its chalan for a zig-zag raga such as Gaud
    Sarang), so matching the notes heard against every raga's phrase identifies it.
    """
    if len(prelude) < 6:
        raise _prelude_error(f"the opening phrase has {len(prelude)} notes")
    first, last = prelude[0].midi, prelude[-1].midi
    if abs(last - first - 12) > 2 * MAX_DETUNE:
        raise _prelude_error("the opening phrase does not span an octave from Sa to upper Sa")
    sa = (first + last - 12) / 2
    if not MIN_SA_MIDI - 0.5 <= sa <= MAX_SA_MIDI + 0.5:
        raise _prelude_error(f"its Sa ({midi_to_name(round(sa))}) is outside the supported range")

    # A singer may drift while announcing the raga: the octave from Sa to upper Sa shows by how
    # much, so judge the notes between against a tuning that moves steadily from one to the other.
    drift = last - first - 12
    span = prelude[-1].start - prelude[0].start
    scale = []
    for segment in prelude[:-1]:
        moved = drift * ((segment.start - prelude[0].start) / span - 0.5) if span > 0 else 0.0
        semitones = segment.midi - sa - moved
        if abs(semitones - round(semitones)) > MAX_DETUNE:
            raise _prelude_error(f"the note at {segment.start:.2f}s is between two notes")
        scale.append(round(semitones))
    for raga in RAGAS.values():
        if tuple(scale) == tuple(pc + 12 * octave for pc, octave in raga.prelude[:-1]):
            return sa, raga
    spelled = " ".join(note_token(pc % 12, 0) for pc in scale)
    raise _prelude_error(f"its notes ({spelled}) are not the opening phrase of a known raga")


def _prelude_error(problem: str) -> AudioError:
    return AudioError(
        f"cannot identify the raga: {problem}",
        hint="recordings must start with the raga's opening phrase from Sa to upper Sa, as "
        "'sargam play' renders them (see 'sargam ragas')",
    )


def measure_tempo(phrases: list[list[Segment]]) -> float:
    """Seconds per note, from note onsets inside phrases (averaged over every interval)."""
    span = sum(phrase[-1].start - phrase[0].start for phrase in phrases)
    intervals = sum(len(phrase) - 1 for phrase in phrases)
    tempo = round(span / intervals, 2)
    if not MIN_TEMPO <= tempo <= MAX_TEMPO:
        raise AudioError(f"measured tempo {tempo}s per note is outside {MIN_TEMPO}-{MAX_TEMPO}s")
    return tempo


class Tuning:
    """Names notes relative to Sa, following a performer whose tuning drifts.

    A machine stays exactly on the Sa the prelude announced. A person singing does not: over a
    minute the whole performance can sink or rise by a third of a semitone, while each note is
    also a little off on its own. Judged against the prelude's Sa alone, a drifting singer's notes
    would soon fall between two notes. So the reference follows the drift: it is Sa plus the
    median of how far the notes of the last few seconds sat from their nearest notes. A single
    wayward note barely moves a median; a slow drift moves it steadily.
    """

    def __init__(self, sa: float, prelude: list[Segment], scale: tuple[int, ...] = ()) -> None:
        self.sa = sa
        self.scale = scale
        self.recent: deque[tuple[float, float]] = deque()  # (time, error) of recent notes
        for segment in prelude:  # the prelude's notes are known to sit on the scale
            self._remember(segment.start, segment.midi - sa - round(segment.midi - sa))

    def _remember(self, time: float, error: float) -> None:
        self.recent.append((time, error))
        while len(self.recent) > TUNING_NOTES and time - self.recent[0][0] > TUNING_SECONDS:
            self.recent.popleft()

    def note(self, segment: Segment) -> tuple[int, int]:
        # Notes outside the raga are kept as heard; the grammar reports them when the program runs.
        offset = float(np.median([error for _, error in self.recent]))
        semitones = segment.midi - self.sa - offset
        nearest, allowed = self._hear(semitones)
        if abs(semitones - nearest) > allowed:
            raise AudioError(
                f"the note at {segment.start:.2f}s is out of tune "
                f"({semitones - nearest:+.2f} semitones from the nearest note)"
            )
        self._remember(segment.start, offset + semitones - nearest)
        octave, pc = divmod(nearest, 12)
        if not MIN_OCTAVE <= octave <= MAX_OCTAVE:
            raise AudioError(f"the note at {segment.start:.2f}s is outside the three octaves")
        return pc, octave

    def _hear(self, semitones: float) -> tuple[int, float]:
        """The note heard, and how far from it the pitch may be: the nearest note, within
        MAX_DETUNE; but a pitch between a note of the raga and a note outside it is heard, as a
        listener hears it, as the raga's note, within RAGA_PULL."""
        below = int(np.floor(semitones))
        in_raga = [note for note in (below, below + 1) if note % 12 in self.scale]
        if len(in_raga) == 1 and abs(semitones - in_raga[0]) <= RAGA_PULL:
            return in_raga[0], RAGA_PULL
        return round(semitones), MAX_DETUNE
