"""A simulated room between a laptop's speakers and a phone's microphone: `sargam air`.

A program should survive being *played*, not just written to a file and read back. This models
what happens to the sound on the way, one standard and explainable effect at a time, so the
transcriber can be tested against each and the limits can be measured (docs/ROBUSTNESS.md):

* **Both speakers reach one microphone.** Melody (left) and drone (right) arrive mixed, the right
  speaker slightly later and quieter, because it is further away.
* **Small speakers.** A laptop speaker cannot reproduce bass: a high-pass filter removes most of the
  fundamental of low notes, so the pitch must come from their harmonics. A low-pass filter models
  the microphone's limited treble.
* **The room.** Reverberation: a few early reflections, then an exponentially decaying tail of
  diffuse noise (the usual statistical model of a room's impulse response, with time RT60 to decay
  by 60 dB).
* **Noise.** Steady background noise (fans, traffic) at a chosen signal-to-noise ratio, pink so most
  of it is low, as in a real room.
* **Two clocks.** The speaker's and microphone's sample clocks never agree exactly: everything plays
  a little fast or slow, which also shifts every pitch slightly.
* **Gain.** The recording level is whatever the phone picked.

Every effect is deterministic for a given seed, so tests and reports are reproducible.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

SPEED_OF_SOUND = 343.0  # m/s


@dataclass(frozen=True)
class Room:
    """How harsh the trip through the air is. The defaults are a quiet room, mic near the laptop."""

    noise_db: float = 30.0  # signal-to-noise ratio of the recording
    rt60: float = 0.3  # seconds for the reverberation to decay by 60 dB; 0 = no room
    wet: float = 0.25  # reverberant energy relative to the direct sound (mic distance)
    bass_cut: float = 200.0  # Hz: the speaker's high-pass corner
    treble_cut: float = 7000.0  # Hz: the microphone's low-pass corner
    drift: float = 0.002  # relative clock difference (0.002 = 0.2%, about 3.5 cents)
    distance_gap: float = 0.5  # metres further from the mic that the right speaker is
    gain: float = 0.5  # recording level
    seed: int = 0


def over_the_air(samples: np.ndarray, rate: int, room: Room = Room()) -> np.ndarray:
    """Stereo int16 samples as rendered -> mono int16 samples, as a microphone in `room` hears."""
    rng = np.random.default_rng(room.seed)
    stereo = samples.astype(np.float64) / 32768.0
    if stereo.ndim == 1:
        stereo = stereo[:, None]
    sound = _both_speakers(stereo, rate, room.distance_gap)
    sound = _band_limit(sound, rate, room.bass_cut, room.treble_cut)
    if room.rt60 > 0 and room.wet > 0:
        sound = _reverberate(sound, rate, room.rt60, room.wet, rng)
    sound = _clock_drift(sound, room.drift)
    sound = _add_noise(sound, room.noise_db, rng)
    peak = np.max(np.abs(sound)) or 1.0
    sound = sound / peak * room.gain
    return np.round(np.clip(sound, -1.0, 1.0) * 32767).astype(np.int16)


def _both_speakers(stereo: np.ndarray, rate: int, gap_metres: float) -> np.ndarray:
    # Sound falls off with distance: the further speaker is delayed and a little quieter.
    left = stereo[:, 0]
    if stereo.shape[1] == 1:
        return left.copy()
    delay = int(round(gap_metres / SPEED_OF_SOUND * rate))
    right = np.concatenate([np.zeros(delay), stereo[:, 1]])[: len(left)]
    return left + 0.8 * right


def _band_limit(sound: np.ndarray, rate: int, low: float, high: float) -> np.ndarray:
    """A gentle (12 dB/octave each side) band-pass, applied in the frequency domain."""
    spectrum = np.fft.rfft(sound)
    freqs = np.fft.rfftfreq(len(sound), 1 / rate)
    with np.errstate(divide="ignore"):
        ratio_low = np.where(freqs > 0, low / np.maximum(freqs, 1e-9), np.inf)
    highpass = 1 / np.sqrt(1 + ratio_low**4) if low > 0 else 1.0
    lowpass = 1 / np.sqrt(1 + (freqs / high) ** 4) if high > 0 else 1.0
    return np.fft.irfft(spectrum * highpass * lowpass, len(sound))


def _reverberate(
    sound: np.ndarray, rate: int, rt60: float, wet: float, rng: np.random.Generator
) -> np.ndarray:
    """Direct sound plus a room response: early reflections, then a decaying diffuse tail."""
    length = int(rt60 * rate)
    t = np.arange(length) / rate
    tail = rng.normal(0.0, 1.0, length) * 10 ** (-3 * t / rt60)  # -60 dB at t = rt60
    tail[: int(0.005 * rate)] = 0.0  # the diffuse tail builds up after the first reflections
    for delay_ms, strength in ((7, 0.6), (11, -0.45), (17, 0.35), (23, -0.3)):
        tail[int(delay_ms / 1000 * rate)] += strength * 4.0
    tail *= np.sqrt(wet / np.sum(tail**2))  # reverberant energy relative to the direct path
    response = np.concatenate([[1.0], tail])
    size = 1 << int(np.ceil(np.log2(len(sound) + len(response))))
    wet_sound = np.fft.irfft(np.fft.rfft(sound, size) * np.fft.rfft(response, size), size)
    return wet_sound[: len(sound)]


def _clock_drift(sound: np.ndarray, drift: float) -> np.ndarray:
    # The microphone samples (1 + drift) times as fast as the speaker plays: the recording is
    # stretched in time and every pitch drops by the same ratio. Linear interpolation is enough
    # for such a small change.
    if drift == 0:
        return sound
    positions = np.arange(0, len(sound) - 1, 1 / (1 + drift))
    return np.interp(positions, np.arange(len(sound)), sound)


def _add_noise(sound: np.ndarray, snr_db: float, rng: np.random.Generator) -> np.ndarray:
    """Pink noise (power falling 3 dB per octave) at `snr_db` below the signal's power."""
    if snr_db == float("inf"):
        return sound
    white = np.fft.rfft(rng.normal(0.0, 1.0, len(sound)))
    shape = 1 / np.sqrt(np.maximum(np.arange(len(white)), 1))
    pink = np.fft.irfft(white * shape, len(sound))
    signal_power = np.mean(sound[np.abs(sound) > 1e-6] ** 2) if np.any(sound) else 0.0
    pink *= np.sqrt(signal_power / 10 ** (snr_db / 10) / max(np.mean(pink**2), 1e-20))
    return sound + pink
