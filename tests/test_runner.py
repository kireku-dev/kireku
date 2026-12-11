import sys

from kireku.runner import SubprocessRunner


def test_run_captures_output_and_feeds_stdin() -> None:
    code = "import sys; data = sys.stdin.read(); print(data.upper()); sys.exit(3)"

    result = SubprocessRunner().run([sys.executable, "-c", code], input=b"abc")

    assert result.returncode == 3
    assert result.stdout == b"ABC\n"


def test_a_missing_executable_is_return_code_127() -> None:
    result = SubprocessRunner().run(["kireku-no-such-command-xyz"])

    assert result.returncode == 127
    assert b"kireku-no-such-command-xyz" in result.stderr
