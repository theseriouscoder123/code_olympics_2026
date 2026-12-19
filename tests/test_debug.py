"""The debugger, driven by scripted command streams."""

import io

from helpers import EXAMPLES_DIR
from sargam.debug import Debugger
from sargam.decoder import Op, decode
from sargam.lexer import parse
from sargam.vm import run


def session(name: str, commands: str, input_text: str = "") -> str:
    source = (EXAMPLES_DIR / name).read_text(encoding="utf-8")
    out = io.StringIO()
    Debugger(source, decode(parse(source)), input_text, out).session(io.StringIO(commands))
    return out.getvalue()


def test_stepping_shows_phrase_meaning_and_stack():
    text = session("hello_bhupali.sargam", "s\ns\np\n")
    assert "-> 5:1     S R G D G            push 72" in text
    assert "printed 'H'" in text
    assert "stack: []" in text


def test_breakpoints_and_continue_reach_the_end_with_the_right_output():
    text = session("hello_bhupali.sargam", "b 12\nc\nc\n")
    assert "breakpoint, line 12" in text
    assert "output: 'Hello, World!\\n'" in text


def test_empty_line_repeats_the_last_command():
    text = session("hello_bhupali.sargam", "s 2\n\n")
    assert text.count("-> ") == 3  # the start, then two stops


def test_next_steps_over_a_whole_call():
    source = (EXAMPLES_DIR / "hanoi_bhupali.sargam").read_text(encoding="utf-8")
    instructions = decode(parse(source))
    calls = [i for i in instructions if i.op is Op.CALL]
    assert calls
    line = calls[-1].phrase.line  # the main program's call
    out = io.StringIO()
    debugger = Debugger(source, instructions, "", out)
    debugger.session(io.StringIO(f"b {line}\nc\nw\nn\nw\n"))
    text = out.getvalue()
    assert text.count("in the main program") == 2  # before the call, and after stepping over it
    assert debugger.machine.steps > 10  # 'next' ran the whole recursion


def test_finishing_matches_a_normal_run():
    source = (EXAMPLES_DIR / "fibonacci_bhairav.sargam").read_text(encoding="utf-8")
    out = io.StringIO()
    Debugger(source, decode(parse(source)), "", out).session(io.StringIO("c\n"))
    expected = run(decode(parse(source)))
    assert f"output: {expected!r}" in out.getvalue()


def test_mistakes_are_explained_not_fatal():
    text = session("hello_bhupali.sargam", "jump\nb 4\nb x\nb 0\ns -1\nd 99\nl\nq\n")
    assert "unknown command 'jump'" in text
    assert "line 4 has no phrase to stop at" in text
    assert "expected a number, not 'x'" in text
    assert "expected a positive number" in text
    assert "->    5 | S R G D G ," in text


def test_runtime_errors_end_the_session_cleanly(tmp_path):
    source = "raag bhupali\n---\nS .D ,\n"  # pop on an empty stack
    out = io.StringIO()
    Debugger(source, decode(parse(source)), "", out).session(io.StringIO("s\ns\n"))
    assert "runtime error:" in out.getvalue()


def test_cli_debug(monkeypatch, capsys, tmp_path):
    from sargam.cli import main

    monkeypatch.setattr("sys.stdin", io.StringIO("c\n"))
    assert main(["debug", str(EXAMPLES_DIR / "hello_bhupali.sargam")]) == 0
    assert "Hello, World!" in capsys.readouterr().out
    besur = tmp_path / "besur.sargam"
    besur.write_text("raag bhupali\n---\nS m G ,\n", encoding="utf-8")
    assert main(["debug", str(besur)]) == 1
