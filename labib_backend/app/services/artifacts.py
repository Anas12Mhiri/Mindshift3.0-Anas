"""Read binary artifacts only from the project, with a trusted checksum."""
from hashlib import file_digest
from pathlib import Path

from app.config import BASE_DIR


def project_path(path: Path) -> Path:
    resolved = path.resolve()
    if not resolved.is_relative_to(BASE_DIR.parent):
        raise ValueError("Artifact path is outside the LABIB project")
    return resolved


def verified_path(path: Path, sha256: str) -> Path:
    resolved = project_path(path)
    with resolved.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != sha256:
            raise ValueError("Artifact hash differs from the project manifest")
    return resolved
