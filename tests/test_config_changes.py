import json
from pathlib import Path

import pytest

from kireku.config import ChangesConfig, Imports, Suite, load_changes, load_config, load_suites
from kireku.errors import KirekuError

BACKEND = {
    "domains": "backend/src/shop",
    "imports": {"language": "python", "package": "shop"},
    "tests": ["backend/tests/unit/{domain}", "backend/tests/integration/{domain}"],
    "always": ["backend/tests/architecture"],
    "all_when": ["backend/src/shop/kernel/**"],
    "strip": "backend/",
    "run": 'make test-api ARGS="{tests}"',
    "run_all": "make test-api",
}


def write(folder: Path, content: object) -> Path:
    path = folder / ".kireku.json"
    path.write_text(content if isinstance(content, str) else json.dumps(content))
    return path


def test_changes_reads_the_full_section(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        {
            "changes": {
                "base": "develop",
                "ignore": ["docs/**"],
                "all_when": ["Makefile"],
                "areas": {"backend": ["backend/**", "contracts/**"]},
            }
        },
    )

    assert load_changes(path) == ChangesConfig(
        base="develop",
        ignore=["docs/**"],
        all_when=["Makefile"],
        areas={"backend": ["backend/**", "contracts/**"]},
    )


def test_changes_defaults_when_the_section_is_missing(tmp_path: Path) -> None:
    path = write(tmp_path, {"env": [".env"]})

    assert load_changes(path) == ChangesConfig(base="main", ignore=[], all_when=[], areas={})


def test_the_new_sections_do_not_need_env(tmp_path: Path) -> None:
    path = write(tmp_path, {"changes": {"areas": {"web": ["web/**"]}}, "test": {"api": BACKEND}})

    assert load_changes(path).areas == {"web": ["web/**"]}
    assert list(load_suites(path)) == ["api"]


def test_env_commands_still_need_env_with_the_new_sections(tmp_path: Path) -> None:
    write(tmp_path, {"changes": {"areas": {"web": ["web/**"]}}})

    with pytest.raises(KirekuError, match=r'needs an "env" list'):
        load_config(tmp_path)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ("main", r'"changes" must be an object'),
        ({"base": ""}, r'"changes\.base" must be a non-empty string'),
        ({"ignore": "docs/**"}, r'"changes\.ignore" must be a list of glob patterns'),
        ({"all_when": [1]}, r'"changes\.all_when" must be a list of glob patterns'),
        ({"areas": ["backend"]}, r'"changes\.areas" must map area names to lists of globs'),
        ({"areas": {"backend": "backend/**"}}, r'"changes\.areas\.backend" must be a list'),
        ({"areas": {"back end": ["b/**"]}}, r"area name 'back end' may only use"),
        ({"bases": "main"}, r'unknown key "changes\.bases"'),
    ],
)
def test_bad_changes_fail_clearly(tmp_path: Path, changes: object, message: str) -> None:
    path = write(tmp_path, {"changes": changes})

    with pytest.raises(KirekuError, match=rf"^\.kireku\.json: {message}"):
        load_changes(path)


def test_suites_read_the_full_shape(tmp_path: Path) -> None:
    path = write(tmp_path, {"test": {"backend": BACKEND}})

    assert load_suites(path) == {
        "backend": Suite(
            name="backend",
            domains="backend/src/shop",
            imports=Imports(language="python", package="shop"),
            tests=["backend/tests/unit/{domain}", "backend/tests/integration/{domain}"],
            always=["backend/tests/architecture"],
            all_when=["backend/src/shop/kernel/**"],
            strip="backend/",
            run='make test-api ARGS="{tests}"',
            run_all="make test-api",
        )
    }


def test_suite_optional_keys_default_to_empty(tmp_path: Path) -> None:
    minimal = {"domains": "web/modules", "tests": ["web/modules/{domain}"]}
    path = write(tmp_path, {"test": {"web": {**minimal, "run": "t {tests}", "run_all": "t"}}})

    suite = load_suites(path)["web"]

    assert (suite.imports, suite.always, suite.all_when, suite.strip) == (None, [], [], "")


def test_no_test_section_means_no_suites(tmp_path: Path) -> None:
    assert load_suites(write(tmp_path, {})) == {}


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"domains": None}, r'"test\.backend\.domains" must be a non-empty string'),
        ({"tests": []}, r'"test\.backend\.tests" must be a non-empty list of paths'),
        ({"tests": ["backend/tests"]}, r'"test\.backend\.tests" entries must contain \{domain\}'),
        ({"always": "x"}, r'"test\.backend\.always" must be a list of paths'),
        ({"run": "make test-api"}, r'"test\.backend\.run" must contain \{tests\}'),
        ({"run_all": ""}, r'"test\.backend\.run_all" must be a non-empty string'),
        ({"strip": 3}, r'"test\.backend\.strip" must be a string'),
        ({"imports": "python"}, r'"test\.backend\.imports" must be an object'),
        (
            {"imports": {"language": "go", "package": "shop"}},
            r'"test\.backend\.imports\.language" must be "python"',
        ),
        (
            {"imports": {"language": "python"}},
            r'"test\.backend\.imports\.package" must be a non-empty string',
        ),
        ({"runall": "x"}, r'unknown key "test\.backend\.runall"'),
    ],
)
def test_bad_suites_fail_clearly(tmp_path: Path, change: dict[str, object], message: str) -> None:
    suite = {key: value for key, value in {**BACKEND, **change}.items() if value is not None}
    path = write(tmp_path, {"test": {"backend": suite}})

    with pytest.raises(KirekuError, match=rf"^\.kireku\.json: {message}"):
        load_suites(path)


def test_the_test_section_must_be_an_object_of_suites(tmp_path: Path) -> None:
    path = write(tmp_path, {"test": {"backend": "make test"}})

    with pytest.raises(KirekuError, match=r'^\.kireku\.json: "test\.backend" must be an object'):
        load_suites(path)


def test_bad_json_fails_clearly_for_the_new_sections(tmp_path: Path) -> None:
    path = write(tmp_path, "{")

    with pytest.raises(KirekuError, match=r"\.kireku\.json is not valid JSON"):
        load_changes(path)


def test_a_missing_config_file_fails_clearly(tmp_path: Path) -> None:
    with pytest.raises(KirekuError, match=r"cannot read .*other\.json"):
        load_changes(tmp_path / "other.json")


def test_suite_names_keep_to_a_safe_alphabet(tmp_path: Path) -> None:
    path = write(tmp_path, {"test": {"back.end": BACKEND}})

    with pytest.raises(KirekuError, match=r"suite name 'back\.end' may only use letters"):
        load_suites(path)
