"""
Authenticated encryption (AES-256-GCM) for HealthTag doctor biometric templates.

Keys are read exclusively from environment/settings outside the database.
Each ciphertext binds a random 96-bit nonce and Associated Authenticated Data (AAD)
tying the encrypted 512-d ArcFace template to its owning doctor_id and key version.
"""

import base64
import hashlib
import json
import os
import sys
from typing import Sequence

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings


NONCE_BYTES = 12


def _decode_key(raw: str | bytes, version: str) -> bytes:
    if isinstance(raw, bytes):
        key = raw
    else:
        raw_str = raw.strip()
        try:
            key = base64.urlsafe_b64decode(raw_str + "=" * (-len(raw_str) % 4))
            if len(key) != 32:
                key = base64.b64decode(raw_str)
        except Exception:
            key = bytes.fromhex(raw_str) if len(raw_str) == 64 else raw_str.encode("utf-8")

    if len(key) != 32:
        raise ValueError(f"Biometric encryption key '{version}' must decode to exactly 32 bytes (256-bit AES).")
    return key


def _get_key_ring() -> tuple[str, dict[str, bytes]]:
    """Return (active_version, {version: 32-byte key}) managed outside the database."""
    active_version = getattr(settings, "BIOMETRIC_KEY_VERSION", "v1") or "v1"
    configured = getattr(settings, "BIOMETRIC_ENCRYPTION_KEYS", None)
    ring: dict[str, bytes] = {}

    if isinstance(configured, dict):
        for ver, val in configured.items():
            if val:
                ring[str(ver)] = _decode_key(val, str(ver))

    primary_raw = getattr(settings, "BIOMETRIC_AES_KEY", "") or ""
    if primary_raw and active_version not in ring:
        ring[active_version] = _decode_key(primary_raw, active_version)

    if active_version not in ring:
        # shortcut: derive ephemeral dev/test AES-256 key when DEBUG/test omits BIOMETRIC_AES_KEY; require BIOMETRIC_AES_KEY in production
        if getattr(settings, "DEBUG", False) or "test" in sys.argv:
            ring[active_version] = hashlib.sha256(
                f"healthtag-biometric:{active_version}:{settings.SECRET_KEY}".encode("utf-8")
            ).digest()
        else:
            raise RuntimeError("BIOMETRIC_AES_KEY must be set in production environment variables.")

    return active_version, ring


def _build_aad(doctor_id: int, key_version: str, model_name: str) -> bytes:
    return f"healthtag:doctor:{int(doctor_id)}:ver:{key_version}:model:{model_name}".encode("utf-8")


def encrypt_embedding(
    vector: Sequence[float],
    *,
    doctor_id: int,
    key_version: str | None = None,
    model_name: str = "ArcFace",
) -> tuple[bytes, str]:
    """
    Encrypt a biometric vector using AES-256-GCM.
    Returns (nonce || ciphertext || 16B_tag, key_version).
    """
    active_ver, ring = _get_key_ring()
    ver = key_version or active_ver
    key = ring.get(ver)
    if key is None:
        raise ValueError(f"Unknown biometric key version: {ver}")

    payload = json.dumps([float(x) for x in vector], separators=(",", ":")).encode("utf-8")
    nonce = os.urandom(NONCE_BYTES)
    aad = _build_aad(doctor_id, ver, model_name)
    ciphertext = AESGCM(key).encrypt(nonce, payload, aad)
    return nonce + ciphertext, ver


def decrypt_embedding(
    blob: bytes | memoryview,
    *,
    doctor_id: int,
    key_version: str,
    model_name: str = "ArcFace",
) -> list[float]:
    """Decrypt and authenticate an AES-256-GCM biometric template bound to doctor_id."""
    raw = bytes(blob)
    if len(raw) < NONCE_BYTES + 16:
        raise ValueError("Corrupted or empty biometric template.")

    _, ring = _get_key_ring()
    key = ring.get(key_version)
    if key is None:
        raise ValueError(f"Missing biometric key for version '{key_version}'.")

    nonce = raw[:NONCE_BYTES]
    ciphertext = raw[NONCE_BYTES:]
    aad = _build_aad(doctor_id, key_version, model_name)
    try:
        plaintext = AESGCM(key).decrypt(nonce, ciphertext, aad)
    except Exception as exc:
        raise ValueError("Biometric template authentication tag verification failed.") from exc

    parsed = json.loads(plaintext.decode("utf-8"))
    if not isinstance(parsed, list) or not parsed:
        raise ValueError("Decoded biometric template payload is invalid.")
    return [float(x) for x in parsed]
