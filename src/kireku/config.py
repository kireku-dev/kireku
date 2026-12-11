"""Finding and reading a project's .kireku.json."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

from kireku.errors import KirekuError

CONFIG_NAME = ".kireku.json"


@dataclass(frozen=True)
class Config:
    """A project's .kireku.json. An empty or missing name is None."""

    project: str | None
    gcp_project: str | None
    env: list[str]


def find_root(start: Path) -> Path:
    """The nearest folder, from start upwards, that holds a .kireku.json.

    Paths in the config are relative to it, so commands work from any subfolder.
    """
    start = start.resolve()
    for folder in (start, *start.parents):
        if (folder / CONFIG_NAME).is_file():
            return folder
    raise KirekuError(
        f"no {CONFIG_NAME} here or in any parent folder; run kireku from a project that has one"
    )


def load_config(root: Path) -> Config:
    """The settings of the env commands, which need "env"."""
    data = _read(root / CONFIG_NAME)
    env = data.get("env")
    if not isinstance(env, list) or not env or not all(isinstance(path, str) for path in env):
        raise KirekuError(f'{CONFIG_NAME} needs an "env" list of file paths')
    return Config(
        project=_optional_name(data, "project"),
        gcp_project=_optional_name(data, "gcp_project"),
        env=env,
    )


def _read(path: Path) -> dict[str, object]:
    try:
        text = path.read_text()
    except OSError as error:
        raise KirekuError(f"cannot read {path}: {error.strerror}") from error
    try:
        data = json.loads(text)
    except ValueError as error:
        raise KirekuError(f"{path.name} is not valid JSON: {error}") from error
    if not isinstance(data, dict):
        raise KirekuError(f"{path.name} must hold a JSON object")
    return data


def _optional_name(data: dict[str, object], key: str) -> str | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise KirekuError(f'{CONFIG_NAME}: "{key}" must be a string')
    return value or None


# Area names become GitHub Actions output names and suite names command arguments, so both
# keep to a safe alphabet.
SAFE_NAME = re.compile(r"[A-Za-z0-9_-]+")


@dataclass(frozen=True)
class ChangesConfig:
    """The "changes" section: what counts as a change and which area each file belongs to."""

    base: str
    ignore: list[str]
    all_when: list[str]
    areas: dict[str, list[str]]


@dataclass(frozen=True)
class Imports:
    """How to find which domains import which: only Python, by its import statements."""

    language: str
    package: str


@dataclass(frozen=True)
class Suite:
    """One entry of the "test" section: a set of domains and how to test only some of them."""

    name: str
    domains: str
    imports: Imports | None
    tests: list[str]
    always: list[str]
    all_when: list[str]
    strip: str
    run: str
    run_all: str


CHANGES_KEYS = ("base", "ignore", "all_when", "areas")
SUITE_KEYS = ("domains", "imports", "tests", "always", "all_when", "strip", "run", "run_all")


def load_changes(path: Path) -> ChangesConfig:
    """The "changes" section of the config at path; every key is optional."""
    label = path.name
    section = _section(_read(path), "changes", label, CHANGES_KEYS)
    areas = section.get("areas", {})
    if not isinstance(areas, dict):
        raise KirekuError(f'{label}: "changes.areas" must map area names to lists of globs')
    for name in areas:
        if not SAFE_NAME.fullmatch(name):
            raise KirekuError(
                f"{label}: area name '{name}' may only use letters, digits, '_' and '-'"
            )
    return ChangesConfig(
        base=_text(section, "changes.base", label, default="main"),
        ignore=_strings(section, "changes.ignore", label),
        all_when=_strings(section, "changes.all_when", label),
        areas={name: _strings(areas, f"changes.areas.{name}", label) for name in areas},
    )


def load_suites(path: Path) -> dict[str, Suite]:
    """The "test" section of the config at path, by suite name; empty when it is missing."""
    label = path.name
    suites = _read(path).get("test", {})
    if not isinstance(suites, dict):
        raise KirekuError(f'{label}: "test" must map suite names to objects')
    for name in suites:
        if not SAFE_NAME.fullmatch(name):
            raise KirekuError(
                f"{label}: suite name '{name}' may only use letters, digits, '_' and '-'"
            )
    return {name: _suite(suites, name, label) for name in suites}


def _suite(suites: dict[str, object], name: str, label: str) -> Suite:
    key = f"test.{name}"
    section = _section(suites, key, label, SUITE_KEYS)
    tests = _strings(section, f"{key}.tests", label, kind="paths")
    if not tests:
        raise KirekuError(f'{label}: "{key}.tests" must be a non-empty list of paths')
    if not all("{domain}" in path for path in tests):
        raise KirekuError(f'{label}: "{key}.tests" entries must contain {{domain}}')
    run = _text(section, f"{key}.run", label)
    if "{tests}" not in run:
        raise KirekuError(f'{label}: "{key}.run" must contain {{tests}}')
    strip = section.get("strip", "")
    if not isinstance(strip, str):
        raise KirekuError(f'{label}: "{key}.strip" must be a string')
    return Suite(
        name=name,
        domains=_text(section, f"{key}.domains", label).rstrip("/"),
        imports=_imports(section, f"{key}.imports", label),
        tests=tests,
        always=_strings(section, f"{key}.always", label, kind="paths"),
        all_when=_strings(section, f"{key}.all_when", label),
        strip=strip,
        run=run,
        run_all=_text(section, f"{key}.run_all", label),
    )


def _imports(section: dict[str, object], key: str, label: str) -> Imports | None:
    if section.get("imports") is None:
        return None
    imports = _section(section, key, label, ("language", "package"))
    if imports.get("language") != "python":
        raise KirekuError(f'{label}: "{key}.language" must be "python"')
    return Imports(language="python", package=_text(imports, f"{key}.package", label))


# Each helper takes the dotted key of the value it reads (for example "test.backend.run"),
# reads its last part from the enclosing object, and names the full key in its error.


def _section(
    data: dict[str, object], key: str, label: str, allowed: tuple[str, ...]
) -> dict[str, object]:
    section = data.get(_last(key), {})
    if not isinstance(section, dict):
        raise KirekuError(f'{label}: "{key}" must be an object')
    unknown = sorted(section.keys() - set(allowed))
    if unknown:
        raise KirekuError(f'{label}: unknown key "{key}.{unknown[0]}"')
    return section


def _text(section: dict[str, object], key: str, label: str, default: str | None = None) -> str:
    value = section.get(_last(key), default)
    if not isinstance(value, str) or not value:
        raise KirekuError(f'{label}: "{key}" must be a non-empty string')
    return value


def _strings(
    section: dict[str, object], key: str, label: str, kind: str = "glob patterns"
) -> list[str]:
    value = section.get(_last(key), [])
    if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
        raise KirekuError(f'{label}: "{key}" must be a list of {kind}')
    return value


def _last(key: str) -> str:
    return key.rsplit(".", 1)[-1]
