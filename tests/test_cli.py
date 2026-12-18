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
    assert "1 phrases" in capsys.readouterr().out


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
