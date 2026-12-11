"""kireku test: runs only the tests of the domains a change affects."""

import shlex
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from kireku.changes import ChangeSet, detect_changes
from kireku.config import CONFIG_NAME, ChangesConfig, Suite
from kireku.errors import KirekuError
from kireku.globs import inside, matches_any
from kireku.imports import python_import_graph
from kireku.ports import ChangeSource, CommandRunner

# Exit status for a suite .kireku.json does not define, like any other invalid usage.
USAGE_ERROR = 2


@dataclass(frozen=True)
class Selection:
    """What to test: everything (and why), or the affected names with their reasons.

    A name is a domain, or an always path that changed itself. paths are the test paths
    that exist on disk, relative to the project root.
    """

    everything: str | None
    reasons: dict[str, str]
    paths: list[str]


def select_tests(suite: Suite, changes: ChangeSet, root: Path) -> Selection:
    if changes.everything:
        return Selection(everything=changes.everything, reasons={}, paths=[])
    trigger = next((path for path in changes.files if matches_any(suite.all_when, path)), None)
    if trigger:
        everything = f"{trigger} matches test.{suite.name}.all_when"
        return Selection(everything=everything, reasons={}, paths=[])

    domains = _domains(root, suite)
    reasons: dict[str, str] = {}
    for domain in domains:
        if any(inside(path, f"{suite.domains}/{domain}") for path in changes.files):
            reasons[domain] = "changed"
        elif any(
            inside(path, template.replace("{domain}", domain))
            for path in changes.files
            for template in suite.tests
        ):
            reasons[domain] = "tests changed"
    changed = [domain for domain, reason in reasons.items() if reason == "changed"]
    if suite.imports is not None and changed:
        graph = python_import_graph(root / suite.domains, suite.imports.package, domains)
        _add_importers(graph, changed, reasons)
    for always in suite.always:
        if any(inside(path, always) for path in changes.files):
            reasons[always] = "changed"

    candidates = [
        template.replace("{domain}", domain)
        for domain in reasons
        if domain in domains
        for template in suite.tests
    ]
    if reasons:
        candidates += suite.always
    paths = [path for path in dict.fromkeys(candidates) if (root / path).exists()]
    return Selection(everything=None, reasons=reasons, paths=paths)


class SuiteService:
    """Prints what a change affects and runs the suite's command on just those tests.

    The command runs in a shell from the project root through runner, whose output should
    reach the terminal; the exit status is the command's.
    """

    def __init__(
        self,
        *,
        source: ChangeSource,
        changes: ChangesConfig,
        suites: dict[str, Suite],
        root: Path,
        runner: CommandRunner,
        out: TextIO,
        err: TextIO,
    ) -> None:
        self._source = source
        self._changes = changes
        self._suites = suites
        self._root = root
        self._runner = runner
        self._out = out
        self._err = err

    def run(self, name: str, *, base: str | None, everything: bool, dry_run: bool) -> int:
        suite = self._suites.get(name)
        if suite is None:
            known = (
                f"suites in {CONFIG_NAME}: {', '.join(self._suites)}"
                if self._suites
                else f'{CONFIG_NAME} has no "test" suites'
            )
            self._err.write(f"kireku: unknown suite '{name}'; {known}\n")
            return USAGE_ERROR

        if everything:
            command = self._all(suite, "--all")
        else:
            changes = detect_changes(self._source, self._changes, base)
            if changes.unknown:
                self._err.write(f"kireku: {changes.everything}; treating everything as changed\n")
            selection = select_tests(suite, changes, self._root)
            if selection.everything:
                command = self._all(suite, selection.everything)
            elif not selection.reasons:
                self._out.write(f"{suite.name}: no affected domains; no tests needed\n")
                return 0
            else:
                self._out.write(
                    f"{suite.name}: affected domains since {changes.base}"
                    f" ({changes.described_base})\n"
                )
                width = max(len(affected) for affected in selection.reasons) + 2
                for affected, reason in selection.reasons.items():
                    self._out.write(f"  {affected:<{width}}{reason}\n")
                if not selection.paths:
                    self._out.write("no tests exist for the affected domains; no tests needed\n")
                    return 0
                tests = " ".join(path.removeprefix(suite.strip) for path in selection.paths)
                command = suite.run.replace("{tests}", tests)

        if dry_run:
            self._out.write(f"would run: {command}\n")
            return 0
        self._out.write(f"run: {command}\n")
        self._out.flush()
        result = self._runner.run(["sh", "-c", f"cd {shlex.quote(str(self._root))} && {command}"])
        return result.returncode

    def _all(self, suite: Suite, reason: str) -> str:
        self._out.write(f"{suite.name}: every test ({reason})\n")
        return suite.run_all


def _domains(root: Path, suite: Suite) -> list[str]:
    """The suite's domains: the folders directly under "domains", minus hidden and private ones
    such as __pycache__."""
    folder = root / suite.domains
    if not folder.is_dir():
        raise KirekuError(
            f'"test.{suite.name}.domains" folder {suite.domains} does not exist in {root}'
        )
    return sorted(
        child.name
        for child in folder.iterdir()
        if child.is_dir() and not child.name.startswith((".", "_"))
    )


def _add_importers(graph: dict[str, set[str]], changed: list[str], reasons: dict[str, str]) -> None:
    """Adds to reasons every domain that imports a changed one, transitively, naming the
    import. Only source changes spread: a domain whose tests alone changed behaves the same
    for the domains that import it."""
    importers: dict[str, list[str]] = {}
    for domain, imported in graph.items():
        for target in imported:
            importers.setdefault(target, []).append(domain)
    queue = deque(sorted(changed))
    while queue:
        affected = queue.popleft()
        for importer in sorted(importers.get(affected, [])):
            if importer not in reasons:
                reasons[importer] = f"imports {affected}"
                queue.append(importer)
