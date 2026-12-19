"""Hearing the taal: which rhythmic cycle the tabla is playing, if any.

The transcriber already knows when the body starts (on sam) and how long a matra is. At every matra
it measures how sharply the bass band (where the bayan booms) jumps, and correlates that series
with each taal's bayan pattern (taal.py). The pattern of a taal that is really being played stands
out clearly; with no tabla, every pattern scores near zero.
"""

from __future__ import annotations

import numpy as np

from sargam.taal import TAALS, Taal

BASS_BAND = (60.0, 240.0)  # Hz: the bayan's boom and its overtones, below the dayan (>= 260 Hz)
WINDOW = 0.05  # seconds measured before and after each matra starts
MIN_SCORE = 4.5  # t-statistic the taal's bayan matras must reach; chance stays below 3
MIN_BAND_TOP = 115.0  # Hz: the band must hold the bayan's fundamental (95 Hz, rising)
MIN_CYCLES = 1.0  # at least one full cycle must be heard to name a taal


def detect_taal(
    signal: np.ndarray,
    rate: int,
    sam: float,
    matra: float,
    matras: int,
    ceiling: float | None = None,
) -> Taal | None:
    """The taal whose theka the recording plays from `sam` (seconds), or None if there is none.

    `ceiling` (Hz) lowers the top of the bass band, where the melody would otherwise be heard in
    it too. If that leaves too little of the band, no taal can be told, and none is claimed.
    """
    top = BASS_BAND[1] if ceiling is None else min(BASS_BAND[1], ceiling)
    if top < MIN_BAND_TOP:
        return None
    jumps = _bass_jumps(signal, rate, sam, matra, matras, top)
    if len(jumps) < 2 or np.std(jumps) == 0:
        return None
    best, best_score = None, MIN_SCORE
    for taal in TAALS.values():
        if matras < MIN_CYCLES * taal.beats:
            continue
        score = _score(jumps, taal)
        if score > best_score:
            best, best_score = taal, score
    return best


def _score(jumps: np.ndarray, taal: Taal) -> float:
    """How surely the bass jumps follow the taal's bayan pattern: Welch's t-statistic.

    It compares the jumps on the taal's bayan matras with those on the others, and grows with the
    number of matras heard, so a long recording is recognised with more confidence than a short
    one. Without a tabla (or with another taal) it stays near zero.
    """
    pattern = np.array([taal.bayan[k % taal.beats] for k in range(len(jumps))])
    on, off = jumps[pattern], jumps[~pattern]
    if len(on) < 2 or len(off) < 2:
        return 0.0
    spread = np.sqrt(on.var(ddof=1) / len(on) + off.var(ddof=1) / len(off))
    return float((on.mean() - off.mean()) / spread) if spread > 0 else 0.0


def _bass_jumps(
    signal: np.ndarray, rate: int, sam: float, matra: float, matras: int, top: float
) -> np.ndarray:
    """For each matra, the rise in bass-band energy across its start (log ratio)."""
    width = int(min(WINDOW, matra / 2) * rate)
    size = 1 << int(np.ceil(np.log2(2 * width)))
    freqs = np.fft.rfftfreq(size, 1 / rate)
    band = (freqs >= BASS_BAND[0]) & (freqs <= top)
    starts = np.round((sam + np.arange(matras) * matra) * rate).astype(int)
    inside = (starts - width >= 0) & (starts + width <= len(signal))
    starts = starts[: np.argmin(inside) if not inside.all() else len(starts)]
    if len(starts) == 0:
        return np.zeros(0)
    # All windows at once: one row per matra, before and after its start.
    offsets = np.arange(width)
    window = np.hanning(width)

    def band_energy(first: np.ndarray) -> np.ndarray:
        frames = signal[first[:, None] + offsets[None, :]] * window
        return np.sum(np.abs(np.fft.rfft(frames, size, axis=1))[:, band] ** 2, axis=1)

    before, after = band_energy(starts - width), band_energy(starts)
    return np.log((after + 1e-12) / (before + 1e-12))
