"""Production AI Agent - Part 6 Final Project."""
import json
import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from utils.mock_llm import ask as llm_ask

from .auth import verify_api_key
from .config import settings
from .cost_guard import check_budget, record_cost
from .rate_limiter import check_rate_limit
from .redis_client import redis_healthy

# ── Structured logging (tiêu chí 10) ─────────────────────────
handler = logging.StreamHandler()
handler.setFormatter(logging.Formatter("%(message)s"))
logger = logging.getLogger("agent")
logger.handlers = [handler]
logger.setLevel(logging.INFO)
logger.propagate = False


def log(event: str, **fields) -> None:
    """Mỗi dòng log = 1 JSON object hợp lệ."""
    logger.info(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                            "lvl": "INFO", "event": event, **fields},
                           ensure_ascii=False, default=str))


@asynccontextmanager
async def lifespan(app: FastAPI):
    log("startup", environment=settings.environment, port=settings.port)
    yield
    log("shutdown")


app = FastAPI(title="Production AI Agent", lifespan=lifespan)


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    user_id: str | None = None


@app.middleware("http")
async def log_requests(request: Request, call_next):
    started = time.perf_counter()
    request_id = uuid.uuid4().hex[:12]
    try:
        response = await call_next(request)
    except Exception:
        log("request_error", request_id=request_id, path=request.url.path,
            ms=round((time.perf_counter() - started) * 1000, 1))
        raise
    log("request", request_id=request_id, method=request.method,
        path=request.url.path, status=response.status_code,
        ms=round((time.perf_counter() - started) * 1000, 1))
    return response


@app.get("/health")
def health():
    """Liveness: luôn 200 khi process còn chạy, kể cả khi Redis chết."""
    return {"status": "ok"}


@app.get("/ready")
def ready():
    """Readiness: 503 khi Redis không kết nối được."""
    if redis_healthy():
        return {"status": "ready"}
    return JSONResponse(status_code=503, content={"status": "not ready", "redis": "unavailable"})


@app.post("/ask")
def ask(body: AskRequest, api_key: str = Depends(verify_api_key)):
    check_rate_limit(api_key)
    check_budget()

    answer = llm_ask(body.question)

    input_tokens = len(body.question) // 4 + 1
    output_tokens = len(answer) // 4 + 1
    cost = record_cost(input_tokens, output_tokens)

    return {"question": body.question, "answer": answer,
            "cost_usd": round(cost, 8), "environment": settings.environment}
