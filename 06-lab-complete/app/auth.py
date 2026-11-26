"""API Key authentication (tiêu chí 6): thiếu / sai X-API-Key -> 401."""
import secrets

from fastapi import Depends, HTTPException
from fastapi.security import APIKeyHeader

from .config import settings

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def verify_api_key(key: str | None = Depends(_api_key_header)) -> str:
    """Dependency cho /ask; trả về key hợp lệ để rate limiter dùng làm khoá."""
    if not key or not secrets.compare_digest(key, settings.agent_api_key):
        raise HTTPException(status_code=401, detail="Invalid or missing API key")
    return key
