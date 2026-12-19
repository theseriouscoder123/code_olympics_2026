"""Regenerate every example .sargam from its .sasm source: `make examples`.

Examples are never edited by hand. Each `<name>_<raga>.sargam` is composed from `<name>.sasm`, and
the golden tests fail if a checked-in file drifts from what the composer produces.
"""

from __future__ import annotations

from pathlib import Path

from sargam.assembler import compose_source
from sargam.bf import bf_to_sasm
from sargam.ragas import get_raga

EXAMPLES_DIR = Path(__file__).resolve().parent

# Which ragas each program is composed into. Hello appears in all four to show that one program
# sounds different in every raga but means the same thing.
EXAMPLES: dict[str, tuple[str, ...]] = {
    "hello": ("bhupali", "malkauns", "yaman", "bhairav", "khamaj"),
    "countdown": ("malkauns",),
    "fizzbuzz": ("yaman",),
    "fibonacci": ("bhairav",),
    "cat": ("bhupali",),
    "factorial": ("khamaj",),
    "bf_hello": ("bhairav",),  # from bf_hello.bf: Brainfuck translated into a raga
}


def generated_files() -> dict[Path, str]:
    """Map each example .sargam path to the text the composer produces for it."""
    files = {}
    for name, ragas in EXAMPLES.items():
        sasm = _sasm_source(name)
        for raga in ragas:
            files[EXAMPLES_DIR / f"{name}_{raga}.sargam"] = compose_source(sasm, get_raga(raga))
    return files


def _sasm_source(name: str) -> str:
    bf_file = EXAMPLES_DIR / f"{name}.bf"
    if bf_file.exists():
        return bf_to_sasm(bf_file.read_text(encoding="utf-8"))
    return (EXAMPLES_DIR / f"{name}.sasm").read_text(encoding="utf-8")


def main() -> None:
    for path, text in generated_files().items():
        path.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {path.relative_to(EXAMPLES_DIR.parent)}")


if __name__ == "__main__":
    main()
