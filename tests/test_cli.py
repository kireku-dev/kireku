import io
import json
import os
import stat
from collections.abc import Mapping
from pathlib import Path

from kireku.cli import run
from kireku.ports import CommandResult
from tests.fakes import NOT_FOUND, FakeRunner, ok


def gcloud(argv: tuple[str, ...], data: bytes | None) -> CommandResult:
    if argv[1:3] == ("auth", "list"):
        return ok(b"dev@example.com\n")
    if argv[1:4] == ("secrets", "versions", "access"):
        return ok(b"A=1\n")
    return ok()


def call(
    argv: list[str],
    cwd: Path,
    runner: FakeRunner | None = None,
    environ: Mapping[str, str] | None = None,
    stdin: str = "",
) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    runner = runner or FakeRunner(gcloud)
    status = run(
        argv,
        cwd=cwd,
        runner=runner,
        shell=runner,
        out=out,
        err=err,
        stdin=io.StringIO(stdin),
        environ=environ if environ is not None else {"PATH": "/usr/bin", "HOME": str(cwd)},
    )
    return status, out.getvalue(), err.getvalue()


def project(root: Path, *paths: str) -> None:
    config = {"project": "shop", "gcp_project": "shop-gcp", "env": list(paths)}
    (root / ".kireku.json").write_text(json.dumps(config))


def test_help_lists_the_commands(tmp_path: Path) -> None:
    status, out, _ = call(["--help"], tmp_path)

    assert status == 0
    assert "kireku env pull [--force] [file...]" in out
    assert "kireku env push [--force] [file...]" in out
    assert "kireku doctor" in out
    assert "kireku changes [--base REF] [--format text|json|github] [--config PATH]" in out
    assert "kireku test <suite> [--base REF] [--all] [--dry-run] [--config PATH]" in out


def test_version(tmp_path: Path) -> None:
    assert call(["--version"], tmp_path) == (0, "kireku 0.2.0\n", "")


def test_no_command_prints_the_usage_and_exits_2(tmp_path: Path) -> None:
    status, out, err = call([], tmp_path)

    assert (status, out) == (2, "")
    assert "usage: kireku" in err


def test_env_without_a_subcommand_exits_2(tmp_path: Path) -> None:
    status, _, err = call(["env"], tmp_path)

    assert status == 2
    assert "usage: kireku env" in err


def test_an_unknown_option_exits_2(tmp_path: Path) -> None:
    status, _, err = call(["env", "pull", "--bogus"], tmp_path)

    assert status == 2
    assert "unrecognized arguments: --bogus" in err


def test_env_pull_outside_a_project_fails_clearly(tmp_path: Path) -> None:
    status, _, err = call(["env", "pull"], tmp_path)

    assert status == 1
    assert err == (
        "kireku: no .kireku.json here or in any parent folder;"
        " run kireku from a project that has one\n"
    )


def test_env_pull_from_a_subfolder_writes_relative_to_the_config(tmp_path: Path) -> None:
    project(tmp_path, "app/.env")
    subfolder = tmp_path / "docs" / "notes"
    subfolder.mkdir(parents=True)
    runner = FakeRunner(gcloud)

    assert call(["env", "pull"], subfolder, runner) == (0, "  ok app/.env\n", "")

    assert (tmp_path / "app/.env").read_bytes() == b"A=1\n"
    assert stat.S_IMODE((tmp_path / "app/.env").stat().st_mode) == 0o600
    assert (
        (
            "gcloud",
            "secrets",
            "versions",
            "access",
            "latest",
            "--secret=kireku-shop-app-env",
            "--project=shop-gcp",
        ),
        None,
    ) in runner.calls


def test_env_push_force_reaches_the_store(tmp_path: Path) -> None:
    project(tmp_path, ".env")
    (tmp_path / ".env").write_bytes(b"A=2\n")
    runner = FakeRunner(gcloud)

    assert call(["env", "push", "--force", ".env"], tmp_path, runner) == (0, "  ok .env\n", "")
    assert (
        (
            "gcloud",
            "secrets",
            "versions",
            "add",
            "kireku-shop-env",
            "--project=shop-gcp",
            "--data-file=-",
        ),
        b"A=2\n",
    ) in runner.calls


def test_a_conflict_is_asked_on_stdin_when_interactive(tmp_path: Path) -> None:
    project(tmp_path, ".env")
    (tmp_path / ".env").write_bytes(b"A=local\n")
    environ = {"PATH": "/usr/bin", "HOME": str(tmp_path), "KIREKU_INTERACTIVE": "1"}

    status, out, err = call(["env", "pull"], tmp_path, environ=environ, stdin="k\n")

    assert (status, out) == (0, "  kept .env\n")
    assert err.endswith("  [f] overwrite with Secret Manager  [k] keep local  [a] abort: ")


def test_without_a_terminal_a_conflict_is_not_asked(tmp_path: Path) -> None:
    project(tmp_path, ".env")
    (tmp_path / ".env").write_bytes(b"A=local\n")

    status, _, err = call(["env", "pull"], tmp_path, stdin="f\n")

    assert status == 1
    assert "your local copy differs and was kept" in err


def test_the_shared_project_can_be_overridden(tmp_path: Path) -> None:
    (tmp_path / ".kireku.json").write_text(json.dumps({"project": "shop", "env": [".env"]}))
    runner = FakeRunner(gcloud)
    environ = {"PATH": "/usr/bin", "HOME": str(tmp_path), "KIREKU_ENVS_PROJECT": "team-envs"}

    assert call(["env", "pull"], tmp_path, runner, environ=environ)[0] == 0
    assert any("--project=team-envs" in argv for argv, _ in runner.calls)


def test_doctor_reports_a_missing_gcloud(tmp_path: Path) -> None:
    status, out, _ = call(["doctor"], tmp_path, FakeRunner(lambda argv, data: NOT_FOUND))

    assert status == 1
    assert "  FAIL  gcloud is installed" in out


def test_gcloud_is_found_in_the_home_sdk_when_not_on_path(tmp_path: Path) -> None:
    sdk_gcloud = tmp_path / "google-cloud-sdk" / "bin" / "gcloud"
    sdk_gcloud.parent.mkdir(parents=True)
    sdk_gcloud.write_text("#!/bin/sh\n")
    sdk_gcloud.chmod(0o755)
    runner = FakeRunner(lambda argv, data: ok(b"dev@example.com\n"))
    environ = {"PATH": os.fspath(tmp_path / "empty"), "HOME": str(tmp_path)}

    assert call(["doctor"], tmp_path, runner, environ=environ)[0] == 0
    assert runner.calls[0][0] == (str(sdk_gcloud), "--version")


CI_CONFIG = {
    "changes": {
        "ignore": ["docs/**"],
        "areas": {"backend": ["backend/**"], "frontend": ["frontend/**"]},
    },
    "test": {
        "backend": {
            "domains": "backend/src/shop",
            "tests": ["backend/tests/{domain}"],
            "strip": "backend/",
            "run": "pytest {tests}",
            "run_all": "pytest",
        }
    },
}


def ci_project(root: Path) -> None:
    (root / ".kireku.json").write_text(json.dumps(CI_CONFIG))
    (root / "backend/src/shop/sales").mkdir(parents=True)
    (root / "backend/tests/sales").mkdir(parents=True)


def git(*changed: str) -> FakeRunner:
    def handler(argv: tuple[str, ...], data: bytes | None) -> CommandResult:
        if argv[:1] != ("git",):
            return CommandResult(returncode=5, stdout=b"", stderr=b"")
        if argv[3] == "merge-base":
            return ok(b"base1\n")
        if argv[3] == "diff":
            return ok("\0".join(changed).encode())
        return ok()

    return FakeRunner(handler)


def test_changes_prints_the_areas(tmp_path: Path) -> None:
    ci_project(tmp_path)

    status, out, err = call(["changes", "--format", "json"], tmp_path, git("backend/x.py"))

    assert (status, err) == (0, "")
    assert json.loads(out)["areas"] == {"backend": True, "frontend": False}


def test_changes_compares_with_the_given_base(tmp_path: Path) -> None:
    ci_project(tmp_path)
    runner = git("frontend/a.ts")

    assert call(["changes", "--base", "abc"], tmp_path, runner)[0] == 0
    assert (
        ("git", "-C", str(tmp_path), "rev-parse", "--verify", "--quiet", "abc^{commit}"),
        None,
    ) in runner.calls


def test_changes_for_github_writes_to_github_output(tmp_path: Path) -> None:
    ci_project(tmp_path)
    output = tmp_path / "github-output"
    environ = {"PATH": "/usr/bin", "GITHUB_OUTPUT": str(output)}

    status, _, _ = call(
        ["changes", "--format", "github"], tmp_path, git("docs/a.md"), environ=environ
    )

    assert status == 0
    assert output.read_text() == "backend=false\nfrontend=false\n"


def test_changes_for_github_without_github_output_fails(tmp_path: Path) -> None:
    ci_project(tmp_path)

    status, _, err = call(["changes", "--format", "github"], tmp_path, git())

    assert status == 1
    assert "kireku: GITHUB_OUTPUT is not set" in err


def test_an_unknown_format_exits_2(tmp_path: Path) -> None:
    status, _, err = call(["changes", "--format", "xml"], tmp_path, git())

    assert status == 2
    assert "invalid choice: 'xml'" in err


def test_the_config_can_come_from_another_file(tmp_path: Path) -> None:
    ci_project(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "ci.json").write_text((tmp_path / ".kireku.json").read_text())
    (tmp_path / ".kireku.json").unlink()

    status, out, _ = call(
        ["changes", "--config", str(elsewhere / "ci.json"), "--format", "json"],
        tmp_path,
        git("frontend/a.ts"),
    )

    assert status == 0
    assert json.loads(out)["areas"] == {"backend": False, "frontend": True}


def test_test_runs_the_affected_tests_in_a_shell(tmp_path: Path) -> None:
    ci_project(tmp_path)
    runner = git("backend/src/shop/sales/x.py")

    status, out, _ = call(["test", "backend"], tmp_path, runner)

    assert status == 5
    assert out.endswith("run: pytest tests/sales\n")
    assert runner.calls[-1] == (("sh", "-c", f"cd {tmp_path} && pytest tests/sales"), None)


def test_test_all_and_dry_run(tmp_path: Path) -> None:
    ci_project(tmp_path)
    runner = git()

    status, out, _ = call(["test", "backend", "--all", "--dry-run"], tmp_path, runner)

    assert (status, out) == (0, "backend: every test (--all)\nwould run: pytest\n")
    assert runner.calls == []


def test_test_with_an_unknown_suite_exits_2(tmp_path: Path) -> None:
    ci_project(tmp_path)

    status, _, err = call(["test", "mobile"], tmp_path, git())

    assert status == 2
    assert err == "kireku: unknown suite 'mobile'; suites in .kireku.json: backend\n"


def test_test_without_a_suite_exits_2(tmp_path: Path) -> None:
    status, _, err = call(["test"], tmp_path, git())

    assert status == 2
    assert "the following arguments are required: suite" in err


def test_a_bad_ci_config_exits_1(tmp_path: Path) -> None:
    (tmp_path / ".kireku.json").write_text(json.dumps({"changes": {"areas": []}}))

    status, _, err = call(["changes"], tmp_path, git())

    assert status == 1
    assert err == ('kireku: .kireku.json: "changes.areas" must map area names to lists of globs\n')
