"""`sargam verify`: the round-trip proof for one program, in one command.

It renders the program to a WAV, transcribes the WAV with no other information, and checks that the
recovered source is byte-identical to the canonical original and that both run to the same result.
This is the same check the test suite runs on every example, made available to anyone.
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path

from sargam.decoder import Instruction, decode
from sargam.errors import SargamError, SargamRuntimeError
from sargam.formatter import canonical
from sargam.lexer import parse
from sargam.vm import Machine

from .channel import Room, over_the_air
from .synth import render
from .transcribe import transcribe_text
from .wavfile import write_wav


@dataclass(frozen=True)
class RoundTrip:
    original: str  # canonical source
    recovered: str
    seconds: float
    output_before: str
    output_after: str

    @property
    def identical(self) -> bool:
        return self.original == self.recovered

    @property
    def same_behaviour(self) -> bool:
        return self.output_before == self.output_after

    def first_difference(self) -> str:
        """Human-readable description of the first differing line (for failures)."""
        before, after = self.original.split("\n"), self.recovered.split("\n")
        for number, (a, b) in enumerate(zip(before, after), start=1):
            if a != b:
                return f"line {number}: expected '{a}', heard '{b}'"
        return f"expected {len(before)} lines, heard {len(after)}"


def verify(
    text: str,
    input_text: str = "",
    max_steps: int = 1_000_000,
    keep: Path | None = None,
    room: Room | None = None,
    meend: bool = False,
    human: int | None = None,
) -> RoundTrip:
    """Play, listen and compare. Raises SargamError if the original itself is invalid.

    With a `room`, the audio first travels through the simulated room (speakers, air, microphone);
    with `meend`, it is played legato, close notes joined by glides; with `human` (a seed), it is
    sung by a simulated imperfect performer.
    """
    program = parse(text)
    instructions = decode(program)  # an invalid program is reported before any audio is made
    original = canonical(program)
    samples, rate = render(program, meend=meend, human=human)
    if room is not None:
        samples = over_the_air(samples, rate, room)
    with tempfile.TemporaryDirectory() as folder:
        wav = keep or Path(folder) / "verify.wav"
        write_wav(wav, samples, rate)
        recovered = transcribe_text(wav)
    before = _behaviour(instructions, input_text, max_steps)
    try:
        after = _behaviour(decode(parse(recovered)), input_text, max_steps)
    except SargamError as err:
        after = f"<recovered source is invalid: {err}>"
    return RoundTrip(original, recovered, len(samples) / rate, before, after)


def _behaviour(instructions: list[Instruction], input_text: str, max_steps: int) -> str:
    """Output, plus how the run ended, so runtime errors are compared too."""
    machine = Machine(instructions, input_text=input_text, max_steps=max_steps)
    try:
        machine.run()
    except SargamRuntimeError as err:
        return "".join(machine.output) + f"\n<stopped: {err.message}>"
    return "".join(machine.output)
