"""Command-line interface: `sargam <command> ...`.

Every user mistake surfaces as a SargamError and is printed with its location and hint; exit codes
are 0 = ok, 1 = Sargam error (notation, grammar, runtime, audio), 2 = usage error (argparse).
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import replace
from collections.abc import Callable
from pathlib import Path

import numpy as np

from sargam import __version__
from sargam.assembler import compose_source
from sargam.audio.channel import Room, over_the_air
from sargam.audio.roundtrip import verify
from sargam.audio.synth import SAMPLE_RATE, render
from sargam.audio.transcribe import detect_phrases, transcribe_text
from sargam.audio.wavfile import read_wav, write_wav
from sargam.bandish import compile_bandish
from sargam.bf import bf_to_sasm
from sargam.decoder import Instruction, Op, decode, diagnose
from sargam.disasm import convert, disassemble
from sargam.errors import AssemblyError, SargamError, SargamRuntimeError, SargamWarning
from sargam.explain import listing, trace
from sargam.formatter import canonical, format_tempo
from sargam.lexer import DEFAULT_TEMPO, parse, parse_sa, parse_tempo
from sargam.pitch import DEFAULT_SA
from sargam.encode import decode_program, encode_bytes
from sargam.quine import make_quine
from sargam.ragas import RAGAS, get_raga, register_file
from sargam.debug import Debugger
from sargam.midi import to_midi
from sargam.score import Recording, score_html
from sargam.taal import TAALS, get_taal
from sargam.tihai import read_seal, seal
from sargam.vm import DEFAULT_MAX_STEPS, Machine, run

SOURCE = "a .sargam source file"

# ---------------------------------------------------------------------------------------------
# Input and output
# ---------------------------------------------------------------------------------------------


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


def emit(text: str, output: str | None) -> None:
    """Generated source goes to the -o file if one was given, otherwise to stdout."""
    if output:
        write_text(output, text)
    else:
        write_exact(text)


def load_program(path: str) -> list[Instruction]:
    """Read, parse, grammar-check and decode a .sargam file."""
    return decode(parse(read_source(path)))


# ---------------------------------------------------------------------------------------------
# Commands (in the order `sargam --help` lists them)
# ---------------------------------------------------------------------------------------------


def cmd_run(args: argparse.Namespace) -> int:
    return execute(load_program(args.file), args)


def cmd_check(args: argparse.Namespace) -> int:
    text = read_source(args.file)
    problems = diagnose(text)
    for problem in problems:
        print(problem.render(text, args.file) + "\n", file=sys.stderr)
    errors = [p for p in problems if not isinstance(p, SargamWarning)]
    warnings = len(problems) - len(errors)
    if errors:
        summary = _count(len(errors), "problem") + " found"
        print(
            summary + (f" (and {_count(warnings, 'warning')})" if warnings else ""), file=sys.stderr
        )
        return 1
    program = parse(text)
    note = f", {_count(warnings, 'warning')}" if warnings else ""
    print(
        f"ok: {len(program.phrases)} phrases in {program.header.raga.title}, no besur notes{note}"
    )
    found = read_seal(program)
    if found is not None:
        print(found.describe())
        return 0 if found.intact else 1
    return 0


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}{'s' if number != 1 else ''}"


def cmd_explain(args: argparse.Namespace) -> int:
    program = parse(read_source(args.file))
    instructions = decode(program)
    if args.trace:
        input_text = read_source(args.input) if args.input else ""
        print(trace(instructions, input_text=input_text, limit=args.steps))
    else:
        print(listing(program, instructions))
    return 0


SCORE_MAX_STEPS = 200_000  # enough for every example; a score is drawn whether or not it ends
HUMAN_HELP = "sung by a simulated imperfect person: timing, tuning drift, vibrato (seeded)"
MEEND_HELP = "sing legato: glide between close notes, with no gap between them"


def _human(args: argparse.Namespace) -> int | None:
    if args.human is not None and args.meend:
        raise SargamError(
            "choose --meend or --human, not both", hint="the simulated singer does not glide yet"
        )
    return args.human


def cmd_play(args: argparse.Namespace) -> int:
    program = parse(read_source(args.file))
    decode(program)  # refuse to perform a program with besur notes or broken loops
    header = program.header
    if args.sa:
        header = replace(header, sa=parse_sa(args.sa))
    if args.tempo:
        header = replace(header, tempo=parse_tempo(args.tempo))
    program = replace(program, header=header)
    samples, rate = render(program, meend=args.meend, human=_human(args))
    output = args.output or Path(args.file).with_suffix(".wav").name
    write_wav(output, samples, rate)
    print(
        f"wrote {output}: {len(samples) / rate:.1f} s, {header.raga.title}, Sa = {header.sa}",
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
    found = read_seal(program)
    if found is not None:
        print(found.describe(), file=sys.stderr)
    if args.output:
        write_text(args.output, text)
    if found is not None and not found.intact:
        if not args.output:
            write_exact(text)  # show what was heard, but never run a damaged program
        return 1
    if not args.run:
        if not args.output:
            write_exact(text)
        return 0
    try:
        return execute(decode(program), args)
    except SargamError as err:
        # The error's line/col point into the recovered source, not into the WAV file.
        err.source_text, err.source_name = text, f"<recovered from {args.file}>"
        raise


def cmd_midi(args: argparse.Namespace) -> int:
    program = parse(read_source(args.file))
    decode(program)  # as for play: never perform a program with besur notes
    output = args.output or Path(args.file).with_suffix(".mid").name
    try:
        Path(output).write_bytes(to_midi(program, meend=args.meend))
    except OSError as err:
        raise SargamError(f"cannot write '{output}': {err.strerror or err}") from None
    print(f"wrote {output}: melody, tanpura" + (" and tabla" if program.header.taal else ""))
    return 0


def cmd_debug(args: argparse.Namespace) -> int:
    text = read_source(args.file)
    instructions = decode(parse(text))
    input_text = read_source(args.input) if args.input else ""
    Debugger(text, instructions, input_text).session(sys.stdin, prompt=sys.stdin.isatty())
    return 0


def cmd_score(args: argparse.Namespace) -> int:
    program = parse(read_source(args.file))
    instructions = decode(program)
    printed = None
    if not any(instruction.op is Op.READ for instruction in instructions):
        try:
            printed = run(instructions, max_steps=SCORE_MAX_STEPS)
        except SargamError:
            printed = None  # a program that fails or runs long is drawn without its output
    recording = None
    if args.listen:
        samples, rate = read_wav(args.listen)
        signal = samples[:, 0]  # the channel `listen` reads
        recording = Recording(signal, rate, detect_phrases(signal, rate))
    page = score_html(program, instructions, Path(args.file).name, recording, printed)
    output = args.output or Path(args.file).with_suffix(".html").name
    write_text(output, page)
    print(f"wrote {output}: open it in a browser", file=sys.stderr)
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    text = read_source(args.file)
    input_text = read_source(args.input) if args.input else ""
    room = _room(args) if args.air else None
    keep = Path(args.keep) if args.keep else None
    result = verify(
        text, input_text=input_text, keep=keep, room=room, meend=args.meend, human=_human(args)
    )
    phrases = len(parse(result.original).phrases)
    where = (
        (", legato with meend," if args.meend else "")
        + (f", sung by a simulated person (seed {args.human})," if args.human is not None else "")
        + (" through a simulated room" if room else "")
    )
    print(f"played {args.file}{where}: {result.seconds:.1f} s of audio, {phrases} phrases")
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


def cmd_seal(args: argparse.Namespace) -> int:
    sealed = seal(read_source(args.file))
    if args.write:
        write_text(args.file, sealed)
        print(f"sealed {args.file}: {read_seal(parse(sealed)).describe()}")
    else:
        emit(sealed, args.output)
    return 0


def cmd_encode(args: argparse.Namespace) -> int:
    try:
        data = Path(args.file).read_bytes()
    except OSError:
        raise SargamError(f"cannot read file '{args.file}'") from None
    sa = parse_sa(args.sa) if args.sa else DEFAULT_SA
    tempo = parse_tempo(args.tempo) if args.tempo else DEFAULT_TEMPO
    text = encode_bytes(data, get_raga(args.raag), sa, tempo)
    emit(text, args.output)
    program = parse(text)
    seconds = len(render(program)[0]) / SAMPLE_RATE
    print(
        f"encoded {len(data)} bytes as {len(program.phrases)} phrases in "
        f"{program.header.raga.title} (about {seconds / 60:.1f} minutes of music)",
        file=sys.stderr,
    )
    return 0


def cmd_decode(args: argparse.Namespace) -> int:
    if Path(args.file).suffix.lower() == ".wav":
        text = transcribe_text(args.file)
    else:
        text = read_source(args.file)
    data = decode_program(text)
    try:
        Path(args.output).write_bytes(data)
    except OSError as err:
        raise SargamError(f"cannot write '{args.output}': {err.strerror or err}") from None
    print(f"decoded {len(data)} bytes into {args.output}; the tihai matches", file=sys.stderr)
    return 0


def cmd_air(args: argparse.Namespace) -> int:
    samples, rate = read_wav(args.file)
    pcm = np.round(np.clip(samples, -1.0, 1.0) * 32767).astype(np.int16)
    heard = over_the_air(pcm, rate, _room(args))
    write_wav(args.output, heard, rate)
    print(f"wrote {args.output}: {len(heard) / rate:.1f} s, as a microphone in the room hears it")
    return 0


def _room(args: argparse.Namespace) -> Room:
    return Room(noise_db=args.noise, rt60=args.reverb, seed=args.seed)


def _add_room_options(command: argparse.ArgumentParser) -> None:
    default = Room()
    command.add_argument(
        "--noise", type=float, default=default.noise_db, metavar="DB", help="signal-to-noise ratio"
    )
    command.add_argument(
        "--reverb", type=float, default=default.rt60, metavar="SEC", help="room reverberation RT60"
    )
    command.add_argument("--seed", type=int, default=0, help="seed for the room's random noise")


def cmd_compose(args: argparse.Namespace) -> int:
    text = read_source(args.file)
    if Path(args.file).suffix.lower() != ".bandish":
        emit(_compose(text, args), args.output)
        return 0
    sasm = compile_bandish(text)  # errors point into the .bandish file
    if args.sasm:
        write_exact(sasm)
        return 0
    try:
        emit(_compose(sasm, args), args.output)
    except AssemblyError as err:  # pragma: no cover - the compiler only emits valid assembly
        raise SargamError(f"cannot compose the compiled program: {err.message}") from None
    return 0


def cmd_convert(args: argparse.Namespace) -> int:
    program = parse(read_source(args.file))
    sa = parse_sa(args.sa) if args.sa else program.header.sa
    tempo = parse_tempo(args.tempo) if args.tempo else program.header.tempo
    emit(convert(decode(program), get_raga(args.raag), sa, tempo), args.output)
    return 0


def cmd_bf(args: argparse.Namespace) -> int:
    sasm = bf_to_sasm(read_source(args.file))
    if args.sasm:
        write_exact(sasm)
        return 0
    try:
        text = _compose(sasm, args)
    except SargamError as err:
        # The generated .sasm is ours, so its line numbers mean nothing to the user.
        raise SargamError(f"cannot compose the translation: {err.message}") from None
    emit(text, args.output)
    return 0


def _compose(sasm: str, args: argparse.Namespace) -> str:
    sa = parse_sa(args.sa) if args.sa else DEFAULT_SA
    tempo = parse_tempo(args.tempo) if args.tempo else DEFAULT_TEMPO
    taal = get_taal(args.taal) if getattr(args, "taal", None) else None
    return compose_source(sasm, get_raga(args.raag), sa=sa, tempo=tempo, taal=taal)


def cmd_quine(args: argparse.Namespace) -> int:
    sa = parse_sa(args.sa) if args.sa else DEFAULT_SA
    tempo = parse_tempo(args.tempo) if args.tempo else DEFAULT_TEMPO
    emit(make_quine(get_raga(args.raag), sa, tempo), args.output)
    return 0


def cmd_disasm(args: argparse.Namespace) -> int:
    write_exact(disassemble(load_program(args.file)))
    return 0


def cmd_fmt(args: argparse.Namespace) -> int:
    text = canonical(parse(read_source(args.file)))
    if args.write:
        write_text(args.file, text)
    else:
        write_exact(text)
    return 0


def cmd_ragas(args: argparse.Namespace) -> int:
    name_width = max(len(name) for name in RAGAS)
    width = max(len(raga.tokens()) for raga in RAGAS.values())
    for raga in RAGAS.values():
        print(f"{raga.name:<{name_width}}  {raga.tokens():<{width}}  {raga.mood}")
    return 0


def cmd_taals(args: argparse.Namespace) -> int:
    width = max(len(name) for name in TAALS)
    for taal in TAALS.values():
        print(f"{taal.name:<{width}}  {taal.beats:>2} matras  {taal.notation()}")
    return 0


# ---------------------------------------------------------------------------------------------
# Running programs
# ---------------------------------------------------------------------------------------------


def execute(instructions: list[Instruction], args: argparse.Namespace) -> int:
    """Run decoded instructions with the --input / --max-steps options and print the output."""
    input_text = _program_input(args, instructions)
    machine = Machine(instructions, input_text=input_text, max_steps=args.max_steps)
    try:
        machine.run()
    finally:
        # Also on a runtime error: what the program printed shows how far it got.
        write_exact("".join(machine.output))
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


# ---------------------------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    """All subcommands; each sets `handler`, the function `main` calls."""
    parser = argparse.ArgumentParser(
        prog="sargam",
        description="A programming language where every program is a raga.",
    )
    parser.add_argument("--version", action="version", version=f"sargam {__version__}")
    parser.add_argument(
        "--ragas",
        action="append",
        default=[],
        metavar="FILE",
        help="also load the ragas defined in FILE (TOML, like sargam/ragas.toml)",
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="<command>")

    def command(
        name: str, handler: Callable[[argparse.Namespace], int], help: str, file_help: str = SOURCE
    ) -> argparse.ArgumentParser:
        sub = commands.add_parser(name, help=help)
        sub.add_argument("file", help=file_help)
        sub.set_defaults(handler=handler)
        return sub

    _add_run_options(command("run", cmd_run, "run a program"))
    command("check", cmd_check, "report every notation, grammar, structure and stack problem")

    explain = command("explain", cmd_explain, "show how each phrase becomes an instruction")
    explain.add_argument("--trace", action="store_true", help="run it and show the stack per step")
    explain.add_argument("--input", metavar="FILE", help="input text for --trace")
    explain.add_argument(
        "--steps", type=_positive_int, default=200, metavar="N", help="steps to trace (200)"
    )

    play = command("play", cmd_play, "render a program as music (WAV)")
    play.add_argument("-o", "--output", metavar="WAV", help="output file (default: <name>.wav)")
    play.add_argument("--sa", metavar="NOTE", help="override the tonic, e.g. D4")
    play.add_argument("--tempo", metavar="SEC", help="override seconds per note")
    play.add_argument("--meend", action="store_true", help=MEEND_HELP)
    play.add_argument("--human", type=int, metavar="SEED", help=HUMAN_HELP)

    debug = command("debug", cmd_debug, "step through a program, phrase by phrase")
    debug.add_argument("--input", metavar="FILE", help="input text for the program's 'read'")

    score = command("score", cmd_score, "draw the program as a score (an HTML page)")
    score.add_argument("-o", "--output", metavar="HTML", help="output file (default: <name>.html)")
    score.add_argument(
        "--listen", metavar="WAV", help="draw this recording's spectrogram and what listen heard"
    )

    midi = command("midi", cmd_midi, "write the performance as a MIDI file, for notation software")
    midi.add_argument("-o", "--output", metavar="MID", help="output file (default: <name>.mid)")
    midi.add_argument("--meend", action="store_true", help="glides as pitch bends")

    listen = command(
        "listen", cmd_listen, "recover a program from a recording", "a .wav made by 'sargam play'"
    )
    listen.add_argument("-o", "--output", metavar="FILE", help="write the recovered source here")
    listen.add_argument("--run", action="store_true", help="run the recovered program")
    _add_run_options(listen)

    verify_cmd = command(
        "verify", cmd_verify, "prove the round trip: play, listen, compare, run both"
    )
    verify_cmd.add_argument("--input", metavar="FILE", help="input text for both runs")
    verify_cmd.add_argument("--keep", metavar="WAV", help="also keep the rendered audio here")
    verify_cmd.add_argument("--meend", action="store_true", help=MEEND_HELP)
    verify_cmd.add_argument("--human", type=int, metavar="SEED", help=HUMAN_HELP)
    verify_cmd.add_argument(
        "--air", action="store_true", help="send the audio through a simulated room first"
    )
    _add_room_options(verify_cmd)

    seal_cmd = command("seal", cmd_seal, "append a tihai: a checksum played three times")
    seal_cmd.add_argument("-w", "--write", action="store_true", help="seal the file in place")
    seal_cmd.add_argument("-o", "--output", metavar="FILE", help="write here instead of stdout")

    encode = command("encode", cmd_encode, "turn any file into a sealed raga", "any file")
    _add_compose_options(encode)
    decode_cmd = command(
        "decode", cmd_decode, "get the file back from an encoded raga", "a .wav or .sargam"
    )
    decode_cmd.add_argument("-o", "--output", required=True, metavar="FILE", help="file to write")

    air = command(
        "air", cmd_air, "play a recording aloud in a simulated room", "a .wav made by 'sargam play'"
    )
    air.add_argument("-o", "--output", required=True, metavar="WAV", help="where to write it")
    _add_room_options(air)

    compose = command(
        "compose",
        cmd_compose,
        "compose a .bandish or .sasm program into a raga",
        "a .bandish or .sasm file",
    )
    _add_compose_options(compose)
    compose.add_argument(
        "--taal", metavar="TAAL", help="set it in a taal, ending on sam (see 'sargam taals')"
    )
    compose.add_argument(
        "--sasm", action="store_true", help="for .bandish: print the compiled .sasm"
    )
    _add_compose_options(command("convert", cmd_convert, "re-compose a program into another raga"))
    bf = command("bf", cmd_bf, "translate Brainfuck into a raga", "a Brainfuck source file")
    _add_compose_options(bf)
    bf.add_argument("--sasm", action="store_true", help="print the intermediate .sasm instead")
    command("disasm", cmd_disasm, "show a program as readable assembly (.sasm)")
    quine = commands.add_parser("quine", help="write a raga that prints its own source")
    _add_compose_options(quine)
    quine.set_defaults(handler=cmd_quine)

    fmt = command("fmt", cmd_fmt, "rewrite a program in canonical form")
    fmt.add_argument("-w", "--write", action="store_true", help="overwrite the file")

    commands.add_parser("ragas", help="list the ragas and their notes").set_defaults(
        handler=cmd_ragas
    )
    commands.add_parser("taals", help="list the taals and their thekas").set_defaults(
        handler=cmd_taals
    )
    return parser


def _add_compose_options(command: argparse.ArgumentParser) -> None:
    command.add_argument(
        "--raag", required=True, metavar="RAGA", help="the raga to use (see 'sargam ragas')"
    )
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


# ---------------------------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    """Entry point of the `sargam` command; returns the exit code."""
    # Programs may print any Unicode. Use UTF-8 everywhere (Windows pipes default to a legacy code
    # page), and never let an unencodable character turn into a traceback.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    args = build_parser().parse_args(argv)
    try:
        for path in args.ragas:
            register_file(path)
        return args.handler(args)
    except KeyboardInterrupt:
        print("\ninterrupted", file=sys.stderr)
        return 130
    except BrokenPipeError:
        # The reader went away (e.g. `sargam run x | head -1`); that is not an error in Sargam.
        _silence_stdout()
        return 0
    except SargamError as err:
        source = err.source_text or _source_for_error(args)
        name = err.source_name or getattr(args, "file", None)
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
