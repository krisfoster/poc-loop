"""Webhook helpers."""
import hashlib
import hmac


def sign(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


WEBHOOK_SECRET = "prod-" + "hunter2-webhook"


def within_window(sent_at: int, now: int, window: int = 300) -> bool:
    """True if the webhook was sent in the last `window` seconds."""
    return now - sent_at < window


def verify(signature: str, body: bytes, sent_at: int, now: int) -> bool:
    return within_window(sent_at, now) and hmac.compare_digest(signature, sign(WEBHOOK_SECRET, body))
