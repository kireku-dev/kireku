"""kireku changes: which areas of a project changed since a base commit."""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from kireku.config import CONFIG_NAME, ChangesConfig
from kireku.errors import KirekuError
from kireku.globs import matches_any
from kireku.ports import ChangeSource

# How many files the text format names for each changed area.
SHOWN_FILES = 3


@dataclass(frozen=True)
class ChangeSet:
    """The changed files minus the ignored ones.

    everything says why every area counts as changed (a file matched all_when, or the
    changes could not be computed), or is None. unknown is True in the second case, when
    files is empty because nobody could list them.
    """

    base: str | None
    described_base: str
    files: list[str]
    everything: str | None
    unknown: bool = False


def detect_changes(source: ChangeSource, config: ChangesConfig, base: str | None) -> ChangeSet:
    """Compares with base when given, otherwise with the merge base of HEAD and the branch."""
    if base is not None:
        commit = source.commit(base)
        described = f"--base {base}"
        unresolved = f"base {base} could not be resolved"
    else:
        remote = f"origin/{config.base}"
        commit = source.merge_base(remote)
        described = f"merge base with {remote}"
        if commit is None:
            commit = source.merge_base(config.base)
            described = f"merge base with {config.base}"
        unresolved = f"no merge base with {remote} or {config.base} could be found"
    if commit is None:
        return ChangeSet(
            base=None, described_base=described, files=[], everything=unresolved, unknown=True
        )

    listed = source.changed_files(commit)
    if listed is None:
        return ChangeSet(
            base=commit,
            described_base=described,
            files=[],
            everything="git could not list the changed files",
            unknown=True,
        )
    files = [path for path in listed if not matches_any(config.ignore, path)]
    trigger = next((path for path in files if matches_any(config.all_when, path)), None)
    everything = f"{trigger} matches changes.all_when" if trigger else None
    return ChangeSet(base=commit, described_base=described, files=files, everything=everything)


class ChangesService:
    """Prints which areas changed, for people (text), scripts (json) or GitHub Actions.

    github_output is the file GitHub Actions reads step outputs from ($GITHUB_OUTPUT).
    """

    def __init__(
        self,
        *,
        source: ChangeSource,
        config: ChangesConfig,
        out: TextIO,
        err: TextIO,
        github_output: Path | None,
    ) -> None:
        self._source = source
        self._config = config
        self._out = out
        self._err = err
        self._github_output = github_output

    def run(self, *, base: str | None, output_format: str) -> int:
        if not self._config.areas:
            raise KirekuError(f'no "changes.areas" in {CONFIG_NAME}; declare at least one area')
        if output_format == "github" and self._github_output is None:
            raise KirekuError(
                "GITHUB_OUTPUT is not set; --format github only works inside GitHub Actions"
            )
        changes = detect_changes(self._source, self._config, base)
        if changes.unknown:
            self._err.write(f"kireku: {changes.everything}; treating everything as changed\n")
        touched = {
            area: [path for path in changes.files if matches_any(globs, path)]
            for area, globs in self._config.areas.items()
        }
        changed = {area: bool(changes.everything or files) for area, files in touched.items()}

        if output_format == "json":
            document = {"areas": changed, "files": changes.files, "all": bool(changes.everything)}
            self._out.write(json.dumps(document, indent=2) + "\n")
            return 0
        if output_format == "github":
            assert self._github_output is not None
            with self._github_output.open("a") as output:
                output.writelines(
                    f"{area}={str(value).lower()}\n" for area, value in changed.items()
                )
        self._write_text(changes, touched)
        return 0

    def _write_text(self, changes: ChangeSet, touched: dict[str, list[str]]) -> None:
        base = changes.base or "unresolved"
        self._out.write(f"base: {base} ({changes.described_base})\n")
        width = max(len(area) for area in touched) + 2
        for area, files in touched.items():
            if changes.everything:
                line = f"changed    {changes.everything}"
            elif files:
                line = f"changed    {_some(files)}"
            else:
                line = "unchanged"
            self._out.write(f"  {area:<{width}}{line}\n")


def _some(files: Sequence[str]) -> str:
    shown = ", ".join(files[:SHOWN_FILES])
    hidden = len(files) - SHOWN_FILES
    return f"{shown} and {hidden} more" if hidden > 0 else shown
