"""SecretStore on Google Secret Manager through the gcloud CLI.

Every call runs as the person's own gcloud login, so GCP IAM decides who can read or write;
kireku holds no credentials.
"""

from collections.abc import Sequence

from kireku.ports import CommandResult, CommandRunner

# Marks secrets kireku created, for anyone browsing Secret Manager.
MANAGED_LABEL = "managed-by=kireku-cli"


class GcloudSecretStore:
    def __init__(self, runner: CommandRunner, executable: str = "gcloud") -> None:
        self._runner = runner
        self._executable = executable

    def is_installed(self) -> bool:
        return self._run("--version").returncode == 0

    def active_account(self) -> str | None:
        result = self._run("auth", "list", "--filter=status:ACTIVE", "--format=value(account)")
        if result.returncode != 0:
            return None
        accounts = result.stdout.decode(errors="replace").split()
        return accounts[0] if accounts else None

    def read(self, project: str, secret: str) -> bytes | None:
        result = self._run(
            "secrets", "versions", "access", "latest", f"--secret={secret}", f"--project={project}"
        )
        return result.stdout if result.returncode == 0 else None

    def create(self, project: str, secret: str, data: bytes) -> bool:
        result = self._run(
            "secrets",
            "create",
            secret,
            f"--project={project}",
            "--replication-policy=automatic",
            f"--labels={MANAGED_LABEL}",
            "--data-file=-",
            data=data,
        )
        return result.returncode == 0

    def add_version(self, project: str, secret: str, data: bytes) -> bool:
        result = self._run(
            "secrets", "versions", "add", secret, f"--project={project}", "--data-file=-", data=data
        )
        return result.returncode == 0

    def _run(self, *arguments: str, data: bytes | None = None) -> CommandResult:
        argv: Sequence[str] = (self._executable, *arguments)
        return self._runner.run(argv, input=data)
