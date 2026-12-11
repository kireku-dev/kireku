"""kireku doctor: checks that this machine is set up to use kireku."""

from collections.abc import Callable
from typing import TextIO

from kireku.ports import SecretStore

GCLOUD_INSTALL_URL = "https://cloud.google.com/sdk/docs/install"


class DoctorService:
    def __init__(self, *, store: SecretStore, out: TextIO) -> None:
        self._store = store
        self._out = out

    def run(self) -> int:
        """Prints one line per check, with the fix for each failure. 0 when all pass."""
        checks: list[tuple[str, str, Callable[[], bool]]] = [
            (
                "gcloud is installed",
                f"install the Google Cloud CLI: {GCLOUD_INSTALL_URL}",
                self._store.is_installed,
            ),
            (
                "gcloud has an active account",
                "run gcloud auth login",
                lambda: self._store.is_installed() and self._store.active_account() is not None,
            ),
        ]
        failures = 0
        for label, fix, passes in checks:
            if passes():
                self._out.write(f"  ok    {label}\n")
            else:
                self._out.write(f"  FAIL  {label}: {fix}\n")
                failures += 1
        return 1 if failures else 0
