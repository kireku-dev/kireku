import io

from kireku.doctor import DoctorService
from kireku.gcloud import GcloudSecretStore
from tests.fakes import NOT_FOUND, FakeRunner, ok


def doctor(runner: FakeRunner) -> tuple[int, str]:
    out = io.StringIO()
    status = DoctorService(store=GcloudSecretStore(runner), out=out).run()
    return status, out.getvalue()


def test_doctor_passes_with_gcloud_and_a_login() -> None:
    runner = FakeRunner(lambda argv, data: ok(b"dev@example.com\n"))

    assert doctor(runner) == (
        0,
        "  ok    gcloud is installed\n  ok    gcloud has an active account\n",
    )


def test_doctor_reports_gcloud_missing() -> None:
    status, output = doctor(FakeRunner(lambda argv, data: NOT_FOUND))

    assert status == 1
    assert output == (
        "  FAIL  gcloud is installed: install the Google Cloud CLI:"
        " https://cloud.google.com/sdk/docs/install\n"
        "  FAIL  gcloud has an active account: run gcloud auth login\n"
    )


def test_doctor_reports_nobody_logged_in() -> None:
    status, output = doctor(FakeRunner(lambda argv, data: ok(b"")))

    assert status == 1
    assert output == (
        "  ok    gcloud is installed\n  FAIL  gcloud has an active account: run gcloud auth login\n"
    )
