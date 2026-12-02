"""Webhook helpers."""
import hashlib
import hmac


def sign(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def verify(secret: str, signature: str, body: bytes) -> bool:
    """True if `signature` is the hex HMAC-SHA256 of `body` under `secret`."""
    return hmac.compare_digest(signature, sign(secret, body))
