"""
Short-lived, scoped pending token for the face-auth second step.

Design:
- Uses Django's signing framework (HMAC-SHA256 with SECRET_KEY).
- Payload: { user_id, scope='face_verify' }.
- TTL: FACE_PENDING_TOKEN_TTL_MINUTES (default 5 minutes).
- Only the face-verify endpoint accepts this token; all other endpoints reject it.
"""

import logging
from django.conf import settings
from django.core.signing import TimestampSigner, BadSignature, SignatureExpired

logger = logging.getLogger('api')

SCOPE = 'face_verify'
_signer = None


def _get_signer() -> TimestampSigner:
    global _signer
    if _signer is None:
        _signer = TimestampSigner(salt='nfc_medical_face_pending')
    return _signer


def generate_pending_token(user_id: int) -> str:
    """Generate a signed, time-limited pending token for face verification."""
    signer = _get_signer()
    value = f'{SCOPE}:{user_id}'
    return signer.sign(value)


def validate_pending_token(token: str) -> int:
    """
    Validate a pending token and return the user_id.

    Raises ValueError on any failure (expired, tampered, wrong scope).
    """
    signer = _get_signer()
    ttl = getattr(settings, 'FACE_PENDING_TOKEN_TTL_MINUTES', 5) * 60  # seconds
    try:
        value = signer.unsign(token, max_age=ttl)
    except SignatureExpired:
        raise ValueError('Pending token expired. Please log in again.')
    except BadSignature:
        raise ValueError('Invalid or tampered pending token.')

    parts = value.split(':', 1)
    if len(parts) != 2 or parts[0] != SCOPE:
        raise ValueError('Pending token has wrong scope.')

    return int(parts[1])
