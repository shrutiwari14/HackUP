import os
import secrets
import hashlib
import hmac

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from itsdangerous import BadSignature, TimestampSigner
from pydantic import BaseModel


router = APIRouter()
SESSION_COOKIE = "government_session"


class LoginRequest(BaseModel):
    username: str
    password: str


def password_matches(password: str, stored_hash: str) -> bool:
    if not stored_hash:
        return False
    try:
        algorithm, iterations, salt, digest = stored_hash.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        candidate = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), salt.encode(), int(iterations)
        ).hex()
        return hmac.compare_digest(candidate, digest)
    except (ValueError, TypeError):
        return False


def get_admin_key(request: Request) -> str | None:
    return request.cookies.get(SESSION_COOKIE)


def verify_session(request: Request) -> bool:
    secret = os.getenv("SESSION_SECRET")
    cookie = get_admin_key(request)
    if not secret or not cookie:
        raise HTTPException(status_code=401, detail="Government login required")
    try:
        value = TimestampSigner(secret).unsign(cookie, max_age=8 * 60 * 60).decode()
        if value != "government":
            raise BadSignature("invalid session")
    except BadSignature as exc:
        raise HTTPException(status_code=401, detail="Government login required") from exc
    return True


def verify_admin(
    request: Request,
    x_admin_key: str | None = Header(default=None),
) -> bool:
    configured_key = os.getenv("ADMIN_SECRET_KEY")
    if configured_key and x_admin_key and secrets.compare_digest(x_admin_key, configured_key):
        return True
    secret = os.getenv("SESSION_SECRET")
    cookie = get_admin_key(request)
    if secret and cookie:
        try:
            value = TimestampSigner(secret).unsign(cookie, max_age=8 * 60 * 60).decode()
            if value == "government":
                return True
        except BadSignature:
            pass
    raise HTTPException(status_code=403, detail="Unauthorized: admin access required")


@router.post("/auth/login")
async def login(payload: LoginRequest, response: Response):
    username = os.getenv("GOVERNMENT_USERNAME", "government")
    password_hash = os.getenv("GOVERNMENT_PASSWORD_HASH")
    session_secret = os.getenv("SESSION_SECRET")
    if not password_hash or not session_secret:
        raise HTTPException(status_code=503, detail="Government login is not configured")
    if payload.username != username or not password_matches(payload.password, password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    cookie = TimestampSigner(session_secret).sign("government").decode()
    response.set_cookie(
        key=SESSION_COOKIE,
        value=cookie,
        httponly=True,
        samesite="lax",
        secure=os.getenv("COOKIE_SECURE", "false").lower() == "true",
        max_age=8 * 60 * 60,
    )
    return {"status": "ok"}


@router.post("/auth/logout")
async def logout(response: Response):
    response.delete_cookie(SESSION_COOKIE)
    return {"status": "ok"}


@router.get("/auth/me")
async def auth_me(_: bool = Depends(verify_session)):
    return True
