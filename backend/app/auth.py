from __future__ import annotations

import base64
import json
from typing import Callable

from fastapi import Depends, Header, HTTPException, status

from app.models import UserContext


def _decode_jwt_payload(token: str) -> dict:
    parts = token.split(".")
    if len(parts) != 3:
        return {}

    payload = parts[1]
    padding = "=" * (-len(payload) % 4)
    try:
        decoded = base64.urlsafe_b64decode(payload + padding)
        return json.loads(decoded.decode("utf-8"))
    except Exception:
        return {}


def resolve_user(
    authorization: str | None = Header(default=None),
    x_user_id: str | None = Header(default=None),
    x_role: str | None = Header(default=None),
) -> UserContext:
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
        if token.startswith("dev:"):
            _, user_id, role = token.split(":", 2)
            return UserContext(user_id=user_id, role=role, display_name=user_id)

        claims = _decode_jwt_payload(token)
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
