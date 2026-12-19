"""A synthesised tabla playing a taal's theka: one bol (stroke) per matra.

The tabla is a pair of drums. The dayan (right, treble) is tuned to Sa: the black paste (syahi) on
its head makes its overtones nearly harmonic, which is why it can be tuned at all. The bayan (left,
bass) is untuned and booms, its pitch rising as the palm presses the skin.

Each bol is built from a few strokes:

    na   dayan rim, ringing          dha  = na + ge
    tin  dayan centre, softer, airy  dhin = tin + ge
    ti   dayan, short and dry        dhi  = ti + ge
    ta   dayan, damped               ge   bayan, open boom
    ka   bayan, a flat slap (no ring)

Only bols with `ge` ring the bayan, and their pattern over the cycle identifies the taal (taal.py).
"""

from __future__ import annotations

import numpy as np

from sargam.taal import Taal

TABLA_PEAK = 0.12  # quieter than the melody, like the drone, so `listen` hears the notes
BAYAN_HZ = 95.0  # rising by BAYAN_RISE over a stroke
BAYAN_PARTIALS = (1.0, 0.7, 0.35)  # its overtones survive a laptop speaker that cannot play 95 Hz
DAYAN_LOWEST = 260.0  # Hz: the dayan is a small drum, tuned to Sa at or above this
BAYAN_RISE = 1.15
STROKE_SECONDS = 0.35

# Dayan strokes: (strength of the first five modes, decay time in seconds)
DAYAN = {
    "na": ((1.0, 0.6, 0.45, 0.3, 0.2), 0.12),
    "tin": ((0.5, 0.8, 0.35, 0.2, 0.1), 0.10),
    "ti": ((0.6, 0.4, 0.2, 0.1, 0.05), 0.04),
    "ta": ((0.8, 0.4, 0.2, 0.1, 0.05), 0.03),
}
BOLS = {
    "na": ("na", None),
    "tin": ("tin", None),
    "ti": ("ti", None),
    "ta": ("ta", None),
    "ge": (None, "ge"),
    "ka": (None, "ka"),
    "dha": ("na", "ge"),
    "dhin": ("tin", "ge"),
    "dhi": ("ti", "ge"),
}


def theka(
    taal: Taal, sa_hz: float, start: int, matra: int, matras: int, length: int, rate: int
) -> np.ndarray:
    """The theka from sample `start`, one bol every `matra` samples, for `matras` beats."""
    out = np.zeros(length)
    dayan_hz = sa_hz
    while dayan_hz < DAYAN_LOWEST:
        dayan_hz *= 2  # tuned to Sa, in an octave a small drum can reach
    sounds = {bol: _bol(bol, dayan_hz, rate) for bol in set(taal.theka)}
    for beat in range(matras):
        at = start + beat * matra
        if at >= length:
            break
        sound = sounds[taal.theka[beat % taal.beats]]
        end = min(length, at + len(sound))
        out[at:end] += sound[: end - at]
    return out


def _bol(bol: str, sa_hz: float, rate: int) -> np.ndarray:
    dayan, bayan = BOLS[bol]
    t = np.arange(int(STROKE_SECONDS * rate)) / rate
    sound = np.zeros_like(t)
    if dayan:
        modes, decay = DAYAN[dayan]
        for number, strength in enumerate(modes, start=1):
            if sa_hz * number < 0.45 * rate:
                sound += strength * np.exp(-t / decay) * np.sin(2 * np.pi * sa_hz * number * t)
    if bayan == "ge":
        # The pitch glides up as the palm presses: integrate the frequency to get the phase.
        freq = BAYAN_HZ * (1 + (BAYAN_RISE - 1) * (1 - np.exp(-t / 0.08)))
        phase = 2 * np.pi * np.cumsum(freq) / rate
        boom = sum(strength * np.sin(n * phase) for n, strength in enumerate(BAYAN_PARTIALS, 1))
        sound += 1.4 * np.exp(-t / 0.18) * boom
    elif bayan == "ka":
        # A slap: a few milliseconds of low thud, gone at once (fixed seed: deterministic).
        thud = np.random.default_rng(7).normal(0.0, 1.0, len(t)) * np.exp(-t / 0.006)
        sound += 0.5 * np.convolve(thud, np.ones(40) / 40, mode="same")
    attack = np.minimum(1.0, t / 0.002)
    return sound * attack / 2.5 * TABLA_PEAK
