"""Config - 12-Factor: mọi cấu hình đọc từ biến môi trường."""
import os
from dataclasses import dataclass


def _env(name: str, default: str) -> str:
    return os.getenv(name, default)


@dataclass
class Settings:
    port: int
    environment: str
    agent_api_key: str
    redis_url: str
    rate_limit_per_minute: int
    daily_budget_usd: float
    monthly_budget_usd: float


settings = Settings(
    port=int(_env("PORT", "8000")),
    environment=_env("ENVIRONMENT", "development"),
    agent_api_key=_env("AGENT_API_KEY", ""),
    redis_url=_env("REDIS_URL", "redis://localhost:6379/0"),
    rate_limit_per_minute=int(_env("RATE_LIMIT_PER_MINUTE", "20")),
    daily_budget_usd=float(_env("DAILY_BUDGET_USD", "1.0")),
    monthly_budget_usd=float(_env("MONTHLY_BUDGET_USD", "20.0")),
)
