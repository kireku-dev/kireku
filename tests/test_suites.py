import dataclasses
import io
from pathlib import Path

import pytest

from kireku.config import ChangesConfig, Imports, Suite
from kireku.errors import KirekuError
from kireku.ports import CommandResult
from kireku.suites import SuiteService
from tests.fakes import FakeChangeSource, FakeRunner, ok

CHANGES = ChangesConfig(base="main", ignore=["**/*.md"], all_when=["Makefile"], areas={})

BACKEND = Suite(
    name="backend",
    domains="backend/src/shop",
    imports=Imports(language="python", package="shop"),
    tests=["backend/tests/unit/{domain}", "backend/tests/integration/{domain}"],
    always=["backend/tests/architecture"],
    all_when=["backend/src/shop/kernel/**", "backend/src/shop/*.py"],
    strip="backend/",
    run='make test-api ARGS="{tests}"',
    run_all="make test-api",
)

FRONTEND = Suite(
    name="frontend",
    domains="frontend/src/modules",
    imports=None,
    tests=["frontend/src/modules/{domain}"],
    always=[],
    all_when=[],
    strip="frontend/",
    run='make test-web ARGS="{tests}"',
    run_all="make test-web",
)

SOURCES = {
    "backend/src/shop/main.py": "import shop.sales\n",
    "backend/src/shop/kernel/__init__.py": "",
    "backend/src/shop/identity/__init__.py": "import shop.kernel\n",
    "backend/src/shop/sales/__init__.py": "from shop import identity\n",
    "backend/src/shop/billing/__init__.py": "from shop.sales import Sale\n",
    "backend/src/shop/stock/__init__.py": "import os\n",
    "backend/src/shop/reports/__init__.py": "",
    "backend/tests/unit/identity/test_user.py": "",
    "backend/tests/integration/identity/test_repo.py": "",
    "backend/tests/unit/sales/test_sale.py": "",
    "backend/tests/unit/billing/test_invoice.py": "",
    "backend/tests/unit/stock/test_stock.py": "",
    "backend/tests/architecture/test_rules.py": "",
    "frontend/src/modules/system/page.tsx": "",
    "frontend/src/modules/catalog/page.tsx": "",
}


@pytest.fixture
def root(tmp_path: Path) -> Path:
    for name, text in SOURCES.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    # Not a domain: Python's own cache folder.
    (tmp_path / "backend/src/shop/__pycache__").mkdir()
    return tmp_path


def select(
    root: Path,
    *changed: str,
    runner: FakeRunner | None = None,
    suite: str = "backend",
    base: str | None = None,
    everything: bool = False,
    dry_run: bool = False,
    source: FakeChangeSource | None = None,
    suites: dict[str, Suite] | None = None,
) -> tuple[int, str, str, FakeRunner]:
    runner = runner or FakeRunner()
    out, err = io.StringIO(), io.StringIO()
    service = SuiteService(
        source=source or FakeChangeSource(files=list(changed), merge_bases={"origin/main": "b1"}),
        changes=CHANGES,
        suites={"backend": BACKEND, "frontend": FRONTEND} if suites is None else suites,
        root=root,
        runner=runner,
        out=out,
        err=err,
    )
    status = service.run(suite, base=base, everything=everything, dry_run=dry_run)
    return status, out.getvalue(), err.getvalue(), runner


def shell(root: Path, command: str) -> tuple[str, ...]:
    return ("sh", "-c", f"cd {root} && {command}")


def test_a_changed_domain_runs_its_tests_and_its_importers_transitively(root: Path) -> None:
    status, out, err, runner = select(root, "backend/src/shop/identity/models.py")

    command = (
        'make test-api ARGS="tests/unit/identity tests/integration/identity'
        ' tests/unit/sales tests/unit/billing tests/architecture"'
    )
    assert (status, err) == (0, "")
    assert out == (
        "backend: affected domains since b1 (merge base with origin/main)\n"
        "  identity  changed\n"
        "  sales     imports identity\n"
        "  billing   imports sales\n"
        f"run: {command}\n"
    )
    assert runner.calls == [(shell(root, command), None)]


def test_a_changed_test_file_selects_its_domain(root: Path) -> None:
    _, out, _, runner = select(root, "backend/tests/unit/stock/test_stock.py")

    assert "  stock  tests changed\n" in out
    assert runner.calls[0][0] == shell(
        root, 'make test-api ARGS="tests/unit/stock tests/architecture"'
    )


def test_a_test_only_change_does_not_select_the_importers(root: Path) -> None:
    _, out, _, runner = select(root, "backend/tests/unit/identity/test_user.py")

    assert "imports" not in out
    assert runner.calls[0][0] == shell(
        root,
        'make test-api ARGS="tests/unit/identity tests/integration/identity tests/architecture"',
    )


def test_test_paths_that_do_not_exist_are_skipped(root: Path) -> None:
    _, _, _, runner = select(root, "backend/src/shop/billing/invoice.py")

    assert runner.calls[0][0] == shell(
        root, 'make test-api ARGS="tests/unit/billing tests/architecture"'
    )


def test_a_change_to_an_always_path_runs_the_always_paths(root: Path) -> None:
    _, out, _, runner = select(root, "backend/tests/architecture/test_rules.py")

    assert "  backend/tests/architecture  changed\n" in out
    assert runner.calls[0][0] == shell(root, 'make test-api ARGS="tests/architecture"')


def test_suite_all_when_runs_everything(root: Path) -> None:
    status, out, _, runner = select(root, "backend/src/shop/kernel/db.py")

    assert status == 0
    assert out == (
        "backend: every test (backend/src/shop/kernel/db.py matches test.backend.all_when)\n"
        "run: make test-api\n"
    )
    assert runner.calls == [(shell(root, "make test-api"), None)]


def test_changes_all_when_runs_everything(root: Path) -> None:
    _, out, _, runner = select(root, "Makefile")

    assert out.startswith("backend: every test (Makefile matches changes.all_when)\n")
    assert runner.calls[0][0] == shell(root, "make test-api")


def test_the_all_option_runs_everything_without_asking_git(root: Path) -> None:
    source = FakeChangeSource(files=None)

    _, out, _, runner = select(root, everything=True, source=source)

    assert out.startswith("backend: every test (--all)\n")
    assert runner.calls[0][0] == shell(root, "make test-api")
    assert source.compared == []


def test_an_unresolved_base_runs_everything_and_says_so(root: Path) -> None:
    status, out, err, runner = select(root, base="0" * 40, source=FakeChangeSource())

    assert status == 0
    assert err == (
        f"kireku: base {'0' * 40} could not be resolved; treating everything as changed\n"
    )
    assert out.startswith(f"backend: every test (base {'0' * 40} could not be resolved)\n")
    assert runner.calls[0][0] == shell(root, "make test-api")


def test_nothing_affected_exits_0_without_running(root: Path) -> None:
    status, out, _, runner = select(root, "frontend/src/modules/system/page.tsx", "README.md")

    assert (status, out, runner.calls) == (
        0,
        "backend: no affected domains; no tests needed\n",
        [],
    )


def test_a_domain_without_tests_still_runs_the_always_paths(root: Path) -> None:
    _, out, _, runner = select(root, "backend/src/shop/reports/x.py")

    assert "  reports  changed\n" in out
    assert runner.calls[0][0] == shell(root, 'make test-api ARGS="tests/architecture"')


def test_affected_domains_without_any_test_path_run_nothing(root: Path) -> None:
    suites = {"backend": dataclasses.replace(BACKEND, always=[])}

    status, out, _, runner = select(root, "backend/src/shop/reports/x.py", suites=suites)

    assert (status, runner.calls) == (0, [])
    assert out.endswith("no tests exist for the affected domains; no tests needed\n")


def test_a_suite_without_imports_only_runs_changed_domains(root: Path) -> None:
    _, out, _, runner = select(root, "frontend/src/modules/catalog/page.tsx", suite="frontend")

    assert "  catalog  changed\n" in out
    assert runner.calls[0][0] == shell(root, 'make test-web ARGS="src/modules/catalog"')


def test_the_exit_code_of_the_tests_is_passed_through(root: Path) -> None:
    def failing(argv: tuple[str, ...], data: bytes | None) -> CommandResult:
        return CommandResult(returncode=3, stdout=b"", stderr=b"")

    status, _, _, _ = select(root, "backend/src/shop/stock/x.py", runner=FakeRunner(failing))

    assert status == 3


def test_dry_run_prints_the_command_and_runs_nothing(root: Path) -> None:
    status, out, _, runner = select(root, "backend/src/shop/stock/x.py", dry_run=True)

    assert (status, runner.calls) == (0, [])
    assert out.endswith('would run: make test-api ARGS="tests/unit/stock tests/architecture"\n')


def test_dry_run_with_all_prints_run_all(root: Path) -> None:
    _, out, _, runner = select(root, everything=True, dry_run=True)

    assert (out, runner.calls) == ("backend: every test (--all)\nwould run: make test-api\n", [])


def test_an_unknown_suite_exits_2_with_the_suites(root: Path) -> None:
    status, out, err, runner = select(root, suite="mobile")

    assert (status, out, runner.calls) == (2, "", [])
    assert err == "kireku: unknown suite 'mobile'; suites in .kireku.json: backend, frontend\n"


def test_without_suites_the_message_says_so(root: Path) -> None:
    status, _, err, _ = select(root, suite="backend", suites={})

    assert status == 2
    assert err == "kireku: unknown suite 'backend'; .kireku.json has no \"test\" suites\n"


def test_a_missing_domains_folder_fails_clearly(root: Path) -> None:
    (root / "frontend/src/modules/system/page.tsx").unlink()
    (root / "frontend/src/modules/system").rmdir()
    (root / "frontend/src/modules/catalog/page.tsx").unlink()
    (root / "frontend/src/modules/catalog").rmdir()
    (root / "frontend/src/modules").rmdir()

    with pytest.raises(KirekuError, match=r'"test\.frontend\.domains" folder frontend/src/modules'):
        select(root, "frontend/x.ts", suite="frontend")


def test_a_passing_test_run_exits_0(root: Path) -> None:
    runner = FakeRunner(lambda argv, data: ok())

    assert select(root, "backend/src/shop/stock/x.py", runner=runner)[0] == 0
