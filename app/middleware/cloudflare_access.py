"""Cloudflare Access verification for the dashboard.

Cloudflare Access controls who can open the dashboard. Requests that come
through Cloudflare carry a signed JWT in the `Cf-Access-Jwt-Assertion`
header. The app hostname on fly.dev does not go through Cloudflare, so this
middleware verifies the JWT on each dashboard request. A request without a
valid JWT gets a 403 response.

Protected paths:
    /dashboard and all paths below it (static dashboard files)
    /api/dashboard and all paths below it (dashboard API)

Other paths (for example /webhook and /health) are not affected.

Behavior when the settings are not configured:
    - development: requests are allowed, and a warning is logged once.
    - staging and production: requests are rejected (fail closed).

Reference:
    https://developers.cloudflare.com/cloudflare-one/identity/authorization-cookie/validating-json/
"""

from typing import Optional

import jwt
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.config import get_settings
from app.logging_config import get_logger

logger = get_logger(__name__)

JWT_HEADER = b"cf-access-jwt-assertion"
PROTECTED_PREFIXES = ("/dashboard", "/api/dashboard")


def is_protected_path(path: str) -> bool:
    """Return True if the path is part of the dashboard.

    The check is wide on purpose: any path that starts with a protected
    prefix (also '/dashboardx') is protected. Repeated leading slashes
    are collapsed first.

    Args:
        path: Request path

    Returns:
        True if the path needs a valid Cloudflare Access JWT
    """
    normalized = "/" + path.lstrip("/")
    return normalized.startswith(PROTECTED_PREFIXES)


class CloudflareAccessVerifier:
    """Verifies Cloudflare Access JWTs against the team's public keys."""

    def __init__(self, team_domain: str, audience: str):
        """Create a verifier.

        Args:
            team_domain: Team domain, for example 'myteam.cloudflareaccess.com'
            audience: AUD tag of the Access application
        """
        self.issuer = f"https://{team_domain}"
        self.audience = audience
        # PyJWKClient keeps the signing keys in a cache and fetches them
        # again when a token has an unknown key ID.
        self._jwks_client = jwt.PyJWKClient(
            f"{self.issuer}/cdn-cgi/access/certs",
            cache_keys=True,
            lifespan=3600,
        )

    def verify(self, token: str) -> dict:
        """Verify a token and return its claims.

        Args:
            token: Value of the Cf-Access-Jwt-Assertion header

        Returns:
            Decoded JWT claims

        Raises:
            jwt.PyJWTError: If the token is not valid
        """
        signing_key = self._jwks_client.get_signing_key_from_jwt(token)
        return jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=self.audience,
            issuer=self.issuer,
            options={"require": ["exp", "iat", "aud", "iss"]},
        )


class CloudflareAccessMiddleware:
    """ASGI middleware that requires a valid Cloudflare Access JWT on dashboard paths."""

    def __init__(self, app: ASGIApp, verifier: Optional[CloudflareAccessVerifier] = None):
        """Create the middleware.

        Args:
            app: The wrapped ASGI application
            verifier: Optional verifier (tests use this). If not given, a
                verifier is made from settings on the first protected request.
        """
        self.app = app
        self._verifier = verifier
        self._warned_unconfigured = False

    def _get_verifier(self) -> Optional[CloudflareAccessVerifier]:
        if self._verifier is None:
            settings = get_settings()
            if settings.cf_access_configured:
                self._verifier = CloudflareAccessVerifier(
                    settings.cf_access_team_domain, settings.cf_access_aud
                )
        return self._verifier

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not is_protected_path(scope.get("path", "")):
            await self.app(scope, receive, send)
            return

        verifier = self._get_verifier()
        if verifier is None:
            if get_settings().is_development:
                if not self._warned_unconfigured:
                    logger.warning(
                        "Cloudflare Access is not configured; dashboard is open "
                        "(allowed in development only)"
                    )
                    self._warned_unconfigured = True
                await self.app(scope, receive, send)
                return
            logger.error(
                "Cloudflare Access is not configured; dashboard request rejected. "
                "Set CF_ACCESS_TEAM_DOMAIN and CF_ACCESS_AUD."
            )
            await self._forbidden(scope, receive, send)
            return

        token = self._get_token(scope)
        if not token:
            logger.warning(f"Dashboard request without Access JWT: {scope.get('path')}")
            await self._forbidden(scope, receive, send)
            return

        try:
            # Key fetching uses blocking network I/O, so run it in a thread.
            claims = await run_in_threadpool(verifier.verify, token)
        except jwt.PyJWTError as exc:
            logger.warning(f"Dashboard request with invalid Access JWT: {type(exc).__name__}")
            await self._forbidden(scope, receive, send)
            return

        scope.setdefault("state", {})["cf_access_email"] = claims.get("email")
        await self.app(scope, receive, send)

    @staticmethod
    def _get_token(scope: Scope) -> Optional[str]:
        for name, value in scope.get("headers", []):
            if name == JWT_HEADER:
                return value.decode("latin-1").strip() or None
        return None

    @staticmethod
    async def _forbidden(scope: Scope, receive: Receive, send: Send) -> None:
        response = JSONResponse({"detail": "Forbidden"}, status_code=403)
        await response(scope, receive, send)
