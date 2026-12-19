"""Any file as a raga: `sargam encode` and `sargam decode`.

`encode` turns a file's bytes into a Sargam program that prints them, composed in a raga and sealed
with a tihai. Played, carried through the air, recorded and `decode`d, the file comes back, and the
tihai proves it is the same file. Music as a data channel, like the modems that once sang data down
telephone lines, except every bit is also a note of a raga.

Each note can carry a base-5 digit (log2 5 = 2.32 bits), so the bytes are packed into large numbers,
CHUNK bytes at a time, and one function unpacks each number back into bytes:

    push N  call emit      # N = 256^len + the chunk's bytes, little-endian
    fn emit                # print N mod 256 and divide by 256, until only the leading 1 is left
"""

from __future__ import annotations

from sargam.assembler import compose_source
from sargam.decoder import decode
from sargam.errors import SargamError
from sargam.lexer import parse
from sargam.pitch import DEFAULT_SA
from sargam.ragas import Raga
from sargam.tihai import read_seal, seal
from sargam.vm import Machine

CHUNK = 12  # bytes per number: about 40 digits, eight seconds of melody at the default tempo
STEPS_PER_BYTE = 20  # instructions the VM runs per byte, with room to spare

EMIT = """
fn emit
  dup push 1 sub
  loop pop
    dup push 256 mod outc
    push 256 div
    dup push 1 sub
  end pop pop
ret
"""


def encode_bytes(data: bytes, raga: Raga, sa: str = DEFAULT_SA, tempo: float = 0.2) -> str:
    """A sealed Sargam program in `raga` that prints `data` (each byte as one character)."""
    lines = [EMIT]
    for start in range(0, len(data), CHUNK):
        chunk = data[start : start + CHUNK]
        # The leading 1 marks where the chunk ends, so zero bytes at its end are not lost.
        number = int.from_bytes(chunk + b"\x01", "little")
        lines.append(f"push {number} call emit")
    return seal(compose_source("\n".join(lines), raga, sa, tempo))


def decode_program(text: str) -> bytes:
    """Run an encoded program and return the bytes it prints. It must carry an intact tihai."""
    program = parse(text)
    found = read_seal(program)
    if found is None:
        raise SargamError(
            "this program has no tihai, so its contents cannot be trusted as a file",
            hint="programs made by 'sargam encode' end with a tihai",
        )
    if not found.intact:
        raise SargamError(found.describe(), hint="the recording was damaged: play it again")
    instructions = decode(program)
    machine = Machine(instructions, max_steps=STEPS_PER_BYTE * CHUNK * len(instructions) + 10_000)
    output = machine.run()
    if any(ord(char) > 255 for char in output):
        raise SargamError("this program prints characters that are not bytes; it is not a file")
    return output.encode("latin-1")
