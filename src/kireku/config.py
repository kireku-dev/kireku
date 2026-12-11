"""Finding and reading a project's .kireku.json."""

import json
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
    try:
        data = json.loads((root / CONFIG_NAME).read_text())
    except ValueError as error:
        raise KirekuError(f"{CONFIG_NAME} is not valid JSON: {error}") from error
    if not isinstance(data, dict):
        raise KirekuError(f"{CONFIG_NAME} must hold a JSON object")
    env = data.get("env")
    if not isinstance(env, list) or not env or not all(isinstance(path, str) for path in env):
        raise KirekuError(f'{CONFIG_NAME} needs an "env" list of file paths')
    return Config(
        project=_optional_name(data, "project"),
        gcp_project=_optional_name(data, "gcp_project"),
        env=env,
    )


def _optional_name(data: dict[str, object], key: str) -> str | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise KirekuError(f'{CONFIG_NAME}: "{key}" must be a string')
    return value or None
