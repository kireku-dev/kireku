"""The ports the services depend on. Adapters live in gcloud.py and runner.py."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class CommandResult:
    returncode: int
    stdout: bytes
    stderr: bytes


class CommandRunner(Protocol):
    """Runs an external command, optionally feeding bytes to its stdin.

    A missing executable is a result with return code 127, never an exception.
    """

    def run(self, argv: Sequence[str], *, input: bytes | None = None) -> CommandResult: ...


class SecretStore(Protocol):
    """Where a project's .env files live. Access is decided by the store, never by kireku."""

    def is_installed(self) -> bool:
        """Whether the store's client is available on this machine."""
        ...

    def active_account(self) -> str | None:
        """The logged-in account the store acts as, or None when nobody is logged in."""
        ...

    def read(self, project: str, secret: str) -> bytes | None:
        """The latest version, or None when the secret is missing or unreadable."""
        ...

    def create(self, project: str, secret: str, data: bytes) -> bool:
        """Creates the secret with data as its first version; False when refused."""
        ...

    def add_version(self, project: str, secret: str, data: bytes) -> bool:
        """Adds data as the secret's latest version; False when refused."""
        ...
