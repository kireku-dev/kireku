from kireku.gcloud import GcloudSecretStore
from kireku.ports import SecretStore
from tests.fakes import NOT_FOUND, FakeRunner, failed, ok


def test_the_adapter_satisfies_the_port() -> None:
    store: SecretStore = GcloudSecretStore(FakeRunner())

    assert store is not None


def test_read_accesses_the_latest_version() -> None:
    runner = FakeRunner(lambda argv, data: ok(b"KEY=value\n"))

    assert GcloudSecretStore(runner).read("shop-gcp", "kireku-shop-env") == b"KEY=value\n"
    assert runner.calls == [
        (
            (
                "gcloud",
                "secrets",
                "versions",
                "access",
                "latest",
                "--secret=kireku-shop-env",
                "--project=shop-gcp",
            ),
            None,
        )
    ]


def test_read_of_a_missing_or_forbidden_secret_is_none() -> None:
    runner = FakeRunner(lambda argv, data: failed(b"NOT_FOUND"))

    assert GcloudSecretStore(runner).read("shop-gcp", "kireku-shop-env") is None


def test_create_labels_the_secret_and_sends_the_data_on_stdin() -> None:
    runner = FakeRunner()

    assert GcloudSecretStore(runner).create("shop-gcp", "kireku-shop-env", b"A=1\n")
    assert runner.calls == [
        (
            (
                "gcloud",
                "secrets",
                "create",
                "kireku-shop-env",
                "--project=shop-gcp",
                "--replication-policy=automatic",
                "--labels=managed-by=kireku-cli",
                "--data-file=-",
            ),
            b"A=1\n",
        )
    ]


def test_add_version_sends_the_data_on_stdin() -> None:
    runner = FakeRunner()

    assert GcloudSecretStore(runner).add_version("shop-gcp", "kireku-shop-env", b"A=2\n")
    assert runner.calls == [
        (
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
        )
    ]


def test_writes_report_a_refusal() -> None:
    store = GcloudSecretStore(FakeRunner(lambda argv, data: failed(b"PERMISSION_DENIED")))

    assert not store.create("p", "s", b"")
    assert not store.add_version("p", "s", b"")


def test_is_installed_asks_gcloud_for_its_version() -> None:
    runner = FakeRunner()

    assert GcloudSecretStore(runner, executable="/opt/sdk/bin/gcloud").is_installed()
    assert runner.calls == [(("/opt/sdk/bin/gcloud", "--version"), None)]


def test_is_installed_is_false_when_gcloud_is_missing() -> None:
    assert not GcloudSecretStore(FakeRunner(lambda argv, data: NOT_FOUND)).is_installed()


def test_active_account_is_the_first_active_one() -> None:
    runner = FakeRunner(lambda argv, data: ok(b"dev@example.com\nother@example.com\n"))

    assert GcloudSecretStore(runner).active_account() == "dev@example.com"
    assert runner.calls == [
        (
            ("gcloud", "auth", "list", "--filter=status:ACTIVE", "--format=value(account)"),
            None,
        )
    ]


def test_active_account_is_none_when_nobody_is_logged_in() -> None:
    assert GcloudSecretStore(FakeRunner(lambda argv, data: ok(b""))).active_account() is None
    assert GcloudSecretStore(FakeRunner(lambda argv, data: NOT_FOUND)).active_account() is None
