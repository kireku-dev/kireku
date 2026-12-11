"""kireku env pull and kireku env push: a project's .env files through a SecretStore."""

import contextlib
import enum
import os
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TextIO

from kireku.config import CONFIG_NAME, Config, load_config
from kireku.conflict import render_conflict
from kireku.errors import KirekuError
from kireku.naming import repo_secret_name, shared_secret_name
from kireku.ports import SecretStore

# Asks a person a question and returns the reply, or None at the end of input.
Ask = Callable[[str], str | None]

PULL_PROMPT = "[f] overwrite with Secret Manager  [k] keep local  [a] abort"
PUSH_PROMPT = "[p] push local  [s] skip  [a] abort"
GCLOUD_INSTALL_URL = "https://cloud.google.com/sdk/docs/install"


class Outcome(enum.Enum):
    OK = enum.auto()
    FAILED = enum.auto()
    ABORT = enum.auto()


class Choice(enum.Enum):
    APPLY = enum.auto()
    SKIP = enum.auto()
    ABORT = enum.auto()


class EnvService:
    """Pulls and pushes the .env files .kireku.json lists, relative to the project root.

    Who may read or write a secret is decided by the store (GCP IAM on the person's own
    login); this service holds no credentials. Without ask, nobody is there to resolve a
    conflict, so a differing file is kept and reported instead.
    """

    def __init__(
        self,
        *,
        store: SecretStore,
        root: Path,
        out: TextIO,
        err: TextIO,
        origin_name: Callable[[], str | None],
        shared_project: str,
        ask: Ask | None = None,
    ) -> None:
        self._store = store
        self._root = root
        self._out = out
        self._err = err
        self._origin_name = origin_name
        self._shared_project = shared_project
        self._ask = ask

    def pull(self, files: Sequence[str], force: bool = False) -> int:
        """Writes each file from its secret. 0 when every file was written or kept on request."""
        return self._each(self._pull_file, files, force)

    def push(self, files: Sequence[str], force: bool = False) -> int:
        """Uploads each file as its secret's latest version, creating the secret the first time."""
        return self._each(self._push_file, files, force)

    def _each(
        self,
        action: Callable[[str, str, str, bool], Outcome],
        requested: Sequence[str],
        force: bool,
    ) -> int:
        config = load_config(self._root)
        project = self._project_name(config)
        for path in requested:
            if path not in config.env:
                raise KirekuError(f"{path} is not listed in {CONFIG_NAME}")
        paths = list(requested) or config.env
        secrets_project = config.gcp_project or self._shared_project
        if config.gcp_project:
            self._refuse_shared_secrets(project, config.env)
        self._ensure_gcloud()

        failed = False
        for path in paths:
            if config.gcp_project:
                secret = repo_secret_name(project, path)
            else:
                secret = shared_secret_name(project, path)
            outcome = action(secrets_project, secret, path, force)
            if outcome is Outcome.ABORT:
                return 1
            failed = failed or outcome is Outcome.FAILED
        return 1 if failed else 0

    def _project_name(self, config: Config) -> str:
        project = config.project or self._origin_name()
        if not project:
            raise KirekuError(f'no "project" in {CONFIG_NAME} and no origin remote to take it from')
        if "--" in project:
            raise KirekuError(
                f"project name '{project}' cannot contain '--'; set another in {CONFIG_NAME}"
            )
        return project

    @staticmethod
    def _refuse_shared_secrets(project: str, paths: Sequence[str]) -> None:
        """Without a hash, two paths can slug to one secret; refuse that before touching files."""
        seen: set[str] = set()
        for path in paths:
            secret = repo_secret_name(project, path)
            if secret in seen:
                raise KirekuError(
                    f"two files in {CONFIG_NAME} would share the secret {secret}; rename one"
                )
            seen.add(secret)

    def _ensure_gcloud(self) -> None:
        if not self._store.is_installed():
            raise KirekuError(
                f"gcloud not found; install the Google Cloud CLI: {GCLOUD_INSTALL_URL}"
            )
        if self._store.active_account() is None:
            raise KirekuError("no gcloud account is logged in; run gcloud auth login and try again")

    def _pull_file(self, secrets_project: str, secret: str, path: str, force: bool) -> Outcome:
        target = self._root / path
        data = self._store.read(secrets_project, secret)
        if data is None:
            self._fail(
                f"{path}: no access to {secret} in {secrets_project} (ask an admin for access)"
            )
            return Outcome.FAILED
        if target.is_file() and target.read_bytes() != data and not force:
            if self._ask is None:
                self._fail(
                    f"{path}: your local copy differs and was kept (use --force to overwrite)"
                )
                return Outcome.FAILED
            self._err.write(f"  ! {path}: your local copy differs from Secret Manager\n")
            self._err.write(render_conflict(target.read_bytes(), data, path))
            choice = self._choose(PULL_PROMPT, apply="f", skip="k")
            if choice is Choice.SKIP:
                self._out.write(f"  kept {path}\n")
                return Outcome.OK
            if choice is Choice.ABORT:
                self._fail(f"{path}: kept; pull aborted")
                return Outcome.ABORT
        _write_private(target, data)
        self._out.write(f"  ok {path}\n")
        return Outcome.OK

    def _push_file(self, secrets_project: str, secret: str, path: str, force: bool) -> Outcome:
        source = self._root / path
        if not source.is_file():
            self._fail(f"{path}: no local file to push")
            return Outcome.FAILED
        data = source.read_bytes()
        remote = self._store.read(secrets_project, secret)
        if remote is None:
            # Unreadable means missing, or readable only by others; a writer without read
            # access still adds a version.
            written = self._store.create(secrets_project, secret, data) or self._add_version(
                secrets_project, secret, path, data
            )
            if not written:
                return Outcome.FAILED
            self._out.write(f"  ok {path}\n")
            return Outcome.OK
        if remote == data:
            self._out.write(f"  ok {path} (already up to date)\n")
            return Outcome.OK
        if not force:
            if self._ask is None:
                self._fail(
                    f"{path}: Secret Manager has a different version and was kept"
                    " (use --force to replace it)"
                )
                return Outcome.FAILED
            self._err.write(f"  ! {path}: Secret Manager has a different version\n")
            self._err.write(render_conflict(data, remote, path))
            choice = self._choose(PUSH_PROMPT, apply="p", skip="s")
            if choice is Choice.SKIP:
                self._out.write(f"  skipped {path}\n")
                return Outcome.OK
            if choice is Choice.ABORT:
                self._fail(f"{path}: not pushed; push aborted")
                return Outcome.ABORT
        if not self._add_version(secrets_project, secret, path, data):
            return Outcome.FAILED
        self._out.write(f"  ok {path}\n")
        return Outcome.OK

    def _add_version(self, secrets_project: str, secret: str, path: str, data: bytes) -> bool:
        if self._store.add_version(secrets_project, secret, data):
            return True
        self._fail(
            f"{path}: no write access to {secret} in {secrets_project} (ask an admin for access)"
        )
        return False

    def _choose(self, prompt: str, *, apply: str, skip: str) -> Choice:
        """Asks until the reply is apply, skip or a; the end of input aborts."""
        assert self._ask is not None
        while True:
            reply = self._ask(prompt)
            answer = "a" if reply is None else reply.strip().lower()
            if answer == apply:
                return Choice.APPLY
            if answer == skip:
                return Choice.SKIP
            if answer == "a":
                return Choice.ABORT

    def _fail(self, message: str) -> None:
        self._err.write(f"  x {message}\n")


def _write_private(target: Path, data: bytes) -> None:
    """Writes through a temp file in the target's folder, so a failure never leaves half a file.

    The file ends up readable and writable by its owner only (0600).
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temp_name = tempfile.mkstemp(prefix=".kireku-pull.", dir=target.parent)
    try:
        with os.fdopen(descriptor, "wb") as temp_file:
            temp_file.write(data)
        os.replace(temp_name, target)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temp_name)
        raise
    target.chmod(0o600)
