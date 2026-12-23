"""Authenticated chunked AEAD container format (``GCENC001``).

Provides tamper-, reordering-, and truncation-resistant encryption for local
SQLite databases (``gramcred.db.enc``) and encrypted backups (``*.gcbackup``)
using vetted ``cryptography`` AES-256-GCM.
"""

from __future__ import annotations

import hashlib
import json
import os
import struct
import tempfile
from typing import TYPE_CHECKING

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from gramcred.domain.value_objects import utc_now_iso
from gramcred.infrastructure.security.encryption import EncryptionError

if TYPE_CHECKING:
    from pathlib import Path

    from gramcred.infrastructure.security.key_manager import KeyManager, KeyPurpose

CONTAINER_MAGIC = b"GCENC001"
_CONTAINER_VERSION = 1
_NONCE_BYTES = 12
_DEFAULT_CHUNK_SIZE = 1024 * 1024  # 1 MiB


def _chunk_aad(header_sha256: bytes, chunk_index: int, is_final: bool) -> bytes:
    """Bind each chunk to the container header, index, and EOF sentinel flag."""
    return header_sha256 + struct.pack(">IB", chunk_index, 1 if is_final else 0)


def encrypt_container_bytes(
    plaintext: bytes,
    *,
    key_manager: KeyManager,
    purpose: KeyPurpose,
    chunk_size: int = _DEFAULT_CHUNK_SIZE,
    key_id: str | None = None,
) -> bytes:
    """Encrypt raw bytes into a ``GCENC001`` authenticated container."""
    resolved_kid, subkey = key_manager.get_subkey(purpose, key_id=key_id)
    aead = AESGCM(subkey)

    header = {
        "v": _CONTAINER_VERSION,
        "alg": "AES-256-GCM",
        "kid": resolved_kid,
        "purpose": purpose,
        "chunk_size": chunk_size,
        "created_at": utc_now_iso(),
    }
    header_bytes = json.dumps(header, sort_keys=True, separators=(",", ":")).encode("utf-8")
    header_sha256 = hashlib.sha256(header_bytes).digest()

    parts: list[bytes] = [CONTAINER_MAGIC, struct.pack(">I", len(header_bytes)), header_bytes]

    # Always emit at least one final chunk so truncation and empty payloads are authenticated.
    total = len(plaintext)
    chunk_index = 0
    offset = 0
    while True:
        chunk = plaintext[offset : offset + chunk_size]
        offset += len(chunk)
        is_final = offset >= total
        nonce = os.urandom(_NONCE_BYTES)
        aad = _chunk_aad(header_sha256, chunk_index, is_final)
        ct = aead.encrypt(nonce, chunk, aad)
        frame = nonce + ct
        parts.append(struct.pack(">I", len(frame)))
        parts.append(frame)
        if is_final:
            break
        chunk_index += 1

    return b"".join(parts)


def decrypt_container_bytes(
    container_bytes: bytes,
    *,
    key_manager: KeyManager,
    expected_purpose: KeyPurpose,
) -> tuple[str, bytes]:
    """Authenticate and decrypt a ``GCENC001`` container, returning ``(key_id, plaintext)``."""
    pos = 0
    total_len = len(container_bytes)
    if total_len < len(CONTAINER_MAGIC) + 4:
        raise EncryptionError("Encrypted container is truncated or corrupt")

    if container_bytes[: len(CONTAINER_MAGIC)] != CONTAINER_MAGIC:
        raise EncryptionError("Invalid encrypted container magic header")
    pos += len(CONTAINER_MAGIC)

    (header_len,) = struct.unpack(">I", container_bytes[pos : pos + 4])
    pos += 4
    if header_len <= 0 or pos + header_len > total_len:
        raise EncryptionError("Encrypted container header is truncated or corrupt")

    header_bytes = container_bytes[pos : pos + header_len]
    pos += header_len
    header_sha256 = hashlib.sha256(header_bytes).digest()

    try:
        header = json.loads(header_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise EncryptionError("Encrypted container header JSON is invalid") from exc

    if header.get("v") != _CONTAINER_VERSION or header.get("alg") != "AES-256-GCM":
        raise EncryptionError("Unsupported encrypted container format")
    if header.get("purpose") != expected_purpose:
        raise EncryptionError(
            f"Container purpose mismatch: expected {expected_purpose!r}, "
            f"got {header.get('purpose')!r}"
        )

    key_id = str(header["kid"])
    _, subkey = key_manager.get_subkey(expected_purpose, key_id=key_id)
    aead = AESGCM(subkey)

    out_chunks: list[bytes] = []
    chunk_index = 0
    saw_final = False

    while pos < total_len:
        if pos + 4 > total_len:
            raise EncryptionError("Encrypted container chunk length is truncated")
        (frame_len,) = struct.unpack(">I", container_bytes[pos : pos + 4])
        pos += 4
        if frame_len < _NONCE_BYTES + 16 or pos + frame_len > total_len:
            raise EncryptionError("Encrypted container chunk payload is truncated")

        frame = container_bytes[pos : pos + frame_len]
        pos += frame_len
        nonce = frame[:_NONCE_BYTES]
        ct = frame[_NONCE_BYTES:]

        # Try final flag only if this chunk reaches exact EOF; otherwise non-final.
        is_final = pos == total_len
        aad = _chunk_aad(header_sha256, chunk_index, is_final)
        try:
            plaintext_chunk = aead.decrypt(nonce, ct, aad)
        except InvalidTag as exc:
            raise EncryptionError(
                f"Encrypted container failed authentication at chunk {chunk_index}"
            ) from exc

        out_chunks.append(plaintext_chunk)
        if is_final:
            saw_final = True
            break
        chunk_index += 1

    if not saw_final or pos != total_len:
        raise EncryptionError("Encrypted container is truncated (missing final authenticated chunk)")

    return key_id, b"".join(out_chunks)


def read_container_key_id(file_path: Path) -> str:
    """Read the ``kid`` metadata from a container header without decrypting payloads."""
    raw = file_path.read_bytes()
    if len(raw) < len(CONTAINER_MAGIC) + 4 or raw[: len(CONTAINER_MAGIC)] != CONTAINER_MAGIC:
        raise EncryptionError("Invalid encrypted container magic header")
    (header_len,) = struct.unpack(">I", raw[len(CONTAINER_MAGIC) : len(CONTAINER_MAGIC) + 4])
    start = len(CONTAINER_MAGIC) + 4
    header = json.loads(raw[start : start + header_len].decode("utf-8"))
    return str(header["kid"])


def write_container_file_atomic(target_path: Path, container_bytes: bytes) -> None:
    """Atomically write an encrypted container file with fsync."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(target_path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(container_bytes)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, target_path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
