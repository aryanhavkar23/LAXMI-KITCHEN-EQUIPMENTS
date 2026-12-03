"""Lightweight Double-Submit Cookie CSRF protection for HTML forms."""

import hmac
import secrets
from typing import Optional

from fastapi import Request, Response

CSRF_COOKIE_NAME = "laxmi_csrf"


def get_or_create_csrf_token(request: Request) -> str:
    """Return the existing CSRF token from cookie or generate a new one."""
    existing = request.cookies.get(CSRF_COOKIE_NAME)
    if existing:
        return existing
    return secrets.token_urlsafe(32)


def set_csrf_cookie(response: Response, token: str) -> None:
    """Attach the CSRF cookie to an HTTP response."""
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        path="/",
    )


def verify_csrf_token(request: Request, submitted_token: Optional[str]) -> bool:
    """Verify submitted form CSRF token matches the CSRF cookie."""
    cookie_token = request.cookies.get(CSRF_COOKIE_NAME)
    if not cookie_token or not submitted_token:
        return False
    return hmac.compare_digest(cookie_token, submitted_token)
