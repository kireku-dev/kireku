from pathlib import Path

import pytest

from kireku.git import GitChangeSource, origin_repo_name
from kireku.ports import CommandResult
from tests.fakes import FakeRunner, failed, ok


@pytest.mark.parametrize(
    "url",
    [
        b"git@github.com:Org/shop.git\n",
        b"https://github.com/Org/shop.git\n",
        b"https://github.com/Org/shop\n",
        b"git@host:shop.git\n",
    ],
)
def test_the_origin_repo_name_is_the_last_part_of_its_url(url: bytes) -> None:
    runner = FakeRunner(lambda argv, data: ok(url))

    assert origin_repo_name(runner, Path("/work/shop")) == "shop"
    assert runner.calls == [(("git", "-C", "/work/shop", "remote", "get-url", "origin"), None)]


def test_without_an_origin_there_is_no_name() -> None:
    assert origin_repo_name(FakeRunner(lambda argv, data: failed()), Path("/w")) is None


def git_handler(responses: dict[str, CommandResult]) -> FakeRunner:
    """Answers each git command by its subcommand (the word after -C <root>)."""
    return FakeRunner(lambda argv, data: responses.get(argv[3], failed()))


def test_merge_base_is_the_commit_git_prints() -> None:
    runner = git_handler({"merge-base": ok(b"abc123\n")})

    assert GitChangeSource(runner, Path("/w")).merge_base("origin/main") == "abc123"
    assert runner.calls == [(("git", "-C", "/w", "merge-base", "HEAD", "origin/main"), None)]


def test_merge_base_is_none_when_git_fails() -> None:
    assert GitChangeSource(git_handler({}), Path("/w")).merge_base("origin/main") is None


def test_commit_verifies_a_ref() -> None:
    runner = git_handler({"rev-parse": ok(b"def456\n")})

    assert GitChangeSource(runner, Path("/w")).commit("HEAD~1") == "def456"
    assert runner.calls == [
        (("git", "-C", "/w", "rev-parse", "--verify", "--quiet", "HEAD~1^{commit}"), None)
    ]


def test_an_unknown_commit_is_none() -> None:
    assert GitChangeSource(git_handler({}), Path("/w")).commit("0" * 40) is None


def test_changed_files_joins_the_diff_and_untracked_files() -> None:
    runner = git_handler(
        {
            "diff": ok(b"backend/a.py\x00docs/with space.md\x00"),
            "ls-files": ok(b"new/file.ts\x00backend/a.py\x00"),
        }
    )

    files = GitChangeSource(runner, Path("/w")).changed_files("abc123")

    assert files == ["backend/a.py", "docs/with space.md", "new/file.ts"]
    assert [argv for argv, _ in runner.calls] == [
        (
            "git", "-C", "/w", "diff", "--name-only", "--no-renames", "--relative", "-z",
            "abc123", "--",
        ),
        ("git", "-C", "/w", "ls-files", "--others", "--exclude-standard", "-z"),
    ]  # fmt: skip


def test_changed_files_is_none_when_git_fails() -> None:
    runner = git_handler({"ls-files": ok(b"")})

    assert GitChangeSource(runner, Path("/w")).changed_files("abc123") is None
