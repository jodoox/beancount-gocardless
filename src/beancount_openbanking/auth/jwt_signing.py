"""RS256 JWT signing for Enable Banking API authentication."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt

logger = logging.getLogger(__name__)

# Enable Banking accepts at most 24 hours of JWT lifetime.
JWT_TTL_SECONDS = 3600
MAX_JWT_TTL_SECONDS = 86400


def build_jwt(
    application_id: str,
    private_key_path: str,
    ttl_seconds: int = JWT_TTL_SECONDS,
) -> str:
    """Build a signed JWT (kid=application_id, ``ttl_seconds`` default 1h).

    Raises ValueError if ``ttl_seconds`` exceeds the 24h API limit.
    """
    if ttl_seconds > MAX_JWT_TTL_SECONDS:
        raise ValueError(
            f"Enable Banking accepts maximum {MAX_JWT_TTL_SECONDS} seconds TTL, "
            f"got {ttl_seconds}"
        )

    private_key = Path(private_key_path).read_text(encoding="utf-8")
    now = datetime.now(timezone.utc)
    iat = int(now.timestamp())
    exp = int((now + timedelta(seconds=ttl_seconds)).timestamp())

    logger.debug("Building JWT: iat=%d, exp=%d, ttl=%d", iat, exp, ttl_seconds)

    return jwt.encode(
        {
            "iss": "enablebanking.com",
            "aud": "api.enablebanking.com",
            "iat": iat,
            "exp": exp,
        },
        private_key,
        algorithm="RS256",
        headers={"typ": "JWT", "alg": "RS256", "kid": application_id},
    )


def build_auth_headers(
    application_id: str,
    private_key_path: str,
) -> dict[str, str]:
    """Build Authorization/Accept/Content-Type headers for API requests."""
    token = build_jwt(application_id, private_key_path)
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
