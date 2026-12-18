"""Command-line interface: `sargam <command> ...`.

Every user mistake surfaces as a SargamError and is printed with its location and hint; exit codes
are 0 = ok, 1 = Sargam error (notation, grammar, runtime, audio), 2 = usage error (argparse).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sargam import __version__
from sargam.assembler import compose_source
from sargam.decoder import Instruction, Op, decode
from sargam.errors import SargamError, SargamRuntimeError
from sargam.explain import listing, trace
from sargam.formatter import canonical
from sargam.lexer import DEFAULT_TEMPO, parse, parse_sa, parse_tempo
from sargam.pitch import DEFAULT_SA
from sargam.ragas import RAGAS, get_raga
from sargam.vm import DEFAULT_MAX_STEPS, Machine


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


def load_program(path: str) -> list[Instruction]:
    """Read, parse, grammar-check and decode a .sargam file."""
    return decode(parse(read_source(path)))


def cmd_check(args: argparse.Namespace) -> int:
    program = parse(read_source(args.file))
    instructions = decode(program)
    print(f"ok: {len(instructions)} phrases in {program.header.raga.title}, no besur notes")
    return 0


def cmd_explain(args: argparse.Namespace) -> int:
    program = parse(read_source(args.file))
    instructions = decode(program)
    if args.trace:
        input_text = read_source(args.input) if args.input else ""
        print(trace(instructions, input_text=input_text, limit=args.steps))
    else:
        print(listing(program, instructions))
    return 0


def cmd_fmt(args: argparse.Namespace) -> int:
    text = canonical(parse(read_source(args.file)))
    if args.write:
        write_text(args.file, text)
    else:
        sys.stdout.write(text)
    return 0


def write_text(path: str, text: str) -> None:
    """Write a generated file with LF endings, turning OS failures into Sargam errors."""
    try:
        Path(path).write_text(text, encoding="utf-8", newline="\n")
    except OSError as err:
        raise SargamError(f"cannot write '{path}': {err.strerror}") from None


def cmd_compose(args: argparse.Namespace) -> int:
    raga = get_raga(args.raag)
    sa = parse_sa(args.sa) if args.sa else DEFAULT_SA
    tempo = parse_tempo(args.tempo) if args.tempo else DEFAULT_TEMPO
    text = compose_source(read_source(args.file), raga, sa=sa, tempo=tempo)
    if args.output:
        write_text(args.output, text)
    else:
        sys.stdout.write(text)
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    instructions = load_program(args.file)
    machine = Machine(instructions, input_text=_program_input(args, instructions))
    machine.max_steps = args.max_steps
    try:
        machine.run()
    except SargamRuntimeError:
        # Show what the program printed before it failed; it usually explains how far it got.
        _write_output(machine)
        raise
    _write_output(machine)
    return 0


def _program_input(args: argparse.Namespace, instructions: list[Instruction]) -> str:
    if args.input is not None:
        return read_source(args.input)
    if any(ins.op is Op.READ for ins in instructions):
        return sys.stdin.read()
    return ""


def _write_output(machine: Machine) -> None:
    sys.stdout.write("".join(machine.output))
    sys.stdout.flush()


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

    explain = commands.add_parser("explain", help="show how each phrase becomes an instruction")
    explain.add_argument("file", help="a .sargam source file")
    explain.add_argument("--trace", action="store_true", help="run it and show the stack per step")
    explain.add_argument("--input", metavar="FILE", help="input text for --trace")
    explain.add_argument(
        "--steps", type=_positive_int, default=200, metavar="N", help="steps to trace (200)"
    )
    explain.set_defaults(handler=cmd_explain)

    fmt = commands.add_parser("fmt", help="rewrite a program in canonical form")
    fmt.add_argument("file", help="a .sargam source file")
    fmt.add_argument("-w", "--write", action="store_true", help="overwrite the file")
    fmt.set_defaults(handler=cmd_fmt)

    compose = commands.add_parser("compose", help="compose a .sasm program into notes of a raga")
    compose.add_argument("file", help="a .sasm assembly file")
    compose.add_argument("--raag", required=True, choices=sorted(RAGAS), help="the raga to use")
    compose.add_argument("--sa", metavar="NOTE", help=f"tonic for audio (default {DEFAULT_SA})")
    compose.add_argument("--tempo", metavar="SEC", help=f"seconds per note ({DEFAULT_TEMPO})")
    compose.add_argument("-o", "--output", metavar="FILE", help="write here instead of stdout")
    compose.set_defaults(handler=cmd_compose)

    run = commands.add_parser("run", help="run a program")
    run.add_argument("file", help="a .sargam source file")
    run.add_argument("--input", metavar="FILE", help="text the program reads (default: stdin)")
    run.add_argument(
        "--max-steps",
        type=_positive_int,
        default=DEFAULT_MAX_STEPS,
        metavar="N",
        help=f"stop after N instructions (default {DEFAULT_MAX_STEPS:,})",
    )
    run.set_defaults(handler=cmd_run)
    return parser


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        value = 0
    if value <= 0:
        raise argparse.ArgumentTypeError(f"'{text}' is not a positive whole number")
    return value


def main(argv: list[str] | None = None) -> int:
    # Programs may print any Unicode; a legacy console encoding must not turn that into a traceback.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    args = build_parser().parse_args(argv)
    try:
        return args.handler(args)
    except SargamError as err:
        source = _source_for_error(args)
        print(err.render(source, getattr(args, "file", None)), file=sys.stderr)
        return 1


def _source_for_error(args: argparse.Namespace) -> str | None:
    # Re-read the file only to show the offending line; if that fails, show the bare error.
    path = getattr(args, "file", None)
    if path is None:
        return None
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


if __name__ == "__main__":
    sys.exit(main())
