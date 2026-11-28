"""Bearer-token checks for /api/v1.

Configuration (environment):
  ANALYST_AUTH_ISSUER     the identity provider's issuer, e.g. https://<instance>.clerk.accounts.dev
  ANALYST_AUTH_JWKS_URL   optional; defaults to <issuer>/.well-known/jwks.json
  ANALYST_CORS_ORIGINS    comma-separated frontend origins; also the allowed `azp` values

With no issuer the API runs in single-user local mode: every caller is the owner "local".
With an issuer, every /api/v1 call except /health needs a valid RS256 session token, and the
token's `sub` becomes the project owner.
"""

import os
from dataclasses import dataclass

import jwt


LOCAL_OWNER = "local"


class Unauthorized(Exception):
    pass


def configured_origins():
    raw = os.environ.get("ANALYST_CORS_ORIGINS", "")
    return [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]


@dataclass
class TokenVerifier:
    issuer: str
    jwks_url: str | None = None
    jwk_set: dict | None = None  # tests pass keys directly instead of fetching them
    authorized_parties: tuple[str, ...] = ()
    leeway: int = 5

    def __post_init__(self):
        self.issuer = self.issuer.rstrip("/")
        if self.jwk_set is not None:
            self._keys = jwt.PyJWKSet.from_dict(self.jwk_set)
            self._client = None
        else:
            self._keys = None
            self._client = jwt.PyJWKClient(
                self.jwks_url or f"{self.issuer}/.well-known/jwks.json", cache_keys=True, lifespan=3600
            )

    def _key(self, token):
        try:
            kid = jwt.get_unverified_header(token).get("kid")
        except jwt.PyJWTError as exc:
            raise Unauthorized("Your session token is not valid. Sign in again.") from exc
        if self._client is not None:
            try:
                return self._client.get_signing_key_from_jwt(token).key
            except jwt.PyJWTError as exc:
                raise Unauthorized("Your session token is not valid. Sign in again.") from exc
        for key in self._keys.keys:
            if kid is None or key.key_id == kid:
                return key.key
        raise Unauthorized("Your session token is not valid. Sign in again.")

    def owner(self, authorization: str | None) -> str:
        if not authorization or not authorization.startswith("Bearer "):
            raise Unauthorized("Sign in to use BOBI.")
        token = authorization[len("Bearer ") :].strip()
        try:
            claims = jwt.decode(
                token,
                self._key(token),
                algorithms=["RS256"],
                issuer=self.issuer,
                leeway=self.leeway,
                options={"require": ["exp", "iat", "sub", "iss"], "verify_aud": False},
            )
        except jwt.ExpiredSignatureError as exc:
            raise Unauthorized("Your session has expired. Sign in again.") from exc
        except jwt.PyJWTError as exc:
            raise Unauthorized("Your session token is not valid. Sign in again.") from exc
        azp = claims.get("azp")
        if azp and self.authorized_parties and azp.rstrip("/") not in self.authorized_parties:
            raise Unauthorized("This session was issued for a different site.")
        sub = claims.get("sub")
        if not isinstance(sub, str) or not sub:
            raise Unauthorized("Your session token is not valid. Sign in again.")
        return sub


def verifier_from_env():
    issuer = os.environ.get("ANALYST_AUTH_ISSUER", "").strip()
    if not issuer:
        return None
    return TokenVerifier(
        issuer=issuer,
        jwks_url=os.environ.get("ANALYST_AUTH_JWKS_URL", "").strip() or None,
        authorized_parties=tuple(configured_origins()),
    )
