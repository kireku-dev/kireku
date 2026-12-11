import io
import json
from pathlib import Path

import pytest

from kireku.changes import ChangesService, detect_changes
from kireku.config import ChangesConfig
from kireku.errors import KirekuError
from tests.fakes import FakeChangeSource

CONFIG = ChangesConfig(
    base="main",
    ignore=["docs/**", "odd/**", "**/*.md"],
    all_when=[".github/**", "Makefile"],
    areas={
        "backend": ["backend/**", "contracts/**"],
        "frontend": ["frontend/**", "contracts/**"],
        "infra": ["infra/**"],
    },
)


def source(*files: str) -> FakeChangeSource:
    return FakeChangeSource(files=list(files), merge_bases={"origin/main": "base1"})


def changes(
    repo: FakeChangeSource,
    base: str | None = None,
    output_format: str = "json",
    github_output: Path | None = None,
) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    status = ChangesService(
        source=repo, config=CONFIG, out=out, err=err, github_output=github_output
    ).run(base=base, output_format=output_format)
    return status, out.getvalue(), err.getvalue()


def areas_of(repo: FakeChangeSource, base: str | None = None) -> dict[str, bool]:
    status, out, _ = changes(repo, base)
    assert status == 0
    result: dict[str, bool] = json.loads(out)["areas"]
    return result


def test_the_default_base_is_the_merge_base_with_origin() -> None:
    repo = source("backend/app.py")

    assert detect_changes(repo, CONFIG, None).base == "base1"
    assert repo.compared == ["base1"]


def test_without_origin_the_base_falls_back_to_the_local_branch() -> None:
    repo = FakeChangeSource(files=[], merge_bases={"main": "local1"})

    assert detect_changes(repo, CONFIG, None).base == "local1"


def test_an_explicit_base_is_compared_directly() -> None:
    repo = FakeChangeSource(files=[], commits={"abc": "abc123"})

    detected = detect_changes(repo, CONFIG, "abc")

    assert (detected.base, detected.everything) == ("abc123", None)
    assert repo.compared == ["abc123"]


def test_only_the_area_of_a_changed_file_changes() -> None:
    assert areas_of(source("frontend/src/App.tsx")) == {
        "backend": False,
        "frontend": True,
        "infra": False,
    }


def test_a_file_counts_for_every_area_it_matches() -> None:
    assert areas_of(source("contracts/openapi.json")) == {
        "backend": True,
        "frontend": True,
        "infra": False,
    }


def test_ignored_files_change_no_area() -> None:
    status, out, _ = changes(source("docs/adr.md", "backend/README.md", "odd/tasks/x.md"))

    assert status == 0
    assert json.loads(out) == {
        "areas": {"backend": False, "frontend": False, "infra": False},
        "files": [],
        "all": False,
    }


def test_all_when_changes_every_area() -> None:
    _, out, _ = changes(source(".github/workflows/ci.yml"))

    assert json.loads(out) == {
        "areas": {"backend": True, "frontend": True, "infra": True},
        "files": [".github/workflows/ci.yml"],
        "all": True,
    }


def test_an_ignored_file_never_triggers_all_when() -> None:
    config = ChangesConfig(base="main", ignore=["**/*.md"], all_when=[".github/**"], areas={})

    assert detect_changes(source(".github/README.md"), config, None).everything is None


def test_an_unresolved_base_changes_everything_and_says_so() -> None:
    repo = FakeChangeSource(files=["backend/app.py"])

    status, out, err = changes(repo, base="0" * 40)

    assert status == 0
    assert json.loads(out) == {
        "areas": {"backend": True, "frontend": True, "infra": True},
        "files": [],
        "all": True,
    }
    assert err == (
        f"kireku: base {'0' * 40} could not be resolved; treating everything as changed\n"
    )
    assert repo.compared == []


def test_no_merge_base_changes_everything() -> None:
    detected = detect_changes(FakeChangeSource(), CONFIG, None)

    assert detected.everything == "no merge base with origin/main or main could be found"


def test_git_failing_to_list_files_changes_everything() -> None:
    repo = FakeChangeSource(files=None, merge_bases={"origin/main": "base1"})

    assert detect_changes(repo, CONFIG, None).everything == "git could not list the changed files"


def test_text_lists_each_area_with_its_reason() -> None:
    repo = source("backend/a.py", "backend/b.py", "backend/c.py", "backend/d.py", "docs/x.md")

    status, out, err = changes(repo, output_format="text")

    assert (status, err) == (0, "")
    assert out == (
        "base: base1 (merge base with origin/main)\n"
        "  backend   changed    backend/a.py, backend/b.py, backend/c.py and 1 more\n"
        "  frontend  unchanged\n"
        "  infra     unchanged\n"
    )


def test_text_gives_the_reason_when_everything_changed() -> None:
    _, out, _ = changes(source("Makefile"), output_format="text")

    assert out.splitlines()[1] == "  backend   changed    Makefile matches changes.all_when"


def test_github_appends_outputs_and_prints_text(tmp_path: Path) -> None:
    output = tmp_path / "github_output"
    output.write_text("earlier=1\n")

    status, out, _ = changes(source("infra/main.tf"), output_format="github", github_output=output)

    assert status == 0
    assert output.read_text() == "earlier=1\nbackend=false\nfrontend=false\ninfra=true\n"
    assert "  infra     changed    infra/main.tf\n" in out


def test_github_without_an_output_file_fails_clearly() -> None:
    with pytest.raises(KirekuError, match=r"GITHUB_OUTPUT is not set"):
        changes(source("infra/main.tf"), output_format="github")


def test_without_areas_changes_fails_clearly() -> None:
    config = ChangesConfig(base="main", ignore=[], all_when=[], areas={})
    service = ChangesService(
        source=source(), config=config, out=io.StringIO(), err=io.StringIO(), github_output=None
    )

    with pytest.raises(KirekuError, match=r'no "changes\.areas" in \.kireku\.json'):
        service.run(base=None, output_format="text")
