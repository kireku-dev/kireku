"""Which domains of a Python package import which, read from their import statements."""

import ast
from collections.abc import Collection
from pathlib import Path


def python_import_graph(
    folder: Path, package: str, domains: Collection[str]
) -> dict[str, set[str]]:
    """Domain -> the other domains it imports. folder is the package `package` on disk.

    A domain is a subpackage of folder. It depends on another when any of its files imports
    `package.other`, anything under it, or `from package import other`, absolutely or
    relatively. Files that do not parse are skipped: they cannot be imported either.
    """
    graph: dict[str, set[str]] = {}
    for domain in sorted(domains):
        for path in sorted((folder / domain).rglob("*.py")):
            try:
                tree = ast.parse(path.read_bytes(), filename=str(path))
            except (SyntaxError, ValueError):
                continue
            module = [package, *path.relative_to(folder).with_suffix("").parts]
            for imported in _imported_modules(tree, module):
                if len(imported) > 1 and imported[0] == package:
                    target = imported[1]
                    if target != domain and target in domains:
                        graph.setdefault(domain, set()).add(target)
    return graph


def _imported_modules(tree: ast.AST, module: list[str]) -> list[list[str]]:
    """Every module tree imports, as dotted parts, with relative imports made absolute."""
    # Relative imports start from the module's package; for an __init__ that is the
    # package itself, so dropping the last part works for both.
    current_package = module[:-1]
    imported: list[list[str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.extend(alias.name.split(".") for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            ups = node.level - 1
            if node.level and ups >= len(current_package):
                continue  # beyond the top-level package: Python refuses it too
            base = current_package[: len(current_package) - ups] if node.level else []
            base = base + (node.module.split(".") if node.module else [])
            if len(base) == 1:
                # from package import domain: each name may be a subpackage.
                imported.extend([*base, alias.name] for alias in node.names)
            else:
                imported.append(base)
    return imported
