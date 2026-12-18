"""WAV input/output on the standard-library `wave` module, with friendly errors.

Rendering always writes 16-bit stereo PCM. Reading accepts what a user might plausibly feed `listen`:
mono or stereo, 8/16/24/32-bit PCM, at common sample rates, and returns float samples in [-1, 1].
"""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

from sargam.errors import AudioError

MIN_RATE = 8_000
MAX_RATE = 192_000


def write_wav(path: str | Path, samples: np.ndarray, sample_rate: int) -> None:
    """Write int16 samples shaped (n, channels)."""
    channels = 1 if samples.ndim == 1 else samples.shape[1]
    try:
        with wave.open(str(path), "wb") as wav:
            wav.setnchannels(channels)
            wav.setsampwidth(2)
            wav.setframerate(sample_rate)
            wav.writeframes(np.ascontiguousarray(samples, dtype="<i2").tobytes())
    except OSError as err:
        raise AudioError(f"cannot write '{path}': {err.strerror or err}") from None


def read_wav(path: str | Path) -> tuple[np.ndarray, int]:
    """Read a PCM WAV file -> (float64 samples shaped (n, channels), sample rate)."""
    if not Path(path).is_file():
        raise AudioError(f"cannot find file '{path}'")
    try:
        with wave.open(str(path), "rb") as wav:
            channels = wav.getnchannels()
            width = wav.getsampwidth()
            rate = wav.getframerate()
            raw = wav.readframes(wav.getnframes())
    except (wave.Error, EOFError) as err:
        detail = f" ({err})" if str(err) else ""
        raise AudioError(
            f"'{path}' is not a readable WAV file{detail}",
            hint="Sargam reads uncompressed PCM .wav files, like the ones 'sargam play' writes",
        ) from None
    except OSError as err:
        raise AudioError(f"cannot read '{path}': {err.strerror or err}") from None

    if not MIN_RATE <= rate <= MAX_RATE:
        raise AudioError(f"unsupported sample rate {rate} Hz in '{path}'")
    if channels < 1:
        raise AudioError(f"'{path}' has no audio channels")
    samples = _decode_pcm(raw, width, path)
    frames = len(samples) // channels
    return samples[: frames * channels].reshape(frames, channels), rate


def _decode_pcm(raw: bytes, width: int, path: str | Path) -> np.ndarray:
    if width == 1:  # 8-bit WAV is unsigned
        return (np.frombuffer(raw, dtype=np.uint8).astype(np.float64) - 128.0) / 128.0
    if width == 2:
        return np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
    if width == 3:
        usable = len(raw) - len(raw) % 3
        bytes3 = np.frombuffer(raw[:usable], dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        values = bytes3[:, 0] | (bytes3[:, 1] << 8) | (bytes3[:, 2] << 16)
        values = np.where(values >= 1 << 23, values - (1 << 24), values)
        return values.astype(np.float64) / float(1 << 23)
    if width == 4:
        return np.frombuffer(raw, dtype="<i4").astype(np.float64) / float(1 << 31)
    raise AudioError(f"unsupported sample width of {width * 8} bits in '{path}'")
