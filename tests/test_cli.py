import pytest

from sargam.cli import main


def write(tmp_path, text, name="prog.sargam"):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return str(path)


def test_ragas_lists_all(capsys):
    assert main(["ragas"]) == 0
    out = capsys.readouterr().out
    for name in ("bhupali", "malkauns", "yaman", "bhairav"):
        assert name in out


def test_check_ok(tmp_path, capsys):
    assert main(["check", write(tmp_path, "raag bhupali\n---\nS R G ,\n")]) == 0
    assert "ok: 1 phrase in" in capsys.readouterr().out


def test_check_reports_error_with_caret(tmp_path, capsys):
    path = write(tmp_path, "raag bhupali\n---\nS R X ,\n")
    assert main(["check", path]) == 1
    err = capsys.readouterr().err
    assert "syntax error: 'X' is not a note" in err
    assert ":3:5" in err
    assert "    ^" in err


def test_missing_file_is_clean_error(capsys):
    assert main(["check", "no/such/file.sargam"]) == 1
    assert "cannot find file" in capsys.readouterr().err


def test_binary_file_is_clean_error(tmp_path, capsys):
    path = tmp_path / "x.sargam"
    path.write_bytes(b"\xff\xfe\x00bad")
    assert main(["check", str(path)]) == 1
    assert "not a UTF-8" in capsys.readouterr().err


def test_usage_error_exits_2():
    with pytest.raises(SystemExit) as info:
        main(["nonsense"])
    assert info.value.code == 2


def test_run_prints_output(tmp_path, capsys):
    from helpers import assemble

    path = write(tmp_path, assemble("yaman", [("push", 72), "outc", ("push", 105), "outc"]))
    assert main(["run", path]) == 0
    assert capsys.readouterr().out == "Hi"


def test_run_with_input_file(tmp_path, capsys):
    from helpers import assemble

    path = write(tmp_path, assemble("bhupali", ["read", "outc"]))
    data = write(tmp_path, "Z", name="in.txt")
    assert main(["run", path, "--input", data]) == 0
    assert capsys.readouterr().out == "Z"


def test_run_runtime_error_keeps_output(tmp_path, capsys):
    from helpers import assemble

    path = write(tmp_path, assemble("bhupali", [("push", 65), "outc", "add"]))
    assert main(["run", path]) == 1
    captured = capsys.readouterr()
    assert captured.out == "A"
    assert "runtime error: 'add' needs 2 value(s)" in captured.err


def test_check_reports_besur(tmp_path, capsys):
    path = write(tmp_path, "raag bhupali\n---\nS R M ,\n")
    assert main(["check", path]) == 1
    assert "besur: 'M' (tivra Ma) is not in Raag Bhupali" in capsys.readouterr().err


def test_bad_max_steps_is_usage_error(tmp_path):
    path = write(tmp_path, "raag bhupali\n---\n")
    with pytest.raises(SystemExit) as info:
        main(["run", path, "--max-steps", "0"])
    assert info.value.code == 2


def test_fmt_prints_and_writes(tmp_path, capsys):
    path = write(tmp_path, "raag Bhupali # x\n---\nS R,G\n")
    assert main(["fmt", path]) == 0
    expected = "raag bhupali\nsa C#4\ntempo 0.2\n---\nS R ,\nG ,\n"
    assert capsys.readouterr().out == expected
    assert main(["fmt", path, "-w"]) == 0
    assert (tmp_path / "prog.sargam").read_bytes() == expected.encode()


def test_compose_then_run(tmp_path, capsys):
    sasm = write(tmp_path, 'print "ok"\n', name="p.sasm")
    out = str(tmp_path / "p.sargam")
    assert main(["compose", sasm, "--raag", "malkauns", "--sa", "D4", "-o", out]) == 0
    text = (tmp_path / "p.sargam").read_text(encoding="utf-8")
    assert text.startswith("raag malkauns\nsa D4\ntempo 0.2\n---\n")
    assert main(["run", out]) == 0
    assert capsys.readouterr().out == "ok"


def test_compose_bad_sa_is_clean_error(tmp_path, capsys):
    sasm = write(tmp_path, "nop\n", name="p.sasm")
    assert main(["compose", sasm, "--raag", "yaman", "--sa", "Q9"]) == 1
    assert "'Q9' is not a note name" in capsys.readouterr().err


def test_compose_assembly_error_points_into_sasm(tmp_path, capsys):
    sasm = write(tmp_path, "push 1\nfrobnicate\n", name="p.sasm")
    assert main(["compose", sasm, "--raag", "yaman"]) == 1
    err = capsys.readouterr().err
    assert "unknown instruction 'frobnicate'" in err and "p.sasm:2:1" in err


def test_stdin_that_is_not_utf8(tmp_path, capsys, monkeypatch):
    import io

    from helpers import assemble

    path = write(tmp_path, assemble("bhupali", ["read", "outn"]))
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(b"\xff\xfe")))
    assert main(["run", path]) == 1
    assert "not UTF-8" in capsys.readouterr().err


def test_stdin_unicode_is_read(tmp_path, capsys, monkeypatch):
    import io

    from helpers import assemble

    path = write(tmp_path, assemble("bhupali", ["read", "outn"]))
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO("स".encode())))
    assert main(["run", path]) == 0
    assert capsys.readouterr().out == str(ord("स"))


def test_a_folder_is_clean_error(tmp_path, capsys):
    assert main(["run", str(tmp_path)]) == 1
    assert "is a folder, not a file" in capsys.readouterr().err


def test_a_byte_order_mark_is_ignored(tmp_path, capsys):
    # Windows Notepad can save UTF-8 with a BOM; the program must still read as written.
    src = tmp_path / "bom.sargam"
    src.write_bytes("\ufeffraag bhupali\n---\nS R G D G ,\n".encode("utf-8"))
    assert main(["check", str(src)]) == 0
    assert "ok: 1 phrase in Raag Bhupali" in capsys.readouterr().out


def test_deep_nesting_is_clean_error(tmp_path, capsys):
    src = tmp_path / "deep.bandish"
    src.write_text("let x = " + "(" * 5000 + "1" + ")" * 5000 + "\n", encoding="utf-8")
    assert main(["compose", str(src), "--raag", "yaman"]) == 1
    err = capsys.readouterr().err
    assert "nests too deeply" in err and "Traceback" not in err


def test_hours_of_audio_are_refused_before_rendering(tmp_path, capsys):
    src = tmp_path / "long.sargam"
    src.write_text("raag bhupali\n---\n" + "S R G P D ,\n" * 20_000, encoding="utf-8")
    assert main(["play", str(src), "-o", str(tmp_path / "long.wav")]) == 1
    assert "would play for about 6.7 hours" in capsys.readouterr().err
    assert not (tmp_path / "long.wav").exists()
