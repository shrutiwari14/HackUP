import os
import secrets

from fastapi import APIRouter, Header, HTTPException


router = APIRouter()


def verify_admin(x_admin_key: str | None = Header(default=None)) -> bool:
    configured_key = os.getenv("ADMIN_SECRET_KEY")
    if (
        not configured_key
        or not x_admin_key
        or not secrets.compare_digest(x_admin_key, configured_key)
    ):
        raise HTTPException(status_code=403, detail="Unauthorized: admin access required")
    return True
