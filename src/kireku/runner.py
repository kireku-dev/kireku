"""The real CommandRunner: subprocess, with output captured or passed through."""

import subprocess
from collections.abc import Sequence

from kireku.ports import CommandResult

COMMAND_NOT_FOUND = 127


class SubprocessRunner:
    """With capture=False the command shares this terminal (stdin, stdout and stderr), for
    long commands such as test runs whose output a person watches; the result then carries
    only the return code."""

    def __init__(self, *, capture: bool = True) -> None:
        self._capture = capture

    def run(self, argv: Sequence[str], *, input: bytes | None = None) -> CommandResult:
        try:
            if not self._capture:
                completed = subprocess.run(list(argv), input=input, check=False)
                return CommandResult(completed.returncode, b"", b"")
            completed = subprocess.run(
                list(argv),
                input=input,
                # Without data to send, gcloud must not wait on the terminal for an answer.
                stdin=subprocess.DEVNULL if input is None else None,
                capture_output=True,
                check=False,
            )
        except FileNotFoundError:
            return CommandResult(COMMAND_NOT_FOUND, b"", f"{argv[0]}: not found".encode())
        return CommandResult(completed.returncode, completed.stdout, completed.stderr)
