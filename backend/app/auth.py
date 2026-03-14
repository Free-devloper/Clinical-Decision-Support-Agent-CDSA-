from __future__ import annotations

from functools import lru_cache
from typing import Callable

import jwt
from fastapi import Depends, Header, HTTPException, status

from app.config import Settings, get_settings
from app.models import UserContext


class CognitoTokenVerifier:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.issuer = settings.cognito_issuer or self._build_issuer()
        self.jwks_url = settings.cognito_jwks_url or (
            f"{self.issuer}/.well-known/jwks.json" if self.issuer else None
        )
        self.app_client_id = settings.cognito_app_client_id

    def _build_issuer(self) -> str | None:
        if self.settings.cognito_region and self.settings.cognito_user_pool_id:
            return (
                f"https://cognito-idp.{self.settings.cognito_region}.amazonaws.com/"
                f"{self.settings.cognito_user_pool_id}"
            )
        return None

    @lru_cache(maxsize=1)
    def _jwks_client(self) -> jwt.PyJWKClient:
        if not self.jwks_url:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Cognito JWKS URL is not configured.",
            )
        return jwt.PyJWKClient(self.jwks_url)

    def verify(self, token: str) -> dict:
        if not self.issuer:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Cognito issuer configuration is incomplete.",
            )

        unverified = jwt.decode_complete(token, options={"verify_signature": False})
        header = unverified.get("header", {})
        if header.get("alg") != "RS256":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Unsupported JWT signing algorithm.",
            )

        hinted_claims = unverified.get("payload", {})
        token_use = hinted_claims.get("token_use")
        decode_options = {"require": ["exp", "iat", "iss", "token_use"]}
        decode_kwargs: dict[str, object] = {
            "algorithms": ["RS256"],
            "issuer": self.issuer,
            "options": decode_options,
        }

        if token_use == "id":
            if self.app_client_id:
                decode_kwargs["audience"] = self.app_client_id
            else:
                decode_options["verify_aud"] = False
        else:
            decode_options["verify_aud"] = False

        signing_key = self._jwks_client().get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            signing_key.key,
            **decode_kwargs,
        )
        token_use = claims.get("token_use")
        if token_use not in {"access", "id"}:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Unsupported Cognito token type.",
            )

        if self.app_client_id:
            if token_use == "id" and claims.get("aud") != self.app_client_id:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Token audience does not match the configured app client.",
                )
            if token_use == "access" and claims.get("client_id") != self.app_client_id:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Access token client_id does not match the configured app client.",
                )
        return claims


@lru_cache(maxsize=1)
def get_cognito_verifier() -> CognitoTokenVerifier:
    return CognitoTokenVerifier(get_settings())


def resolve_user(
    authorization: str | None = Header(default=None),
    x_user_id: str | None = Header(default=None),
    x_role: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
    verifier: CognitoTokenVerifier = Depends(get_cognito_verifier),
) -> UserContext:
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
        if token.startswith("dev:"):
            if not settings.allow_dev_tokens:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Dev tokens are disabled in this environment.",
                )
            _, user_id, role = token.split(":", 2)
            return UserContext(user_id=user_id, role=role, display_name=user_id)

        claims = verifier.verify(token)
        user_id = claims.get("sub") or claims.get("username")
        groups = claims.get("cognito:groups") or []
        role = claims.get("role") or (groups[0] if groups else "clinician")
        if user_id:
            return UserContext(user_id=user_id, role=role, display_name=claims.get("name"))

    if x_user_id and x_role:
        return UserContext(user_id=x_user_id, role=x_role, display_name=x_user_id)

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required. Use a Cognito JWT or dev token.",
    )


def require_role(*allowed_roles: str) -> Callable[[UserContext], UserContext]:
    def dependency(user: UserContext = Depends(resolve_user)) -> UserContext:
        if user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role}' cannot perform this action.",
            )
        return user

    return dependency
