from typing import Callable, Optional
import jwt
from fastapi import Depends, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.exceptions import AppException
from app.core.security import decode_access_token, verify_csrf_token
from app.models.auth import Role, User
from app.models.customer import Customer

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    token: Optional[str] = None
    used_cookie = False
    if credentials and credentials.credentials:
        token = credentials.credentials
    elif request.cookies.get("fraudlens_access_token"):
        token = request.cookies.get("fraudlens_access_token")
        used_cookie = True

    if not token:
        raise AppException(status.HTTP_401_UNAUTHORIZED, "Authentication required", "UNAUTHORIZED")

    if used_cookie and request.method in ("POST", "PUT", "PATCH", "DELETE"):
        csrf_header = request.headers.get("X-CSRF-Token")
        csrf_cookie = request.cookies.get("fraudlens_csrf_token")
        if not csrf_header or not csrf_cookie or csrf_header != csrf_cookie:
            raise AppException(status.HTTP_403_FORBIDDEN, "CSRF validation failed", "CSRF_FAILED")
        try:
            payload_preview = decode_access_token(token)
            if not verify_csrf_token(csrf_header, payload_preview["sub"]):
                raise AppException(status.HTTP_403_FORBIDDEN, "Invalid CSRF token", "CSRF_FAILED")
        except jwt.PyJWTError:
            raise AppException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired session", "INVALID_TOKEN")

    try:
        payload = decode_access_token(token)
    except jwt.ExpiredSignatureError:
        raise AppException(status.HTTP_401_UNAUTHORIZED, "Session expired", "TOKEN_EXPIRED")
    except jwt.PyJWTError:
        raise AppException(status.HTTP_401_UNAUTHORIZED, "Invalid access token", "INVALID_TOKEN")

    user_id = payload.get("sub")
    user = (
        db.query(User)
        .options(joinedload(User.role).joinedload(Role.role_permissions))
        .filter(User.id == user_id)
        .first()
    )
    if not user:
        raise AppException(status.HTTP_401_UNAUTHORIZED, "User not found", "UNAUTHORIZED")
    if not user.is_active:
        raise AppException(status.HTTP_403_FORBIDDEN, "User account is deactivated", "ACCOUNT_INACTIVE")
    return user


def require_roles(*allowed_roles: str) -> Callable:
    def _dep(current_user: User = Depends(get_current_user)) -> User:
        role_name = current_user.role.name if current_user.role else ""
        if role_name not in allowed_roles:
            raise AppException(
                status.HTTP_403_FORBIDDEN,
                f"Access denied. Required role: {', '.join(allowed_roles)}",
                "FORBIDDEN",
            )
        return current_user

    return _dep


def get_customer_for_user(db: Session, user: User) -> Optional[Customer]:
    if user.role and user.role.name == "customer":
        return db.query(Customer).filter(Customer.user_id == user.id).first()
    return None
