"""In-memory doubles injected in place of gcloud and the real command runner."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from kireku.ports import CommandResult

Handler = Callable[[tuple[str, ...], bytes | None], CommandResult]


def ok(stdout: bytes = b"") -> CommandResult:
    return CommandResult(returncode=0, stdout=stdout, stderr=b"")


def failed(stderr: bytes = b"ERROR") -> CommandResult:
    return CommandResult(returncode=1, stdout=b"", stderr=stderr)


NOT_FOUND = CommandResult(returncode=127, stdout=b"", stderr=b"command not found")


@dataclass
class FakeRunner:
    """Records every command and answers it with the handler, or success by default."""

    handler: Handler = lambda argv, data: ok()
    calls: list[tuple[tuple[str, ...], bytes | None]] = field(default_factory=list)

    def run(self, argv: Sequence[str], *, input: bytes | None = None) -> CommandResult:
        command = tuple(argv)
        self.calls.append((command, input))
        return self.handler(command, input)


@dataclass
class InMemorySecretStore:
    """Secrets keyed by (GCP project, secret id). Unreadable and read-only secrets are opt-in."""

    secrets: dict[tuple[str, str], bytes] = field(default_factory=dict)
    unreadable: set[tuple[str, str]] = field(default_factory=set)
    read_only: set[tuple[str, str]] = field(default_factory=set)
    installed: bool = True
    account: str | None = "dev@example.com"
    writes: list[tuple[str, str, str]] = field(default_factory=list)

    def is_installed(self) -> bool:
        return self.installed

    def active_account(self) -> str | None:
        return self.account

    def read(self, project: str, secret: str) -> bytes | None:
        key = (project, secret)
        if key in self.unreadable:
            return None
        return self.secrets.get(key)

    def create(self, project: str, secret: str, data: bytes) -> bool:
        key = (project, secret)
        if key in self.secrets or key in self.read_only:
            return False
        self.secrets[key] = data
        self.writes.append(("create", project, secret))
        return True

    def add_version(self, project: str, secret: str, data: bytes) -> bool:
        key = (project, secret)
        if key in self.read_only or key not in self.secrets:
            return False
        self.secrets[key] = data
        self.writes.append(("add_version", project, secret))
        return True


@dataclass
class FakeChangeSource:
    """A repository whose merge bases, known commits and changed files are given up front.

    changed_files answers files for any known base; None for files means git failed.
    """

    files: list[str] | None = field(default_factory=list)
    merge_bases: dict[str, str] = field(default_factory=dict)
    commits: dict[str, str] = field(default_factory=dict)
    compared: list[str] = field(default_factory=list)

    def merge_base(self, ref: str) -> str | None:
        return self.merge_bases.get(ref)

    def commit(self, ref: str) -> str | None:
        return self.commits.get(ref)

    def changed_files(self, base: str) -> list[str] | None:
        self.compared.append(base)
        return None if self.files is None else list(self.files)
