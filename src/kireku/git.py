"""What git knows about a repository: its origin's name and the files changed since a commit."""

from pathlib import Path

from kireku.ports import CommandRunner


def origin_repo_name(runner: CommandRunner, root: Path) -> str | None:
    """Org/shop.git -> shop. None when the folder has no origin remote."""
    result = runner.run(["git", "-C", str(root), "remote", "get-url", "origin"])
    if result.returncode != 0:
        return None
    url = result.stdout.decode(errors="replace").strip()
    name = url.rsplit("/", 1)[-1].rsplit(":", 1)[-1].removesuffix(".git")
    return name or None


class GitChangeSource:
    """ChangeSource on the git CLI. Paths are relative to root, which may be a subfolder."""

    def __init__(self, runner: CommandRunner, root: Path) -> None:
        self._runner = runner
        self._root = root

    def merge_base(self, ref: str) -> str | None:
        return self._line("merge-base", "HEAD", ref)

    def commit(self, ref: str) -> str | None:
        return self._line("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")

    def changed_files(self, base: str) -> list[str] | None:
        # Both sides of a rename count, and so do uncommitted and untracked files.
        diff = self._paths("diff", "--name-only", "--no-renames", "--relative", "-z", base, "--")
        untracked = self._paths("ls-files", "--others", "--exclude-standard", "-z")
        if diff is None or untracked is None:
            return None
        return list(dict.fromkeys([*diff, *untracked]))

    def _line(self, *arguments: str) -> str | None:
        result = self._runner.run(["git", "-C", str(self._root), *arguments])
        text = result.stdout.decode(errors="replace").strip()
        return text if result.returncode == 0 and text else None

    def _paths(self, *arguments: str) -> list[str] | None:
        result = self._runner.run(["git", "-C", str(self._root), *arguments])
        if result.returncode != 0:
            return None
        return [path for path in result.stdout.decode(errors="replace").split("\0") if path]
