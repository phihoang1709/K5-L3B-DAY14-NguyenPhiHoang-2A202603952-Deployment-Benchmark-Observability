"""Kết nối Redis dùng chung cho rate limiter, cost guard và /ready."""
import redis

from .config import settings


def _client():
    # Không ping lúc import: app phải khởi động được khi Redis chưa sẵn sàng.
    return redis.from_url(
        settings.redis_url,
        decode_responses=True,
        socket_connect_timeout=1,
        socket_timeout=1,
    )


r = _client()


def redis_healthy() -> bool:
    try:
        return bool(r.ping())
    except (redis.RedisError, OSError):
        return False
