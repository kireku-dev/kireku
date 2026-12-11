import pytest

from kireku.globs import inside, matches, matches_any


@pytest.mark.parametrize(
    ("pattern", "path"),
    [
        ("docs/**", "docs/a.md"),
        ("docs/**", "docs/deep/er/a.md"),
        ("**/*.md", "README.md"),
        ("**/*.md", "backend/docs/notes.md"),
        ("backend/**/models.py", "backend/models.py"),
        ("backend/**/models.py", "backend/src/shop/models.py"),
        ("backend/src/*.py", "backend/src/main.py"),
        ("frontend/*.ts", "frontend/vite.config.ts"),
        ("Makefile", "Makefile"),
        ("src/?.py", "src/a.py"),
    ],
)
def test_matching_paths(pattern: str, path: str) -> None:
    assert matches(pattern, path)


@pytest.mark.parametrize(
    ("pattern", "path"),
    [
        ("backend/src/*.py", "backend/src/kernel/db.py"),
        ("frontend/*.ts", "frontend/src/main.ts"),
        ("docs/**", "documents/a.md"),
        ("**/*.md", "README.mdx"),
        ("Makefile", "backend/Makefile"),
        ("src/?.py", "src/ab.py"),
        ("a.b", "axb"),
    ],
)
def test_paths_that_do_not_match(pattern: str, path: str) -> None:
    assert not matches(pattern, path)


@pytest.mark.parametrize("pattern", ["infra", "infra/", "infra/modules"])
def test_a_folder_pattern_matches_everything_inside_it(pattern: str) -> None:
    assert matches(pattern, "infra/modules/db/main.tf")
    assert not matches(pattern, "infrastructure/main.tf")


def test_matches_any() -> None:
    assert matches_any(["docs/**", "**/*.md"], "README.md")
    assert not matches_any(["docs/**", "**/*.md"], "backend/app.py")
    assert not matches_any([], "backend/app.py")


@pytest.mark.parametrize(
    ("path", "folder", "expected"),
    [
        ("backend/tests/unit/sales/test_a.py", "backend/tests/unit/sales", True),
        ("backend/tests/unit/sales", "backend/tests/unit/sales/", True),
        ("backend/tests/unit/salesman/test_a.py", "backend/tests/unit/sales", False),
    ],
)
def test_inside(path: str, folder: str, expected: bool) -> None:
    assert inside(path, folder) is expected
