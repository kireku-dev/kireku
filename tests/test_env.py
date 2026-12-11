import io
import json
import stat
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from kireku.env import EnvService
from kireku.errors import KirekuError
from kireku.naming import shared_secret_name
from tests.fakes import InMemorySecretStore

GCP = "shop-gcp"
APP = ("shop-gcp", "kireku-shop-app-env")
WORKER = ("shop-gcp", "kireku-shop-services-worker-env")


@dataclass
class Answers:
    """Scripted answers to conflict prompts; None stands for end of input."""

    replies: list[str | None]
    prompts: list[str] = field(default_factory=list)

    def __call__(self, prompt: str) -> str | None:
        self.prompts.append(prompt)
        return self.replies.pop(0)


@dataclass
class Setup:
    root: Path
    store: InMemorySecretStore
    out: io.StringIO
    err: io.StringIO
    origin: str | None = None

    def service(self, ask: Callable[[str], str | None] | None = None) -> EnvService:
        return EnvService(
            store=self.store,
            root=self.root,
            out=self.out,
            err=self.err,
            origin_name=lambda: self.origin,
            shared_project="kireku-envs",
            ask=ask,
        )

    def config(self, **content: object) -> None:
        (self.root / ".kireku.json").write_text(json.dumps(content))

    def file(self, path: str) -> Path:
        return self.root / path


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    project = Setup(tmp_path, InMemorySecretStore(), io.StringIO(), io.StringIO())
    project.config(project="shop", gcp_project=GCP, env=["app/.env", "services/worker/.env"])
    yield project


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


# --- pull -----------------------------------------------------------------------------------


def test_pull_writes_every_listed_file_readable_only_by_its_owner(setup: Setup) -> None:
    setup.store.secrets[APP] = b"A=1\n"
    setup.store.secrets[WORKER] = b"W=1\n"

    assert setup.service().pull([]) == 0

    assert setup.file("app/.env").read_bytes() == b"A=1\n"
    assert setup.file("services/worker/.env").read_bytes() == b"W=1\n"
    assert mode(setup.file("app/.env")) == 0o600
    assert mode(setup.file("services/worker/.env")) == 0o600
    assert setup.out.getvalue() == "  ok app/.env\n  ok services/worker/.env\n"
    assert setup.err.getvalue() == ""


def test_pull_uses_the_shared_project_and_hashed_names_without_gcp_project(setup: Setup) -> None:
    setup.config(project="shop", env=[".env"])
    setup.store.secrets[("kireku-envs", shared_secret_name("shop", ".env"))] = b"S=1\n"

    assert setup.service().pull([]) == 0
    assert setup.file(".env").read_bytes() == b"S=1\n"


def test_pull_only_the_requested_files(setup: Setup) -> None:
    setup.store.secrets[APP] = b"A=1\n"

    assert setup.service().pull(["app/.env"]) == 0
    assert not setup.file("services/worker/.env").exists()


def test_pull_refuses_a_file_not_listed_in_the_config(setup: Setup) -> None:
    with pytest.raises(KirekuError, match=r"^other/\.env is not listed in \.kireku\.json$"):
        setup.service().pull(["other/.env"])


def test_pull_of_a_missing_secret_reports_it_and_keeps_going(setup: Setup) -> None:
    setup.store.secrets[WORKER] = b"W=1\n"

    assert setup.service().pull([]) == 1

    assert not setup.file("app/.env").exists()
    assert list(setup.file("app").glob("*")) == []
    assert setup.file("services/worker/.env").read_bytes() == b"W=1\n"
    assert setup.err.getvalue() == (
        "  x app/.env: no access to kireku-shop-app-env in shop-gcp (ask an admin for access)\n"
    )


def test_pull_overwrites_an_identical_local_file(setup: Setup) -> None:
    setup.config(project="shop", gcp_project=GCP, env=["app/.env"])
    setup.store.secrets[APP] = b"A=1\n"
    setup.file("app").mkdir()
    setup.file("app/.env").write_bytes(b"A=1\n")
    setup.file("app/.env").chmod(0o644)

    assert setup.service().pull([]) == 0
    assert mode(setup.file("app/.env")) == 0o600
    assert setup.out.getvalue() == "  ok app/.env\n"


def test_pull_keeps_a_local_file_that_differs_when_nobody_can_answer(setup: Setup) -> None:
    setup.store.secrets[APP] = b"A=remote\n"
    setup.store.secrets[WORKER] = b"W=1\n"
    setup.file("app").mkdir()
    setup.file("app/.env").write_bytes(b"A=local\n")

    assert setup.service().pull([]) == 1

    assert setup.file("app/.env").read_bytes() == b"A=local\n"
    assert setup.file("services/worker/.env").read_bytes() == b"W=1\n"
    assert setup.err.getvalue() == (
        "  x app/.env: your local copy differs and was kept (use --force to overwrite)\n"
    )
    assert list(setup.file("app").iterdir()) == [setup.file("app/.env")]


def test_pull_force_overwrites_a_local_file_that_differs(setup: Setup) -> None:
    setup.config(project="shop", gcp_project=GCP, env=["app/.env"])
    setup.store.secrets[APP] = b"A=remote\n"
    setup.file("app").mkdir()
    setup.file("app/.env").write_bytes(b"A=local\n")
    setup.file("app/.env").chmod(0o644)

    assert setup.service().pull([], force=True) == 0
    assert setup.file("app/.env").read_bytes() == b"A=remote\n"
    assert mode(setup.file("app/.env")) == 0o600


def conflicted(setup: Setup) -> None:
    setup.store.secrets[APP] = b"A=remote\n"
    setup.store.secrets[WORKER] = b"W=1\n"
    setup.file("app").mkdir()
    setup.file("app/.env").write_bytes(b"A=local\n")


def test_pull_shows_the_conflict_and_overwrites_on_f(setup: Setup) -> None:
    conflicted(setup)
    answers = Answers(["f"])

    assert setup.service(answers).pull([]) == 0

    assert setup.file("app/.env").read_bytes() == b"A=remote\n"
    assert answers.prompts == ["[f] overwrite with Secret Manager  [k] keep local  [a] abort"]
    assert setup.err.getvalue() == (
        "  ! app/.env: your local copy differs from Secret Manager\n"
        "<<<<<<< local app/.env\nA=local\n=======\nA=remote\n>>>>>>> Secret Manager\n"
    )


def test_pull_keeps_the_local_file_on_k(setup: Setup) -> None:
    conflicted(setup)

    assert setup.service(Answers(["k"])).pull([]) == 0

    assert setup.file("app/.env").read_bytes() == b"A=local\n"
    assert setup.out.getvalue() == "  kept app/.env\n  ok services/worker/.env\n"


def test_pull_asks_again_after_an_unknown_answer(setup: Setup) -> None:
    conflicted(setup)
    answers = Answers(["x", "K"])

    assert setup.service(answers).pull([]) == 0
    assert len(answers.prompts) == 2


@pytest.mark.parametrize("reply", ["a", None], ids=["abort", "end-of-input"])
def test_pull_aborts_on_a_and_skips_the_remaining_files(setup: Setup, reply: str | None) -> None:
    conflicted(setup)

    assert setup.service(Answers([reply])).pull([]) == 1

    assert setup.file("app/.env").read_bytes() == b"A=local\n"
    assert not setup.file("services/worker/.env").exists()
    assert setup.err.getvalue().endswith("  x app/.env: kept; pull aborted\n")


# --- push -----------------------------------------------------------------------------------


def write_local(setup: Setup) -> None:
    setup.file("app").mkdir()
    setup.file("app/.env").write_bytes(b"A=1\n")
    setup.file("services/worker").mkdir(parents=True)
    setup.file("services/worker/.env").write_bytes(b"W=1\n")


def test_push_uploads_every_listed_file(setup: Setup) -> None:
    write_local(setup)

    assert setup.service().push([]) == 0

    assert setup.store.secrets == {APP: b"A=1\n", WORKER: b"W=1\n"}
    assert setup.out.getvalue() == "  ok app/.env\n  ok services/worker/.env\n"


def test_push_fails_clearly_on_a_missing_local_file_and_pushes_the_rest(setup: Setup) -> None:
    setup.file("services/worker").mkdir(parents=True)
    setup.file("services/worker/.env").write_bytes(b"W=1\n")

    assert setup.service().push([]) == 1

    assert setup.store.secrets == {WORKER: b"W=1\n"}
    assert setup.err.getvalue() == "  x app/.env: no local file to push\n"


def test_push_skips_a_file_already_up_to_date(setup: Setup) -> None:
    write_local(setup)
    setup.store.secrets.update({APP: b"A=1\n", WORKER: b"W=1\n"})

    assert setup.service().push([]) == 0

    assert setup.store.writes == []
    assert setup.out.getvalue() == (
        "  ok app/.env (already up to date)\n  ok services/worker/.env (already up to date)\n"
    )


def test_push_keeps_a_different_remote_version_when_nobody_can_answer(setup: Setup) -> None:
    write_local(setup)
    setup.store.secrets.update({APP: b"A=old\n", WORKER: b"W=1\n"})

    assert setup.service().push([]) == 1

    assert setup.store.secrets[APP] == b"A=old\n"
    assert setup.err.getvalue() == (
        "  x app/.env: Secret Manager has a different version and was kept"
        " (use --force to replace it)\n"
    )


def test_push_force_adds_a_new_version(setup: Setup) -> None:
    write_local(setup)
    setup.store.secrets.update({APP: b"A=old\n", WORKER: b"W=1\n"})

    assert setup.service().push([], force=True) == 0

    assert setup.store.secrets[APP] == b"A=1\n"
    assert setup.store.writes == [("add_version", *APP)]


def test_push_adds_a_version_when_the_secret_exists_but_is_unreadable(setup: Setup) -> None:
    write_local(setup)
    setup.store.secrets.update({APP: b"A=old\n", WORKER: b"W=1\n"})
    setup.store.unreadable.add(APP)

    assert setup.service().push(["app/.env"]) == 0
    assert setup.store.writes == [("add_version", *APP)]


def test_push_without_write_access_reports_it(setup: Setup) -> None:
    write_local(setup)
    setup.store.read_only.add(APP)

    assert setup.service().push(["app/.env"]) == 1
    assert setup.err.getvalue() == (
        "  x app/.env: no write access to kireku-shop-app-env in shop-gcp"
        " (ask an admin for access)\n"
    )


def test_push_on_p_replaces_the_remote_version(setup: Setup) -> None:
    write_local(setup)
    setup.store.secrets.update({APP: b"A=old\n", WORKER: b"W=1\n"})
    answers = Answers(["p"])

    assert setup.service(answers).push([]) == 0

    assert setup.store.secrets[APP] == b"A=1\n"
    assert answers.prompts == ["[p] push local  [s] skip  [a] abort"]


def test_push_on_s_skips_the_file(setup: Setup) -> None:
    write_local(setup)
    setup.store.secrets.update({APP: b"A=old\n", WORKER: b"W=1\n"})

    assert setup.service(Answers(["s"])).push([]) == 0

    assert setup.store.secrets[APP] == b"A=old\n"
    assert setup.out.getvalue().startswith("  skipped app/.env\n")


def test_push_on_a_aborts(setup: Setup) -> None:
    write_local(setup)
    setup.store.secrets.update({APP: b"A=old\n"})

    assert setup.service(Answers(["a"])).push([]) == 1

    assert setup.store.writes == []
    assert setup.err.getvalue().endswith("  x app/.env: not pushed; push aborted\n")


# --- checks before touching anything --------------------------------------------------------


def test_env_commands_need_gcloud(setup: Setup) -> None:
    setup.store.installed = False

    with pytest.raises(KirekuError, match=r"gcloud not found; install the Google Cloud CLI"):
        setup.service().pull([])


def test_env_commands_need_a_gcloud_login(setup: Setup) -> None:
    setup.store.account = None

    with pytest.raises(KirekuError, match=r"no gcloud account is logged in; run gcloud auth"):
        setup.service().push([])


def test_the_project_defaults_to_the_origin_repo_name(setup: Setup) -> None:
    setup.config(gcp_project=GCP, env=["app/.env"])
    setup.origin = "shop"
    setup.store.secrets[APP] = b"A=1\n"

    assert setup.service().pull([]) == 0


def test_without_project_or_origin_the_commands_fail(setup: Setup) -> None:
    setup.config(env=["app/.env"])

    with pytest.raises(KirekuError, match=r'no "project" in \.kireku\.json and no origin remote'):
        setup.service().pull([])


def test_a_project_name_cannot_hold_a_double_dash(setup: Setup) -> None:
    setup.config(project="my--shop", env=["app/.env"])

    with pytest.raises(KirekuError, match=r"project name 'my--shop' cannot contain '--'"):
        setup.service().pull([])


def test_two_paths_that_share_a_secret_are_refused(setup: Setup) -> None:
    setup.config(project="shop", gcp_project=GCP, env=["app/.env", "app.env"])

    with pytest.raises(
        KirekuError, match=r"would share the secret kireku-shop-app-env; rename one"
    ):
        setup.service().pull([])
