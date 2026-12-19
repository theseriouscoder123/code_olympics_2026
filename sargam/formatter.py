"""Canonical source text.

There is exactly one canonical way to write any Sargam program. The composer emits it, `sargam fmt`
rewrites to it, and the audio transcriber reconstructs it, which is what makes "program -> audio ->
program" checkable byte for byte.

Canonical form: `raag`, `sa`, `tempo` (and `taal`, if any) header lines in that order, `---`, then
one phrase per line, notes separated by single spaces, each phrase ending in ` ,`. No comments, LF
line endings.
"""

from __future__ import annotations

from collections.abc import Iterable

from sargam.lexer import Program
from sargam.ragas import note_token

NoteSpec = tuple[int, int]  # (pitch class, octave)


def format_tempo(tempo: float) -> str:
    """Tempo as written in a header: at most 2 decimals, no trailing zeros.

    Tempo is only meaningful to 10 ms (the transcriber measures it from audio).
    """
    return f"{round(tempo, 2):g}"


def render(
    raga_name: str,
    sa: str,
    tempo: float,
    phrases: Iterable[Iterable[NoteSpec]],
    taal: str | None = None,
) -> str:
    """Write canonical source from plain note data."""
    lines = [f"raag {raga_name}", f"sa {sa}", f"tempo {format_tempo(tempo)}"]
    lines += [f"taal {taal}"] if taal else []
    lines.append("---")
    for phrase in phrases:
        lines.append(" ".join(note_token(pc, octave) for pc, octave in phrase) + " ,")
    return "\n".join(lines) + "\n"


def canonical(program: Program) -> str:
    """Canonical text of a parsed program (comments and layout are dropped)."""
    header = program.header
    phrases = [[(note.pc, note.octave) for note in phrase.notes] for phrase in program.phrases]
    taal = header.taal.name if header.taal else None
    return render(header.raga.name, header.sa, header.tempo, phrases, taal)
