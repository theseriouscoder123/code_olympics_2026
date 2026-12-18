"""Command-line interface: `sargam <command> ...`.

Every user mistake surfaces as a SargamError and is printed with its location and hint; exit codes are
0 = ok, 1 = Sargam error (notation, grammar, runtime, audio), 2 = usage error (argparse).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sargam import __version__
from sargam.errors import SargamError
from sargam.lexer import parse
from sargam.ragas import RAGAS


def read_source(path: str) -> str:
    """Read a text file, turning OS-level failures into friendly Sargam errors."""
    file = Path(path)
    if not file.is_file():
        raise SargamError(f"cannot find file '{path}'")
    try:
        return file.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise SargamError(f"'{path}' is not a UTF-8 text file") from None
    except OSError as err:
        raise SargamError(f"cannot read '{path}': {err.strerror}") from None


def cmd_ragas(args: argparse.Namespace) -> int:
    for raga in RAGAS.values():
        print(f"{raga.name:<10} {raga.tokens():<15} {raga.mood}")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    program = parse(read_source(args.file))
    raga = program.header.raga
    print(f"ok: {len(program.phrases)} phrases in {raga.title}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sargam",
        description="A programming language where every program is a raga.",
    )
    parser.add_argument("--version", action="version", version=f"sargam {__version__}")
    commands = parser.add_subparsers(dest="command", required=True, metavar="<command>")

    ragas = commands.add_parser("ragas", help="list the ragas and their notes")
    ragas.set_defaults(handler=cmd_ragas)

    check = commands.add_parser("check", help="check a program's notation and grammar")
    check.add_argument("file", help="a .sargam source file")
    check.set_defaults(handler=cmd_check)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.handler(args)
    except SargamError as err:
        source = _source_for_error(args)
        print(err.render(source, getattr(args, "file", None)), file=sys.stderr)
        return 1


def _source_for_error(args: argparse.Namespace) -> str | None:
    # Re-read the file only to show the offending line; if that fails too, show the error without it.
    path = getattr(args, "file", None)
    if path is None:
        return None
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


if __name__ == "__main__":
    sys.exit(main())
