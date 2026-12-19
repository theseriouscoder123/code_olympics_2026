"""Pitch of a note heard over a background: a drone, room noise, or both.

YIN (in transcribe.py) measures the period of whatever it hears, so it needs the melody alone. In a
mono mix the tanpura's Sa and Pa strings ring under every note. When the melody plays Sa they agree
with it, but under other notes they pull YIN to Sa, Pa or an octave. A microphone in a room always
hears that mix, since both speakers reach it.

So for such recordings the transcriber listens the way the ear separates a singer from a drone.
1. **Learn the background** from the quiet stretches between phrases, where only the drone (and any
   noise) sounds: the magnitude spectrum of each stretch.
2. **Subtract it** from each note's spectrum, keeping what is new in the note: the melody.
3. **Find the fundamental** by harmonic sum: the candidate pitch whose harmonics (f, 2f, 3f ...)
   hold the most of what is left. A wrong octave explains only half the harmonics, so it loses.
4. **Refine** with the exact peak of the fundamental (parabolic interpolation on a log scale).
"""

from __future__ import annotations

import numpy as np

from sargam.errors import AudioError
from sargam.pitch import A4_HZ, A4_MIDI, hz_to_midi, midi_to_hz

FFT_SIZE = 1 << 16  # zero-padded, so peaks can be located to a small fraction of a semitone
QUIET_MIN = 0.06  # seconds; a background stretch must be at least this long to measure its spectrum
NEIGHBOURS = 4  # background stretches nearest a note; the drone changes as its strings are plucked
OVERSUBTRACT = 1.5  # remove a little more than the measured background, to cover a fresh pluck
PIECE_SECONDS = 0.15  # long notes are measured in pieces of about this length
HARMONICS = 8
STEPS_PER_SEMITONE = 40  # resolution of the log-frequency grid the harmonic sum works on
CANDIDATE_STEP = 4  # candidates every 1/10 semitone
TOLERANCE = 10  # grid steps: a harmonic may sit up to 1/4 semitone from where it is expected


class BackgroundPitch:
    """Measures the notes of one recording, subtracting the background around each of them."""

    def __init__(
        self, signal: np.ndarray, rate: int, quiet: list[tuple[int, int]], low: float, high: float
    ):
        self.signal = signal
        self.rate = rate
        self.quiet = quiet
        self.quiet_centres = np.array([(a + b) / 2 for a, b in quiet])
        self.cache: dict[tuple[int, int], np.ndarray] = {}
        self.low_midi, self.high_midi = hz_to_midi(low), hz_to_midi(high)
        self._build_grid()

    def pitch(self, start: int, end: int, at: float) -> float:
        """Pitch (fractional MIDI) of the note in samples [start, end).

        A long note is measured in pieces and the median taken. Over a whole long note a vibrato
        is resolved into sidebands either side of the true pitch, and a peak can land on one; a
        short piece sees the vibrato only as a slight blur, and the median of the pieces cancels it.
        """
        trim = (end - start) // 5  # skip attack and release
        first, last = start + trim, end - trim
        piece = int(PIECE_SECONDS * self.rate)
        count = max(1, (last - first) // piece)
        size = (last - first) // count
        pitches = [
            self._measure(first + i * size, first + (i + 1) * size, start, end, at)
            for i in range(count)
        ]
        return float(np.median(pitches))

    def _measure(self, a: int, b: int, start: int, end: int, at: float) -> float:
        residual = np.maximum(
            _spectrum(self.signal[a:b]) - OVERSUBTRACT * self._background(start, end, b - a), 0.0
        )
        if not np.any(residual > 0):
            raise AudioError(f"no clear pitch in the note at {at:.2f}s")
        return self._refine(residual, self._harmonic_sum(residual))

    # -- background ------------------------------------------------------------------------------

    def _background(self, start: int, end: int, length: int) -> np.ndarray:
        """The loudest of the nearest background spectra, each measured over the note's length."""
        if not self.quiet:
            return np.zeros(FFT_SIZE // 2 + 1)
        nearest = np.argsort(np.abs(self.quiet_centres - (start + end) / 2))[:NEIGHBOURS]
        return np.max([self._quiet_spectrum(int(index), length) for index in nearest], axis=0)

    def _quiet_spectrum(self, index: int, length: int) -> np.ndarray:
        # The same window length as the note, so both spectra have the same resolution and scale.
        key = (index, length)
        if key not in self.cache:
            a, b = self.quiet[index]
            if b - a > length:
                a += (b - a - length) // 2
                b = a + length
            self.cache[key] = _spectrum(self.signal[a:b])
        return self.cache[key]

    # -- harmonic sum ----------------------------------------------------------------------------

    def _build_grid(self) -> None:
        # Map each FFT bin to a step on a log-frequency grid, so "within 1/4 semitone" is the same
        # width at every pitch and the search over candidates becomes array arithmetic.
        freqs = np.fft.rfftfreq(FFT_SIZE, 1 / self.rate)
        self.base = self.low_midi - 1  # the grid starts a semitone below the lowest candidate
        usable = (freqs >= midi_to_hz(self.base)) & (freqs < 0.45 * self.rate)
        midi = A4_MIDI + 12 * np.log2(freqs[usable] / A4_HZ)
        steps = np.round((midi - self.base) * STEPS_PER_SEMITONE).astype(int)
        self.bins = np.flatnonzero(usable)
        self.steps = steps
        self.grid_size = int(steps.max()) + 1
        lowest = STEPS_PER_SEMITONE  # = low_midi on the grid
        highest = int((self.high_midi - self.base) * STEPS_PER_SEMITONE)
        self.candidates = np.arange(lowest, highest + 1, CANDIDATE_STEP)
        offsets = np.round(12 * np.log2(np.arange(1, HARMONICS + 1)) * STEPS_PER_SEMITONE)
        self.offsets = offsets.astype(int)
        self.weights = 1 / np.sqrt(np.arange(1, HARMONICS + 1))  # the fundamental counts most

    def _harmonic_sum(self, residual: np.ndarray) -> float:
        """The candidate frequency (Hz) whose harmonics hold the most of the residual."""
        grid = np.zeros(self.grid_size + 2 * TOLERANCE)
        np.maximum.at(grid, self.steps + TOLERANCE, residual[self.bins])
        held = np.lib.stride_tricks.sliding_window_view(grid, 2 * TOLERANCE + 1).max(axis=1)
        positions = self.candidates[:, None] + self.offsets[None, :]
        inside = positions < len(held)
        values = np.where(inside, held[np.minimum(positions, len(held) - 1)], 0.0)
        best = self.candidates[int(np.argmax(values @ self.weights))]
        return midi_to_hz(self.base + best / STEPS_PER_SEMITONE)

    def _refine(self, residual: np.ndarray, rough_hz: float) -> float:
        """Exact pitch from every harmonic's peak, weighted by its strength and number.

        A low note's fundamental can sit within a few Hz of a drone partial, which bends its
        peak; its upper harmonics are further apart in Hz and pin the frequency down. Each
        harmonic h at f_h votes for f_h / h (a least-squares fit of f_h = h * f0).
        """
        votes, weights = [], []
        for h in range(1, HARMONICS + 1):
            if rough_hz * h >= 0.45 * self.rate:
                break
            found = _peak(residual, rough_hz * h, self.rate)
            if found is not None:
                hz, strength = found
                votes.append(hz / h)
                weights.append(strength * h * h)
        if not votes:
            return hz_to_midi(rough_hz)
        return hz_to_midi(float(np.average(votes, weights=weights)))


def _peak(residual: np.ndarray, near_hz: float, rate: int) -> tuple[float, float] | None:
    """The strongest peak within 1/4 semitone of `near_hz`: (frequency, magnitude), or None.

    A parabola through the top bin and its neighbours on a log scale finds the true frequency of a
    Hann-windowed sine to a small fraction of a bin.
    """
    resolution = rate / FFT_SIZE
    lo = int(near_hz * 2 ** (-0.25 / 12) / resolution)
    hi = min(int(near_hz * 2 ** (0.25 / 12) / resolution) + 1, len(residual) - 2)
    if hi <= lo:
        return None
    top = lo + int(np.argmax(residual[lo : hi + 1]))
    if top < 1 or not np.all(residual[top - 1 : top + 2] > 0):
        return None
    a, b, c = np.log(residual[top - 1 : top + 2])
    curvature = a - 2 * b + c
    if curvature >= 0:
        return None  # not a peak: the strongest bin is at the edge of a slope
    offset = 0.5 * (a - c) / curvature
    return (top + offset) * resolution, float(residual[top])


def _spectrum(samples: np.ndarray) -> np.ndarray:
    """Magnitude spectrum with a Hann window, scaled so a sine of amplitude A peaks near A."""
    window = np.hanning(len(samples))
    return np.abs(np.fft.rfft(samples * window, FFT_SIZE)) / (np.sum(window) / 2)
