"""The kireku command line. The only place where concrete classes are chosen and wired."""

import argparse
import os
import shutil
import sys
from collections.abc import Mapping, Sequence
from contextlib import redirect_stderr, redirect_stdout
from importlib.metadata import version
from pathlib import Path
from typing import TextIO

from kireku import logo
from kireku.changes import ChangesService
from kireku.config import CONFIG_NAME, find_root, load_changes, load_suites
from kireku.doctor import DoctorService
from kireku.env import Ask, EnvService
from kireku.errors import KirekuError
from kireku.gcloud import GcloudSecretStore
from kireku.git import GitChangeSource, origin_repo_name
from kireku.ports import CommandRunner
from kireku.runner import SubprocessRunner
from kireku.suites import SuiteService

# Where a repo without "gcp_project" keeps its secrets; KIREKU_ENVS_PROJECT overrides it.
DEFAULT_ENVS_PROJECT = "kireku-envs"

COMMANDS = """\
commands:
  kireku env pull [--force] [file...]   Write this project's .env files from Secret Manager
  kireku env push [--force] [file...]   Upload this project's .env files to Secret Manager
                                        (needs write access)
  kireku doctor                         Check that this machine is set up for kireku
  kireku changes [--base REF] [--format text|json|github] [--config PATH]
                                        Show which areas changed since the base commit
  kireku test <suite> [--base REF] [--all] [--dry-run] [--config PATH]
                                        Run only the tests of the domains a change affects

kireku reads .kireku.json from the current folder or the nearest parent folder; with
--config, it reads that file and paths are relative to the current folder.
Access to each secret is decided by GCP IAM on your own gcloud login; kireku holds no
credentials.
"""


def main() -> None:
    sys.exit(
        run(
            sys.argv[1:],
            cwd=Path.cwd(),
            runner=SubprocessRunner(),
            shell=SubprocessRunner(capture=False),
            out=sys.stdout,
            err=sys.stderr,
            stdin=sys.stdin,
            environ=os.environ,
        )
    )


def run(
    argv: Sequence[str],
    *,
    cwd: Path,
    runner: CommandRunner,
    shell: CommandRunner,
    out: TextIO,
    err: TextIO,
    stdin: TextIO,
    environ: Mapping[str, str],
) -> int:
    """runner captures what it runs (git, gcloud); shell shares the terminal (test runs)."""
    parser, env_parser = _parsers()
    if list(argv[:1]) in (["-h"], ["--help"]) and logo.wants_logo(out, environ, _columns(environ)):
        out.write(logo.render(environ))
    with redirect_stdout(out), redirect_stderr(err):
        try:
            args = parser.parse_args(argv)
        except SystemExit as exit_:
            return exit_.code if isinstance(exit_.code, int) else 2
    if args.command is None:
        parser.print_help(err)
        return 2
    if args.command == "env" and args.env_command is None:
        env_parser.print_help(err)
        return 2

    store = GcloudSecretStore(runner, executable=_find_gcloud(environ))
    try:
        if args.command in ("changes", "test"):
            root, config = _ci_config(args.config, cwd)
            source = GitChangeSource(runner, root)
            if args.command == "changes":
                github_output = environ.get("GITHUB_OUTPUT")
                return ChangesService(
                    source=source,
                    config=load_changes(config),
                    out=out,
                    err=err,
                    github_output=Path(github_output) if github_output else None,
                ).run(base=args.base, output_format=args.format)
            return SuiteService(
                source=source,
                changes=load_changes(config),
                suites=load_suites(config),
                root=root,
                runner=shell,
                out=out,
                err=err,
            ).run(args.suite, base=args.base, everything=args.all, dry_run=args.dry_run)
        if args.command == "doctor":
            return DoctorService(store=store, out=out).run()
        root = find_root(cwd)
        service = EnvService(
            store=store,
            root=root,
            out=out,
            err=err,
            origin_name=lambda: origin_repo_name(runner, root),
            shared_project=environ.get("KIREKU_ENVS_PROJECT") or DEFAULT_ENVS_PROJECT,
            ask=_terminal_ask(stdin, err) if _is_interactive(stdin, err, environ) else None,
        )
        if args.env_command == "pull":
            return service.pull(args.files, force=args.force)
        return service.push(args.files, force=args.force)
    except KirekuError as error:
        err.write(f"kireku: {error}\n")
        return 1


def _parsers() -> tuple[argparse.ArgumentParser, argparse.ArgumentParser]:
    parser = argparse.ArgumentParser(
        prog="kireku",
        description=(
            "Share a project's .env files through Google Secret Manager, and find what a"
            " change affects to run only that in CI and tests."
        ),
        epilog=COMMANDS,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"kireku {version('kireku')}")
    commands = parser.add_subparsers(dest="command", metavar="<command>")

    env_parser = commands.add_parser("env", help="Pull and push this project's .env files.")
    env_commands = env_parser.add_subparsers(dest="env_command", metavar="<command>")
    for name, description in (
        ("pull", "Write this project's .env files from Secret Manager."),
        ("push", "Upload this project's .env files to Secret Manager (needs write access)."),
    ):
        command = env_commands.add_parser(name, help=description, description=description)
        command.add_argument(
            "--force",
            action="store_true",
            help="replace without asking when the local and remote versions differ",
        )
        command.add_argument(
            "files", nargs="*", metavar="file", help="only these files of .kireku.json"
        )

    doctor_description = "Check that this machine is set up for kireku."
    commands.add_parser("doctor", help=doctor_description, description=doctor_description)

    changes_description = "Show which areas of .kireku.json changed since the base commit."
    changes = commands.add_parser(
        "changes", help=changes_description, description=changes_description
    )
    _change_options(changes)
    changes.add_argument(
        "--format",
        choices=("text", "json", "github"),
        default="text",
        help="github also appends area=true|false lines to $GITHUB_OUTPUT (default: text)",
    )

    test_description = "Run only the tests of the domains a change affects."
    test = commands.add_parser("test", help=test_description, description=test_description)
    test.add_argument("suite", help='a suite of the "test" section of .kireku.json')
    _change_options(test)
    test.add_argument(
        "--all", action="store_true", help="run every test of the suite (its run_all command)"
    )
    test.add_argument("--dry-run", action="store_true", help="print the command without running it")
    return parser, env_parser


def _change_options(command: argparse.ArgumentParser) -> None:
    command.add_argument(
        "--base",
        metavar="REF",
        help="compare with this commit (default: the merge base with origin/<changes.base>)",
    )
    command.add_argument(
        "--config",
        metavar="PATH",
        help=f"read this file instead of {CONFIG_NAME}; paths are relative to the current folder",
    )


def _ci_config(config: str | None, cwd: Path) -> tuple[Path, Path]:
    """The project root and the config file to read."""
    if config is not None:
        return cwd.resolve(), cwd / config
    root = find_root(cwd)
    return root, root / CONFIG_NAME


def _columns(environ: Mapping[str, str]) -> int:
    """Terminal width: $COLUMNS when set (tests, CI), else what the terminal reports."""
    try:
        return int(environ["COLUMNS"])
    except (KeyError, ValueError):
        return shutil.get_terminal_size().columns


def _find_gcloud(environ: Mapping[str, str]) -> str:
    """gcloud from PATH, or the per-user install under ~/google-cloud-sdk."""
    if shutil.which("gcloud", path=environ.get("PATH", "")):
        return "gcloud"
    home_sdk = Path(environ.get("HOME", "~")).expanduser() / "google-cloud-sdk" / "bin" / "gcloud"
    if os.access(home_sdk, os.X_OK):
        return str(home_sdk)
    return "gcloud"


def _is_interactive(stdin: TextIO, err: TextIO, environ: Mapping[str, str]) -> bool:
    """A conflict is asked only when someone is at a terminal.

    KIREKU_INTERACTIVE=1 or 0 forces it either way.
    """
    forced = environ.get("KIREKU_INTERACTIVE")
    if forced in ("1", "0"):
        return forced == "1"
    return stdin.isatty() and err.isatty()


def _terminal_ask(stdin: TextIO, err: TextIO) -> Ask:
    def ask(prompt: str) -> str | None:
        err.write(f"  {prompt}: ")
        err.flush()
        reply = stdin.readline()
        return reply or None

    return ask
