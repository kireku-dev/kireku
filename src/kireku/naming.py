"""Secret Manager names for a project's .env files."""

import hashlib
import re

# Secret Manager secret ids are at most 255 characters.
SECRET_ID_MAX_LENGTH = 255
HASH_LENGTH = 6
PREFIX = "kireku-"


def slug(path: str) -> str:
    """A path as Secret Manager accepts it: lowercase, with runs of anything else as one '-'."""
    return re.sub(r"[^a-z0-9]+", "-", path.lower()).strip("-")


def repo_secret_name(project: str, path: str) -> str:
    """kireku-<project>-<slug>: a project's secret in its own GCP project, marked by the prefix.

    There is no hash, so the env commands refuse two paths that slug alike instead.
    """
    max_slug_length = SECRET_ID_MAX_LENGTH - len(PREFIX) - len(project) - 1
    return f"{PREFIX}{project}-{slug(path)[:max_slug_length]}"


def shared_secret_name(project: str, path: str) -> str:
    """<project>--<slug>-<hash>: readable, unique per path, and limited to [a-z0-9-].

    Used in the shared GCP project; the hash keeps paths that slug alike (backend/.env,
    backend.env) apart.
    """
    digest = hashlib.sha256(path.encode()).hexdigest()[:HASH_LENGTH]
    max_slug_length = SECRET_ID_MAX_LENGTH - len(project) - 2 - 1 - HASH_LENGTH
    return f"{project}--{slug(path)[:max_slug_length]}-{digest}"
