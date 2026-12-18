"""Command-line interface: `sargam <command> ...`.

Every user mistake surfaces as a SargamError and is printed with its location and hint; exit codes
are 0 = ok, 1 = Sargam error (notation, grammar, runtime, audio), 2 = usage error (argparse).
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import replace
from pathlib import Path

from sargam import __version__
from sargam.assembler import compose_source
from sargam.audio.synth import render
from sargam.audio.transcribe import transcribe_text
from sargam.audio.wavfile import write_wav
from sargam.bf import bf_to_sasm
from sargam.audio.roundtrip import verify
from sargam.disasm import convert, disassemble
from sargam.decoder import Instruction, Op, decode, diagnose
from sargam.errors import SargamError, SargamRuntimeError
from sargam.explain import listing, trace
from sargam.formatter import canonical, format_tempo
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
    text = read_source(args.file)
    problems = diagnose(text)
    if not problems:
        program = parse(text)
        print(f"ok: {len(program.phrases)} phrases in {program.header.raga.title}, no besur notes")
        return 0
    for problem in problems:
        print(problem.render(text, args.file) + "\n", file=sys.stderr)
    count = len(problems)
    print(f"{count} problem{'s' if count != 1 else ''} found", file=sys.stderr)
    return 1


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
        write_exact(text)
    return 0


def write_exact(text: str) -> None:
    """Write to stdout as UTF-8 with no newline translation (Windows would add '\\r').

    Generated source must match byte for byte on every OS, and program output is written exactly as
    the program produced it.
    """
    sys.stdout.flush()
    if hasattr(sys.stdout, "buffer"):
        sys.stdout.buffer.write(text.encode("utf-8", errors="backslashreplace"))
        sys.stdout.buffer.flush()
    else:  # e.g. captured output in tests
        sys.stdout.write(text)


def write_text(path: str, text: str) -> None:
    """Write a generated file with LF endings, turning OS failures into Sargam errors."""
    try:
        Path(path).write_text(text, encoding="utf-8", newline="\n")
    except OSError as err:
        raise SargamError(f"cannot write '{path}': {err.strerror}") from None


def cmd_compose(args: argparse.Namespace) -> int:
    _compose_and_write(read_source(args.file), args)
    return 0


def cmd_bf(args: argparse.Namespace) -> int:
    sasm = bf_to_sasm(read_source(args.file))
    if args.sasm:
        write_exact(sasm)
        return 0
    try:
        _compose_and_write(sasm, args)
    except SargamError as err:
        # The generated .sasm is ours, so its line numbers mean nothing to the user.
        raise SargamError(f"cannot compose the translation: {err.message}") from None
    return 0


def _compose_and_write(sasm: str, args: argparse.Namespace) -> None:
    raga = get_raga(args.raag)
    sa = parse_sa(args.sa) if args.sa else DEFAULT_SA
    tempo = parse_tempo(args.tempo) if args.tempo else DEFAULT_TEMPO
    text = compose_source(sasm, raga, sa=sa, tempo=tempo)
    if args.output:
        write_text(args.output, text)
    else:
        write_exact(text)


def cmd_disasm(args: argparse.Namespace) -> int:
    write_exact(disassemble(load_program(args.file)))
    return 0


def cmd_convert(args: argparse.Namespace) -> int:
    program = parse(read_source(args.file))
    instructions = decode(program)
    sa = parse_sa(args.sa) if args.sa else program.header.sa
    tempo = parse_tempo(args.tempo) if args.tempo else program.header.tempo
    text = convert(instructions, get_raga(args.raag), sa, tempo)
    if args.output:
        write_text(args.output, text)
    else:
        write_exact(text)
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    text = read_source(args.file)
    input_text = read_source(args.input) if args.input else ""
    result = verify(text, input_text=input_text, keep=Path(args.keep) if args.keep else None)
    phrases = len(parse(result.original).phrases)
    print(f"played {args.file}: {result.seconds:.1f} s of audio, {phrases} phrases")
    if text.replace("\r\n", "\n") != result.original:
        print("  (compared with its canonical form; 'sargam fmt -w' makes the file canonical)")
    if result.identical:
        print("PASS  listen recovered the source byte for byte")
    else:
        print(f"FAIL  recovered source differs: {result.first_difference()}")
    if result.same_behaviour:
        print(f"PASS  both run to the same output ({len(result.output_before)} characters)")
    else:
        print("FAIL  the recovered program behaves differently")
    return 0 if result.identical and result.same_behaviour else 1


def cmd_run(args: argparse.Namespace) -> int:
    return execute(load_program(args.file), args)


def cmd_play(args: argparse.Namespace) -> int:
    program = parse(read_source(args.file))
    decode(program)  # refuse to perform a program with besur notes or broken loops
    header = program.header
    if args.sa:
        header = replace(header, sa=parse_sa(args.sa))
    if args.tempo:
        header = replace(header, tempo=parse_tempo(args.tempo))
    program = replace(program, header=header)
    samples, rate = render(program)
    output = args.output or Path(args.file).with_suffix(".wav").name
    write_wav(output, samples, rate)
    raga = program.header.raga
    print(
        f"wrote {output}: {len(samples) / rate:.1f} s, {raga.title}, Sa = {program.header.sa}",
        file=sys.stderr,
    )
    return 0


def cmd_listen(args: argparse.Namespace) -> int:
    text = transcribe_text(args.file)
    program = parse(text)
    header = program.header
    print(
        f"heard {header.raga.title}, Sa = {header.sa}, tempo {format_tempo(header.tempo)} s, "
        f"{len(program.phrases)} phrases",
        file=sys.stderr,
    )
    if args.output:
        write_text(args.output, text)
    if not args.run:
        if not args.output:
            write_exact(text)
        return 0
    # Errors from here on point into the recovered source, not into the WAV file.
    args.source_text = text
    args.source_name = f"<recovered from {args.file}>"
    return execute(decode(program), args)


def execute(instructions: list[Instruction], args: argparse.Namespace) -> int:
    """Run decoded instructions with the --input / --max-steps options and print the output."""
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
        return _read_stdin()
    return ""


def _read_stdin() -> str:
    raw = sys.stdin.buffer.read() if hasattr(sys.stdin, "buffer") else sys.stdin.read().encode()
    try:
        return raw.decode("utf-8").replace("\r\n", "\n")
    except UnicodeDecodeError:
        raise SargamError("standard input is not UTF-8 text") from None


def _write_output(machine: Machine) -> None:
    write_exact("".join(machine.output))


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
    _add_compose_options(compose)
    compose.set_defaults(handler=cmd_compose)

    disasm = commands.add_parser("disasm", help="show a program as readable assembly (.sasm)")
    disasm.add_argument("file", help="a .sargam source file")
    disasm.set_defaults(handler=cmd_disasm)

    convert_cmd = commands.add_parser("convert", help="re-compose a program into another raga")
    convert_cmd.add_argument("file", help="a .sargam source file")
    _add_compose_options(convert_cmd)
    convert_cmd.set_defaults(handler=cmd_convert)

    bf = commands.add_parser("bf", help="translate Brainfuck into a raga")
    bf.add_argument("file", help="a Brainfuck source file")
    _add_compose_options(bf)
    bf.add_argument("--sasm", action="store_true", help="print the intermediate .sasm instead")
    bf.set_defaults(handler=cmd_bf)

    play = commands.add_parser("play", help="render a program as music (WAV)")
    play.add_argument("file", help="a .sargam source file")
    play.add_argument("-o", "--output", metavar="WAV", help="output file (default: <name>.wav)")
    play.add_argument("--sa", metavar="NOTE", help="override the tonic, e.g. D4")
    play.add_argument("--tempo", metavar="SEC", help="override seconds per note")
    play.set_defaults(handler=cmd_play)

    listen = commands.add_parser("listen", help="recover a program from a recording")
    listen.add_argument("file", help="a .wav file made by 'sargam play'")
    listen.add_argument("-o", "--output", metavar="FILE", help="write the recovered source here")
    listen.add_argument("--run", action="store_true", help="run the recovered program")
    _add_run_options(listen)
    listen.set_defaults(handler=cmd_listen)

    verify_cmd = commands.add_parser(
        "verify", help="prove the round trip: play, listen, compare byte for byte, run both"
    )
    verify_cmd.add_argument("file", help="a .sargam source file")
    verify_cmd.add_argument("--input", metavar="FILE", help="input text for both runs")
    verify_cmd.add_argument("--keep", metavar="WAV", help="also keep the rendered audio here")
    verify_cmd.set_defaults(handler=cmd_verify)

    run = commands.add_parser("run", help="run a program")
    run.add_argument("file", help="a .sargam source file")
    _add_run_options(run)
    run.set_defaults(handler=cmd_run)
    return parser


def _add_compose_options(command: argparse.ArgumentParser) -> None:
    command.add_argument("--raag", required=True, choices=sorted(RAGAS), help="the raga to use")
    command.add_argument("--sa", metavar="NOTE", help=f"tonic for audio (default {DEFAULT_SA})")
    command.add_argument("--tempo", metavar="SEC", help=f"seconds per note ({DEFAULT_TEMPO})")
    command.add_argument("-o", "--output", metavar="FILE", help="write here instead of stdout")


def _add_run_options(command: argparse.ArgumentParser) -> None:
    command.add_argument("--input", metavar="FILE", help="text the program reads (default: stdin)")
    command.add_argument(
        "--max-steps",
        type=_positive_int,
        default=DEFAULT_MAX_STEPS,
        metavar="N",
        help=f"stop after N instructions (default {DEFAULT_MAX_STEPS:,})",
    )


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        value = 0
    if value <= 0:
        raise argparse.ArgumentTypeError(f"'{text}' is not a positive whole number")
    return value


def main(argv: list[str] | None = None) -> int:
    # Programs may print any Unicode. Use UTF-8 everywhere (Windows pipes default to a legacy code
    # page), and never let an unencodable character turn into a traceback.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    args = build_parser().parse_args(argv)
    try:
        return args.handler(args)
    except KeyboardInterrupt:
        print("\ninterrupted", file=sys.stderr)
        return 130
    except BrokenPipeError:
        # The reader went away (e.g. `sargam run x | head -1`); that is not an error in Sargam.
        _silence_stdout()
        return 0
    except SargamError as err:
        source = getattr(args, "source_text", None) or _source_for_error(args)
        name = getattr(args, "source_name", None) or getattr(args, "file", None)
        print(err.render(source, name), file=sys.stderr)
        return 1


def _silence_stdout() -> None:
    # Python would try to flush stdout again at exit and print a second BrokenPipeError.
    devnull = open(os.devnull, "w")
    os.dup2(devnull.fileno(), sys.stdout.fileno())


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
