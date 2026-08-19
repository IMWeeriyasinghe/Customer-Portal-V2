"""
Secure opaque-key handling for View-As sessions (UAT Round 3 §6). The raw
key is returned to the browser exactly once, on start, and is never
persisted or logged anywhere - only its SHA-256 hash is stored
(ViewAsSession.session_key_hash) and compared. The raw key already has
256 bits of entropy from secrets.token_urlsafe(32), so a plain hash (no
salt/pepper) is sufficient as a lookup key - this is an opaque bearer
token, not a low-entropy user-chosen secret.
"""
import hashlib
import hmac
import secrets


def generate_session_key() -> str:
    return secrets.token_urlsafe(32)


def hash_session_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def session_key_matches(raw_key: str, stored_hash: str) -> bool:
    return hmac.compare_digest(hash_session_key(raw_key), stored_hash)


__all__ = ["generate_session_key", "hash_session_key", "session_key_matches"]
