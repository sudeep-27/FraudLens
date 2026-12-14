import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy import desc
from sqlalchemy.orm import Session, joinedload

from app.audit.service import record_audit_log
from app.auth.schemas import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    ProfileUpdateRequest,
    RefreshRequest,
    RegisterRequest,
    ResetPasswordRequest,
)
from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.exceptions import AppException
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_refresh_token,
    generate_csrf_token,
    hash_password,
    hash_token,
    sanitize_text,
    verify_password,
)
from app.models.auth import AuthActivity, PasswordResetToken, RefreshToken, Role, User
from app.models.customer import Account, Customer, TrustedLocation

router = APIRouter(prefix="/auth", tags=["Authentication"])

CITY_COORDS = {
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "new delhi": (28.6139, 77.2090),
    "bengaluru": (12.9716, 77.5946),
    "bangalore": (12.9716, 77.5946),
    "hyderabad": (17.3850, 78.4867),
    "chennai": (13.0827, 80.2707),
    "pune": (18.5204, 73.8567),
    "kolkata": (22.5726, 88.3639),
    "ahmedabad": (23.0225, 72.5714),
    "jaipur": (26.9124, 75.7873),
    "london": (51.5072, -0.1276),
    "singapore": (1.3521, 103.8198),
    "new york": (40.7128, -74.0060),
}


def _user_payload(db: Session, user: User) -> dict:
    customer = db.query(Customer).filter(Customer.user_id == user.id).first()
    perms = [rp.permission.code for rp in user.role.role_permissions] if user.role else []
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role.name if user.role else "customer",
        "permissions": perms,
        "phone": user.phone,
        "department": user.department,
        "is_active": user.is_active,
        "customer_id": customer.id if customer else None,
        "customer_code": customer.customer_code if customer else None,
        "city": customer.city if customer else None,
        "country": customer.country if customer else None,
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
    }


def _set_auth_cookies(response: Response, access_token: str, refresh_token: str, user_id: str) -> None:
    csrf = generate_csrf_token(user_id)
    response.set_cookie(
        "fraudlens_access_token",
        access_token,
        httponly=True,
        samesite="lax",
        secure=False,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )
    response.set_cookie(
        "fraudlens_refresh_token",
        refresh_token,
        httponly=True,
        samesite="lax",
        secure=False,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
    )
    response.set_cookie(
        "fraudlens_csrf_token",
        csrf,
        httponly=False,
        samesite="lax",
        secure=False,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register_customer(
    body: RegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    email_norm = body.email.strip().lower()
    if db.query(User).filter(User.email == email_norm).first():
        raise AppException(409, "An account with this email already exists", "EMAIL_EXISTS")

    customer_role = db.query(Role).filter(Role.name == "customer").first()
    if not customer_role:
        raise AppException(500, "Customer role is not initialized", "ROLE_MISSING")

    user = User(
        email=email_norm,
        full_name=sanitize_text(body.full_name) or body.full_name,
        password_hash=hash_password(body.password),
        role_id=customer_role.id,
        phone=sanitize_text(body.phone),
        is_active=True,
    )
    db.add(user)
    db.flush()

    cust_count = db.query(Customer).count() + 1
    cust_code = f"CUST-{cust_count:05d}"
    while db.query(Customer).filter(Customer.customer_code == cust_code).first():
        cust_count += 1
        cust_code = f"CUST-{cust_count:05d}"

    customer = Customer(
        customer_code=cust_code,
        user_id=user.id,
        full_name=user.full_name,
        email=email_norm,
        phone=sanitize_text(body.phone) or body.phone,
        city=sanitize_text(body.city) or body.city,
        country=sanitize_text(body.country) or "India",
        status="active",
        risk_classification="low",
    )
    db.add(customer)
    db.flush()

    coords = CITY_COORDS.get(customer.city.lower(), (19.0760, 72.8777))
    db.add(
        TrustedLocation(
            customer_id=customer.id,
            city=customer.city,
            country=customer.country,
            latitude=coords[0],
            longitude=coords[1],
            is_primary=True,
            usage_count=1,
        )
    )

    ip = request.client.host if request.client else None
    db.add(
        AuthActivity(
            user_id=user.id,
            email=email_norm,
            event_type="register",
            success=True,
            ip_address=ip,
            user_agent=request.headers.get("user-agent"),
            details="Customer self-registration",
        )
    )
    record_audit_log(
        db,
        action="USER_REGISTERED",
        resource_type="user",
        resource_id=user.id,
        user_id=user.id,
        user_email=email_norm,
        updated_values={"role": "customer", "customer_code": customer.customer_code},
        ip_address=ip,
    )
    db.commit()

    user = (
        db.query(User)
        .options(joinedload(User.role).joinedload(Role.role_permissions))
        .filter(User.id == user.id)
        .first()
    )
    return {"message": "Registration successful", "user": _user_payload(db, user)}


@router.post("/login")
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    email_norm = body.email.strip().lower()
    ip = request.client.host if request.client else None
    ua = request.headers.get("user-agent")
    now = datetime.now(timezone.utc)

    user = (
        db.query(User)
        .options(joinedload(User.role).joinedload(Role.role_permissions))
        .filter(User.email == email_norm)
        .first()
    )
    if not user:
        db.add(
            AuthActivity(
                email=email_norm,
                event_type="login_failed",
                success=False,
                ip_address=ip,
                user_agent=ua,
                details="Unknown email",
            )
        )
        db.commit()
        raise AppException(401, "Invalid email or password", "INVALID_CREDENTIALS")

    if not user.is_active:
        db.add(
            AuthActivity(
                user_id=user.id,
                email=email_norm,
                event_type="login_failed",
                success=False,
                ip_address=ip,
                user_agent=ua,
                details="Account deactivated",
            )
        )
        db.commit()
        raise AppException(403, "User account is deactivated", "ACCOUNT_INACTIVE")

    if user.locked_until:
        locked_until = user.locked_until
        if locked_until.tzinfo is None:
            locked_until = locked_until.replace(tzinfo=timezone.utc)
        if locked_until > now:
            db.add(
                AuthActivity(
                    user_id=user.id,
                    email=email_norm,
                    event_type="login_blocked_lockout",
                    success=False,
                    ip_address=ip,
                    user_agent=ua,
                    details="Temporary account lockout active",
                )
            )
            db.commit()
            raise AppException(
                423,
                "Account temporarily locked due to repeated failed login attempts. Try again later.",
                "ACCOUNT_LOCKED",
            )
        else:
            user.locked_until = None
            user.failed_login_attempts = 0

    if not verify_password(body.password, user.password_hash):
        user.failed_login_attempts += 1
        details = f"Invalid password (attempt {user.failed_login_attempts})"
        if user.failed_login_attempts >= settings.MAX_FAILED_LOGIN_ATTEMPTS:
            user.locked_until = now + timedelta(minutes=settings.LOCKOUT_MINUTES)
            details = f"Account locked for {settings.LOCKOUT_MINUTES} minutes after {user.failed_login_attempts} failed attempts"
        db.add(
            AuthActivity(
                user_id=user.id,
                email=email_norm,
                event_type="login_failed",
                success=False,
                ip_address=ip,
                user_agent=ua,
                details=details,
            )
        )
        record_audit_log(
            db,
            action="LOGIN_FAILED",
            resource_type="user",
            resource_id=user.id,
            user_id=user.id,
            user_email=email_norm,
            updated_values={"failed_attempts": user.failed_login_attempts, "locked": bool(user.locked_until)},
            ip_address=ip,
        )
        db.commit()
        raise AppException(401, "Invalid email or password", "INVALID_CREDENTIALS")

    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_login_at = now

    role_name = user.role.name if user.role else "customer"
    access_token = create_access_token(subject=user.id, role=role_name)
    refresh_token, _jti, expires_at = create_refresh_token(subject=user.id)
    payload_rt = decode_refresh_token(refresh_token)

    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_token(refresh_token),
            family_id=payload_rt["fam"],
            expires_at=expires_at,
        )
    )
    db.add(
        AuthActivity(
            user_id=user.id,
            email=email_norm,
            event_type="login_success",
            success=True,
            ip_address=ip,
            user_agent=ua,
            details="Login successful",
        )
    )
    record_audit_log(
        db,
        action="LOGIN_SUCCESS",
        resource_type="user",
        resource_id=user.id,
        user_id=user.id,
        user_email=email_norm,
        updated_values={"role": role_name},
        ip_address=ip,
    )
    db.commit()

    _set_auth_cookies(response, access_token, refresh_token, user.id)
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        "user": _user_payload(db, user),
    }


@router.post("/refresh")
def refresh_session(
    request: Request,
    response: Response,
    body: Optional[RefreshRequest] = None,
    db: Session = Depends(get_db),
):
    raw_token = (body.refresh_token if body and body.refresh_token else None) or request.cookies.get(
        "fraudlens_refresh_token"
    )
    if not raw_token:
        raise AppException(401, "Refresh token required", "NO_REFRESH_TOKEN")

    try:
        payload = decode_refresh_token(raw_token)
    except jwt.PyJWTError:
        raise AppException(401, "Invalid or expired refresh token", "INVALID_REFRESH_TOKEN")

    token_h = hash_token(raw_token)
    stored = db.query(RefreshToken).filter(RefreshToken.token_hash == token_h).first()
    if not stored or stored.revoked_at is not None:
        # Refresh token reuse detection: revoke entire token family
        if stored:
            db.query(RefreshToken).filter(
                RefreshToken.family_id == stored.family_id,
                RefreshToken.revoked_at.is_(None),
            ).update({"revoked_at": datetime.now(timezone.utc)})
            db.commit()
        raise AppException(401, "Refresh token revoked or reused", "TOKEN_REVOKED")

    now = datetime.now(timezone.utc)
    exp = stored.expires_at.replace(tzinfo=timezone.utc) if stored.expires_at.tzinfo is None else stored.expires_at
    if exp <= now:
        raise AppException(401, "Refresh token expired", "TOKEN_EXPIRED")

    user = (
        db.query(User)
        .options(joinedload(User.role).joinedload(Role.role_permissions))
        .filter(User.id == stored.user_id)
        .first()
    )
    if not user or not user.is_active:
        raise AppException(401, "User inactive or missing", "UNAUTHORIZED")

    stored.revoked_at = now
    role_name = user.role.name if user.role else "customer"
    new_access = create_access_token(subject=user.id, role=role_name)
    new_refresh, _jti, new_exp = create_refresh_token(subject=user.id, family_id=stored.family_id)
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_token(new_refresh),
            family_id=stored.family_id,
            expires_at=new_exp,
        )
    )
    db.commit()

    _set_auth_cookies(response, new_access, new_refresh, user.id)
    return {
        "access_token": new_access,
        "refresh_token": new_refresh,
        "token_type": "bearer",
        "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        "user": _user_payload(db, user),
    }


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    body: Optional[RefreshRequest] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    raw_token = (body.refresh_token if body and body.refresh_token else None) or request.cookies.get(
        "fraudlens_refresh_token"
    )
    now = datetime.now(timezone.utc)
    if raw_token:
        stored = db.query(RefreshToken).filter(RefreshToken.token_hash == hash_token(raw_token)).first()
        if stored and not stored.revoked_at:
            stored.revoked_at = now

    ip = request.client.host if request.client else None
    db.add(
        AuthActivity(
            user_id=current_user.id,
            email=current_user.email,
            event_type="logout",
            success=True,
            ip_address=ip,
            user_agent=request.headers.get("user-agent"),
            details="User logged out",
        )
    )
    record_audit_log(
        db,
        action="LOGOUT",
        resource_type="user",
        resource_id=current_user.id,
        user_id=current_user.id,
        user_email=current_user.email,
        ip_address=ip,
    )
    db.commit()

    response.delete_cookie("fraudlens_access_token")
    response.delete_cookie("fraudlens_refresh_token")
    response.delete_cookie("fraudlens_csrf_token")
    return {"message": "Logged out successfully"}


@router.get("/me")
def get_me(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return _user_payload(db, current_user)


@router.patch("/me")
def update_profile(
    body: ProfileUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    prev = {"full_name": current_user.full_name, "phone": current_user.phone, "department": current_user.department}
    if body.full_name is not None:
        current_user.full_name = sanitize_text(body.full_name) or current_user.full_name
    if body.phone is not None:
        current_user.phone = sanitize_text(body.phone)
    if body.department is not None:
        current_user.department = sanitize_text(body.department)

    customer = db.query(Customer).filter(Customer.user_id == current_user.id).first()
    if customer:
        if body.full_name is not None:
            customer.full_name = current_user.full_name
        if body.phone is not None and current_user.phone:
            customer.phone = current_user.phone
        if body.city is not None:
            customer.city = sanitize_text(body.city) or customer.city
        if body.country is not None:
            customer.country = sanitize_text(body.country) or customer.country

    record_audit_log(
        db,
        action="PROFILE_UPDATED",
        resource_type="user",
        resource_id=current_user.id,
        user_id=current_user.id,
        user_email=current_user.email,
        previous_values=prev,
        updated_values={"full_name": current_user.full_name, "phone": current_user.phone},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return _user_payload(db, current_user)


@router.post("/change-password")
def change_password(
    body: ChangePasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if not verify_password(body.current_password, current_user.password_hash):
        raise AppException(400, "Current password is incorrect", "INVALID_PASSWORD")
    current_user.password_hash = hash_password(body.new_password)
    now = datetime.now(timezone.utc)
    db.query(RefreshToken).filter(
        RefreshToken.user_id == current_user.id, RefreshToken.revoked_at.is_(None)
    ).update({"revoked_at": now})

    ip = request.client.host if request.client else None
    db.add(
        AuthActivity(
            user_id=current_user.id,
            email=current_user.email,
            event_type="password_changed",
            success=True,
            ip_address=ip,
            details="Password updated by user",
        )
    )
    record_audit_log(
        db,
        action="PASSWORD_CHANGED",
        resource_type="user",
        resource_id=current_user.id,
        user_id=current_user.id,
        user_email=current_user.email,
        ip_address=ip,
    )
    db.commit()
    return {"message": "Password updated successfully"}


@router.post("/forgot-password")
def forgot_password(
    body: ForgotPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    email_norm = body.email.strip().lower()
    user = db.query(User).filter(User.email == email_norm).first()
    reset_token_plain: Optional[str] = None
    expires_at: Optional[datetime] = None

    if user and user.is_active:
        reset_token_plain = secrets.token_urlsafe(32)
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=settings.PASSWORD_RESET_EXPIRE_MINUTES)
        db.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=hash_token(reset_token_plain),
                expires_at=expires_at,
            )
        )
        record_audit_log(
            db,
            action="PASSWORD_RESET_REQUESTED",
            resource_type="user",
            resource_id=user.id,
            user_id=user.id,
            user_email=email_norm,
            ip_address=request.client.host if request.client else None,
        )
        db.commit()

    # In local dev mode (no external email server), expose token in response for local testing/UI flow
    resp = {
        "message": "If an account exists for that email, a local password reset token has been generated.",
        "expires_in_minutes": settings.PASSWORD_RESET_EXPIRE_MINUTES,
    }
    if settings.APP_ENV == "development" and reset_token_plain:
        resp["local_reset_token"] = reset_token_plain
        resp["expires_at"] = expires_at.isoformat() if expires_at else None
    return resp


@router.post("/reset-password")
def reset_password(
    body: ResetPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    token_h = hash_token(body.token)
    prt = db.query(PasswordResetToken).filter(PasswordResetToken.token_hash == token_h).first()
    now = datetime.now(timezone.utc)
    if not prt or prt.used_at is not None:
        raise AppException(400, "Invalid or already used reset token", "INVALID_RESET_TOKEN")
    exp = prt.expires_at.replace(tzinfo=timezone.utc) if prt.expires_at.tzinfo is None else prt.expires_at
    if exp <= now:
        raise AppException(400, "Reset token has expired", "RESET_TOKEN_EXPIRED")

    user = db.query(User).filter(User.id == prt.user_id).first()
    if not user:
        raise AppException(404, "User not found", "USER_NOT_FOUND")

    user.password_hash = hash_password(body.new_password)
    user.failed_login_attempts = 0
    user.locked_until = None
    prt.used_at = now
    db.query(RefreshToken).filter(
        RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None)
    ).update({"revoked_at": now})

    ip = request.client.host if request.client else None
    db.add(
        AuthActivity(
            user_id=user.id,
            email=user.email,
            event_type="password_reset",
            success=True,
            ip_address=ip,
            details="Password reset via expiring token",
        )
    )
    record_audit_log(
        db,
        action="PASSWORD_RESET_COMPLETED",
        resource_type="user",
        resource_id=user.id,
        user_id=user.id,
        user_email=user.email,
        ip_address=ip,
    )
    db.commit()
    return {"message": "Password reset successfully. You may now sign in."}


@router.get("/activity")
def my_auth_activity(
    limit: int = 20,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rows = (
        db.query(AuthActivity)
        .filter(AuthActivity.user_id == current_user.id)
        .order_by(desc(AuthActivity.created_at))
        .limit(min(limit, 100))
        .all()
    )
    return [
        {
            "id": r.id,
            "event_type": r.event_type,
            "success": r.success,
            "ip_address": r.ip_address,
            "details": r.details,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]
