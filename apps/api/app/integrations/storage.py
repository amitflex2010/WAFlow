"""Where uploaded files are kept. This one writes to local disk; S3 replaces it at deployment (Sprint 12).

Keys are built by us from ids, never from anything a user typed.
"""

from pathlib import Path

from app.core.config import settings


def _path(key: str) -> Path:
    root = Path(settings.storage_dir).resolve()
    path = (root / key).resolve()
    if not path.is_relative_to(root):
        raise ValueError("a key must stay inside the store")
    return path


def save(key: str, data: bytes) -> None:
    path = _path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def read(key: str) -> bytes:
    """Raises FileNotFoundError."""
    return _path(key).read_bytes()


def delete(key: str) -> None:
    _path(key).unlink(missing_ok=True)
