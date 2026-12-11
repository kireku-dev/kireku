"""The kireku logo for the top of `kireku --help`, in quadrant blocks (2x2 pixels a cell).

The mark is a "K" whose arm is a prompt chevron, followed by a cursor: drawn in a purple
gradient, the cursor in yellow. The wordmark "kireku" (Inter ExtraBold) uses the terminal's own
text color, so it reads on light and dark backgrounds alike. The source is assets/logo.svg.
"""

from collections.abc import Mapping
from typing import TextIO

LOGO = (
    " █▌  ▟█▘      ▐█     ▐█              ▐█",
    " █▌ ▟█▘       ▐█ ▗▄  ▗▄  ▗▄ ▖   ▄▖   ▐█  ▄  ▗▄  ▄",
    " █▌▟█▘        ▐█ █▛  ▐█  ▐███  ███▙  ▐█ ▟▛  ▐█ ▐█▌",
    " ███▌         ▐█▟█   ▐█  ▐█▘  ▐█▄▟█▖ ▐███▘  ▐█ ▐█▌",
    " █▌▜█▖        ▐███   ▐█  ▐█   ▐█▀▀▀▘ ▐███▖  ▐█ ▐█▌",
    " █▌ ▜█▖       ▐█▝█▙  ▐█  ▐█   ▐█▄▄█  ▐█▀█▙  ▐█▙▟█▌",
    " █▌  ▜█▖ ▄▄   ▐█ ▐█▖ ▐█  ▐█    ▀██▀  ▐█ ▐█▖  ▜█▀█▘",
)
MARK_COLUMNS = 11  # the K and its cursor; the rest is the wordmark
CURSOR_COLUMN = 9  # the cursor starts here, in the last row
WIDTH = max(len(row) for row in LOGO)

# xterm-256 purples from #875FD7 to #D75FD7, left to right across the K; yellow #FFD75F cursor.
MARK_GRADIENT = (98, 98, 134, 134, 170, 170, 170, 170, 170)
CURSOR_256 = 221
MARK_BASIC, CURSOR_BASIC = "35", "33"  # magenta and yellow on 8-color terminals


def wants_logo(out: TextIO, environ: Mapping[str, str], columns: int) -> bool:
    """Only for a person at a terminal that fits it; KIREKU_LOGO=1 or 0 forces the choice."""
    if columns < WIDTH + 2 or "utf" not in (getattr(out, "encoding", None) or "utf-8").lower():
        return False
    forced = environ.get("KIREKU_LOGO")
    if forced in ("0", "1"):
        return forced == "1"
    return out.isatty() and environ.get("TERM", "dumb") != "dumb"


def render(environ: Mapping[str, str]) -> str:
    """The logo and a blank line; NO_COLOR (no-color.org) keeps it, uncolored."""
    colors = not environ.get("NO_COLOR")
    rich = "256color" in environ.get("TERM", "") or environ.get("COLORTERM") in (
        "truecolor",
        "24bit",
    )
    lines = []
    for index, row in enumerate(LOGO):
        last = index == len(LOGO) - 1
        line, current = "", None
        for column, cell in enumerate(row[:MARK_COLUMNS]):
            color = _mark_color(column, cursor=last and column >= CURSOR_COLUMN, rich=rich)
            code = color if colors and cell != " " else None
            if code != current:  # one code per run of cells of the same color
                line += "\033[0m" if code is None else f"\033[0;1;{code}m"
                current = code
            line += cell
        if current is not None:
            line += "\033[0m"
        word = row[MARK_COLUMNS:]
        line += f"\033[1m{word}\033[0m" if colors and word.strip() else word
        lines.append(line)
    return "\n".join(lines) + "\n\n"


def _mark_color(column: int, *, cursor: bool, rich: bool) -> str:
    if cursor:
        return f"38;5;{CURSOR_256}" if rich else CURSOR_BASIC
    if not rich:
        return MARK_BASIC
    return f"38;5;{MARK_GRADIENT[min(column, len(MARK_GRADIENT) - 1)]}"
