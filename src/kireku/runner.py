"""The real CommandRunner: subprocess, with output captured."""

import subprocess
from collections.abc import Sequence

from kireku.ports import CommandResult

COMMAND_NOT_FOUND = 127


class SubprocessRunner:
    def run(self, argv: Sequence[str], *, input: bytes | None = None) -> CommandResult:
        try:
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
