"""The project name a repository's origin remote implies."""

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
