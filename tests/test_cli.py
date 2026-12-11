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
    status = run(
        argv,
        cwd=cwd,
        runner=runner or FakeRunner(gcloud),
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


def test_version(tmp_path: Path) -> None:
    assert call(["--version"], tmp_path) == (0, "kireku 0.1.0\n", "")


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
