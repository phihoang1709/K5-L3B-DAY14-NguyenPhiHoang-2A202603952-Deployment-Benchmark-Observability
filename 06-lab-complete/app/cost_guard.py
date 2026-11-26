"""Cost guard (tiêu chí 8): tổng chi phí vượt budget -> 402."""
import time

import redis
from fastapi import HTTPException

from .config import settings
from .redis_client import r

# Giá USD / 1K tokens (tham khảo gpt-4o-mini)
PRICE_INPUT_PER_1K = 0.00015
PRICE_OUTPUT_PER_1K = 0.0006


def _keys() -> list:
    day = time.strftime("%Y-%m-%d", time.gmtime())
    month = time.strftime("%Y-%m", time.gmtime())
    return [(f"cost:day:{day}", settings.daily_budget_usd),
            (f"cost:month:{month}", settings.monthly_budget_usd)]


def _spent(key: str) -> float:
    try:
        return float(r.get(key) or 0.0)
    except (redis.RedisError, ValueError):
        return 0.0


def check_budget() -> None:
    """Gọi TRƯỚC khi gọi LLM. Hết budget -> 402."""
    for key, budget in _keys():
        if budget > 0 and _spent(key) >= budget:
            raise HTTPException(status_code=402, detail="LLM budget exhausted")


def record_cost(input_tokens: int, output_tokens: int) -> float:
    """Gọi SAU khi gọi LLM: cộng chi phí request vào tổng ngày/tháng."""
    cost = (input_tokens / 1000) * PRICE_INPUT_PER_1K + \
           (output_tokens / 1000) * PRICE_OUTPUT_PER_1K
    for key, _budget in _keys():
        try:
            r.incrbyfloat(key, cost)
            r.expire(key, 60 * 60 * 24 * 32)
        except redis.RedisError:
            pass
    return cost
