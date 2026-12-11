"""The logo tops `kireku --help` only for a person at a terminal wide enough to show it."""

from pathlib import Path

from tests.test_cli import call

WORD_ROW = "▐█▄▄█  ▐█▀█▙  ▐█▙▟█▌"  # a row of the "kireku" wordmark
CURSOR = "▜█▖ ▄▄"  # the end of the K and the prompt cursor


def env(tmp_path: Path, **extra: str) -> dict[str, str]:
    return {"PATH": "/usr/bin", "HOME": str(tmp_path), "COLUMNS": "120", **extra}


def test_forced_logo_tops_the_help_before_the_usage(tmp_path: Path) -> None:
    status, out, _ = call(
        ["--help"], tmp_path, environ=env(tmp_path, KIREKU_LOGO="1", NO_COLOR="1")
    )

    assert status == 0
    assert WORD_ROW in out
    assert CURSOR in out
    assert out.index(WORD_ROW) < out.index("usage: kireku")
    assert "\033[" not in out


def test_help_read_by_a_program_has_no_logo(tmp_path: Path) -> None:
    status, out, _ = call(["--help"], tmp_path, environ=env(tmp_path))

    assert status == 0
    assert WORD_ROW not in out
    assert out.startswith("usage: kireku")


def test_logo_can_be_turned_off(tmp_path: Path) -> None:
    _, out, _ = call(["--help"], tmp_path, environ=env(tmp_path, KIREKU_LOGO="0"))

    assert WORD_ROW not in out


def test_a_terminal_narrower_than_the_logo_gets_only_the_usage(tmp_path: Path) -> None:
    _, out, _ = call(["--help"], tmp_path, environ=env(tmp_path, KIREKU_LOGO="1", COLUMNS="40"))

    assert WORD_ROW not in out
    assert out.startswith("usage: kireku")


def test_logo_is_purple_and_the_cursor_yellow_on_a_256_color_terminal(tmp_path: Path) -> None:
    _, out, _ = call(
        ["--help"], tmp_path, environ=env(tmp_path, KIREKU_LOGO="1", TERM="xterm-256color")
    )

    assert "\033[0;1;38;5;98m" in out  # first purple of the mark
    assert "\033[0;1;38;5;221m" in out  # the cursor
    assert "\033[1m" in out  # the wordmark, bold in the terminal's own color


def test_a_mistake_gets_the_usage_without_the_logo(tmp_path: Path) -> None:
    status, out, err = call([], tmp_path, environ=env(tmp_path, KIREKU_LOGO="1"))

    assert status == 2
    assert WORD_ROW not in out + err
