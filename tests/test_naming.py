import hashlib

from kireku.naming import repo_secret_name, shared_secret_name, slug


def test_slug_lowercases_and_joins_runs_of_other_characters() -> None:
    assert slug("services/WhatsApp-Stack/.env") == "services-whatsapp-stack-env"
    assert slug("/.env.local/") == "env-local"


def test_repo_secret_name_is_prefixed_and_has_no_hash() -> None:
    assert repo_secret_name("soporte", "app/.env") == "kireku-soporte-app-env"


def test_repo_secret_name_fits_the_secret_manager_limit() -> None:
    name = repo_secret_name("shop", "a" * 400)

    assert len(name) == 255
    assert name.startswith("kireku-shop-aaa")


def test_shared_secret_name_ends_with_a_hash_of_the_path() -> None:
    digest = hashlib.sha256(b"backend/.env").hexdigest()[:6]

    assert shared_secret_name("shop", "backend/.env") == f"shop--backend-env-{digest}"


def test_shared_secret_names_keep_paths_that_slug_alike_apart() -> None:
    assert shared_secret_name("shop", "backend/.env") != shared_secret_name("shop", "backend.env")


def test_shared_secret_name_fits_the_secret_manager_limit() -> None:
    name = shared_secret_name("shop", "a" * 400)

    assert len(name) == 255
