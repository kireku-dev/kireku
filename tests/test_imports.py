from pathlib import Path

from kireku.imports import python_import_graph

DOMAINS = {"kernel", "identity", "sales", "billing"}


def tree(root: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        path = root / "shop" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return root / "shop"


def test_an_absolute_import_of_another_domain_is_an_edge(tmp_path: Path) -> None:
    folder = tree(
        tmp_path,
        {
            "sales/service.py": "import shop.identity.models\n",
            "billing/api/routes.py": "from shop.sales.service import Sale\n",
        },
    )

    assert python_import_graph(folder, "shop", DOMAINS) == {
        "sales": {"identity"},
        "billing": {"sales"},
    }


def test_from_package_import_domain_is_an_edge(tmp_path: Path) -> None:
    folder = tree(tmp_path, {"sales/__init__.py": "from shop import identity, kernel as k\n"})

    assert python_import_graph(folder, "shop", DOMAINS) == {"sales": {"identity", "kernel"}}


def test_relative_imports_resolve_to_their_domain(tmp_path: Path) -> None:
    folder = tree(
        tmp_path,
        {
            "sales/api/routes.py": "from ...identity import models\nfrom .. import service\n",
            "billing/__init__.py": "from ..sales import Sale\n",
        },
    )

    assert python_import_graph(folder, "shop", DOMAINS) == {
        "sales": {"identity"},
        "billing": {"sales"},
    }


def test_own_domain_stdlib_and_other_packages_are_not_edges(tmp_path: Path) -> None:
    folder = tree(
        tmp_path,
        {
            "sales/service.py": (
                "import os\nimport json as j\nfrom pathlib import Path\n"
                "import shop.sales.models\nfrom shop.sales import models\n"
                "import shopify.identity\nfrom shop import main\nimport shop\n"
            ),
        },
    )

    assert python_import_graph(folder, "shop", DOMAINS) == {}


def test_imports_inside_functions_count(tmp_path: Path) -> None:
    folder = tree(
        tmp_path,
        {"sales/service.py": "def late() -> None:\n    from shop.billing import invoice\n"},
    )

    assert python_import_graph(folder, "shop", DOMAINS) == {"sales": {"billing"}}


def test_a_file_that_does_not_parse_is_skipped(tmp_path: Path) -> None:
    folder = tree(
        tmp_path,
        {
            "sales/broken.py": "def (:\n",
            "sales/service.py": "import shop.identity\n",
        },
    )

    assert python_import_graph(folder, "shop", DOMAINS) == {"sales": {"identity"}}


def test_files_outside_the_domains_are_not_read(tmp_path: Path) -> None:
    folder = tree(tmp_path, {"main.py": "import shop.sales\n", "sales/x.py": ""})

    assert python_import_graph(folder, "shop", DOMAINS) == {}
