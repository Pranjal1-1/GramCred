"""Safe local document blob storage adapter.

Stores attachments under a dedicated root directory with strict key validation,
path-traversal rejection, bounded size limits, and atomic temp-file writes.

NOTE: Stage 5 stores integrity-checked plaintext blobs (``encrypted=False``)
until envelope vault encryption is implemented and tested.
"""

from __future__ import annotations

import os
import re
import tempfile
from typing import TYPE_CHECKING

from gramcred.domain.ports.enterprise import DocumentBlobStore

if TYPE_CHECKING:
    from pathlib import Path

_STORAGE_KEY_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
DEFAULT_MAX_BLOB_BYTES = 25 * 1024 * 1024  # 25 MiB


class LocalDocumentBlobStore(DocumentBlobStore):
    """Stores document bytes safely inside ``root_dir``."""

    def __init__(
        self,
        root_dir: Path,
        *,
        max_bytes: int = DEFAULT_MAX_BLOB_BYTES,
    ) -> None:
        self._root_dir = root_dir.resolve()
        self._root_dir.mkdir(parents=True, exist_ok=True)
        self._max_bytes = max_bytes

    def _resolve_key(self, storage_key: str) -> Path:
        if not _STORAGE_KEY_PATTERN.fullmatch(storage_key) or ".." in storage_key:
            raise ValueError(f"Invalid storage key: {storage_key!r}")
        candidate = (self._root_dir / f"{storage_key}.bin").resolve()
        if not candidate.is_relative_to(self._root_dir):
            raise ValueError(f"Storage key escapes vault root: {storage_key!r}")
        return candidate

    def save_blob(self, storage_key: str, content: bytes) -> int:
        if len(content) > self._max_bytes:
            raise ValueError(
                f"Document exceeds maximum allowed size ({len(content)} > {self._max_bytes} bytes)"
            )
        target = self._resolve_key(storage_key)
        self._root_dir.mkdir(parents=True, exist_ok=True)

        fd, tmp_name = tempfile.mkstemp(dir=str(self._root_dir), suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, target)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise
        return len(content)

    def read_blob(self, storage_key: str) -> bytes:
        target = self._resolve_key(storage_key)
        if not target.is_file():
            raise FileNotFoundError(f"Document blob not found: {storage_key}")
        return target.read_bytes()

    def delete_blob(self, storage_key: str) -> bool:
        target = self._resolve_key(storage_key)
        if not target.is_file():
            return False
        target.unlink()
        return True
