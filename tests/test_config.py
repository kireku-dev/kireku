import json
from pathlib import Path

import pytest

from kireku.config import Config, find_root, load_config
from kireku.errors import KirekuError


def write_config(folder: Path, content: object) -> None:
    text = content if isinstance(content, str) else json.dumps(content)
    (folder / ".kireku.json").write_text(text)


def test_find_root_returns_the_folder_holding_the_config(tmp_path: Path) -> None:
    write_config(tmp_path, {"env": [".env"]})

    assert find_root(tmp_path) == tmp_path


def test_find_root_walks_up_from_a_subfolder(tmp_path: Path) -> None:
    write_config(tmp_path, {"env": [".env"]})
    nested = tmp_path / "services" / "api"
    nested.mkdir(parents=True)

    assert find_root(nested) == tmp_path


def test_find_root_picks_the_nearest_config(tmp_path: Path) -> None:
    write_config(tmp_path, {"env": [".env"]})
    inner = tmp_path / "inner"
    inner.mkdir()
    write_config(inner, {"env": [".env"]})

    assert find_root(inner / ".") == inner


def test_find_root_without_a_config_fails_clearly(tmp_path: Path) -> None:
    with pytest.raises(KirekuError, match=r"no \.kireku\.json here or in any parent folder"):
        find_root(tmp_path)


def test_load_config_reads_the_sample_shape(tmp_path: Path) -> None:
    write_config(
        tmp_path,
        {
            "project": "soporte-kireku",
            "gcp_project": "soporte-kireku",
            "env": ["app/.env", "services/whatsapp-stack/.env"],
        },
    )

    assert load_config(tmp_path) == Config(
        project="soporte-kireku",
        gcp_project="soporte-kireku",
        env=["app/.env", "services/whatsapp-stack/.env"],
    )


def test_project_and_gcp_project_are_optional(tmp_path: Path) -> None:
    write_config(tmp_path, {"project": "", "env": [".env"]})

    assert load_config(tmp_path) == Config(project=None, gcp_project=None, env=[".env"])


def test_bad_json_fails_clearly(tmp_path: Path) -> None:
    write_config(tmp_path, '{"env": [".env"')

    with pytest.raises(KirekuError, match=r"\.kireku\.json is not valid JSON: "):
        load_config(tmp_path)


def test_a_config_that_is_not_an_object_fails_clearly(tmp_path: Path) -> None:
    write_config(tmp_path, [".env"])

    with pytest.raises(KirekuError, match=r"\.kireku\.json must hold a JSON object"):
        load_config(tmp_path)


@pytest.mark.parametrize(
    "content",
    [{"project": "shop"}, {"env": []}, {"env": ".env"}, {"env": [".env", 3]}],
    ids=["missing", "empty", "not-a-list", "not-strings"],
)
def test_env_must_be_a_list_of_paths(tmp_path: Path, content: object) -> None:
    write_config(tmp_path, content)

    with pytest.raises(KirekuError, match=r'\.kireku\.json needs an "env" list of file paths'):
        load_config(tmp_path)


@pytest.mark.parametrize("key", ["project", "gcp_project"])
def test_names_must_be_strings(tmp_path: Path, key: str) -> None:
    write_config(tmp_path, {key: 7, "env": [".env"]})

    with pytest.raises(KirekuError, match=rf'\.kireku\.json: "{key}" must be a string'):
        load_config(tmp_path)
