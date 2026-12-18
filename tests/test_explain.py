import re

from sargam.assembler import compose_source
from sargam.cli import main
from sargam.decoder import decode
from sargam.explain import listing, trace
from sargam.lexer import parse
from sargam.ragas import get_raga


def build(text, raga="bhupali"):
    program = parse(compose_source(text, get_raga(raga)))
    return program, decode(program)


def test_listing_shows_steps_ops_and_digits():
    program, instructions = build("push 72 outc")
    text = listing(program, instructions)
    assert text.startswith("Raag Bhupali (S R G P D), 3 phrases")
    assert re.search(r"push 72 +# base-5 digits 2 4 2, 'H'", text)
    assert "0 +3" in text and "outc" in text


def test_listing_indents_loop_bodies():
    program, instructions = build("push 2 loop push 1 sub end")
    rows = listing(program, instructions).splitlines()
    column = rows[2].index("instruction")
    ops = {row[column:].split()[0]: row[column:] for row in rows[4:]}
    assert ops["sub"].startswith("  sub")  # inside the loop
    assert ops["end"].startswith("end")  # back at loop level


def test_trace_shows_stack_and_output():
    _, instructions = build("push 65 dup outc")
    text = trace(instructions)
    assert "[65 65]" in text
    assert "'A'" in text


def test_trace_limit_and_runtime_error():
    _, instructions = build("push 1 loop end")
    assert "stopped after 5 steps" in trace(instructions, limit=5)
    _, instructions = build("push 1 add")
    assert "stopped: runtime error: 'add' needs 2" in trace(instructions)


def test_explain_cli(tmp_path, capsys):
    path = tmp_path / "p.sargam"
    path.write_text(compose_source('print "hi"', get_raga("malkauns")), encoding="utf-8")
    assert main(["explain", str(path)]) == 0
    assert "Raag Malkauns" in capsys.readouterr().out
    assert main(["explain", str(path), "--trace"]) == 0
    assert "'h'" in capsys.readouterr().out
