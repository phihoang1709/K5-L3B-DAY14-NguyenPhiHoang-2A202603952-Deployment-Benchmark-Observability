"""Rate limiting (tiêu chí 7): sliding window trong Redis, vượt -> 429 + Retry-After."""
import time
import uuid

import redis
from fastapi import HTTPException

from .config import settings
from .redis_client import r

WINDOW_SECONDS = 60


def check_rate_limit(key: str) -> None:
    for _ in range(2):  # thử lại 1 lần nếu Redis reset giữa chừng
        try:
            bucket = f"ratelimit:{key}"
            now = time.time()
            r.zremrangebyscore(bucket, 0, now - WINDOW_SECONDS)
            used = r.zcard(bucket)
            if used >= settings.rate_limit_per_minute:
                oldest = r.zrange(bucket, 0, 0, withscores=True)
                retry_after = WINDOW_SECONDS if not oldest else \
                    max(1, int(WINDOW_SECONDS - (now - oldest[0][1])) + 1)
                raise HTTPException(
                    status_code=429,
                    detail=f"Rate limit {settings.rate_limit_per_minute}/min exceeded",
                    headers={"Retry-After": str(retry_after)},
                )
            r.zadd(bucket, {f"{now:.6f}-{uuid.uuid4().hex[:8]}": now})
            r.expire(bucket, WINDOW_SECONDS + 1)
            return
        except (redis.ConnectionError, redis.TimeoutError):
            # Redis chết: fail-open để agent vẫn phục vụ; /ready đã báo 503 cho LB.
            return
