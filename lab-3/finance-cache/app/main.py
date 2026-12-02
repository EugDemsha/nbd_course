import re
import time
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone

from fastapi import FastAPI, HTTPException, Query, Response
from prometheus_client import Counter, Histogram
from prometheus_fastapi_instrumentator import Instrumentator
from pydantic import BaseModel, Field

import cache
import db

CACHE_LOOKUPS = Counter(
    "finance_cache_lookups_total",
    "How the monthly summary was served",
    ["result"],
)
SUMMARY_BUILD = Histogram(
    "finance_summary_build_seconds",
    "Postgres time spent building a monthly summary",
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2),
)
INVALIDATIONS = Counter(
    "finance_cache_invalidations_total",
    "Cached summaries dropped after a new expense",
)

MONTH_RE = re.compile(r"^\d{4}-\d{2}$")


class ExpenseIn(BaseModel):
    user_id: int = Field(ge=1)
    category_id: int = Field(ge=1)
    amount: int = Field(gt=0, le=10_000_000)
    spent_on: date


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.pool.wait(timeout=30)
    yield
    db.pool.close()


app = FastAPI(title="Finance summary cache", lifespan=lifespan)
Instrumentator(
    should_group_status_codes=False,
    excluded_handlers=["/metrics", "/health"],
).instrument(app).expose(app, endpoint="/metrics")


def parse_month(month: str) -> str:
    if not MONTH_RE.match(month):
        raise HTTPException(status_code=400, detail="month must be YYYY-MM")
    try:
        db.month_bounds(month)
    except ValueError:
        raise HTTPException(status_code=400, detail="month must be YYYY-MM")
    return month


def build_fresh(user_id: int, month: str) -> dict:
    started = time.perf_counter()
    try:
        payload = db.build_summary(user_id, month)
    except db.MissingRow:
        raise HTTPException(status_code=404, detail="user not found")
    finally:
        SUMMARY_BUILD.observe(time.perf_counter() - started)
    payload["built_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return payload


@app.get("/health")
def health(response: Response):
    postgres_ok = db.ping()
    redis_ok = cache.ping()
    if not postgres_ok:
        response.status_code = 503
        status = "down"
    elif not redis_ok:
        status = "degraded"
    else:
        status = "ok"
    return {"status": status, "postgres": postgres_ok, "redis": redis_ok}


@app.get("/api/users")
def users():
    return db.list_users()


@app.get("/api/users/{user_id}/summary")
def summary(
    user_id: int,
    response: Response,
    month: str = Query(..., examples=["2025-11"]),
    use_cache: bool = Query(True, alias="cache"),
):
    month = parse_month(month)
    if not use_cache:
        CACHE_LOOKUPS.labels("bypass").inc()
        response.headers["X-Cache"] = "BYPASS"
        return build_fresh(user_id, month)

    payload, outcome, owns_lock = cache.read_summary(user_id, month)
    if payload is not None:
        CACHE_LOOKUPS.labels(outcome).inc()
        response.headers["X-Cache"] = "WAIT_HIT" if outcome == "wait_hit" else "HIT"
        return payload

    if outcome == "error":
        CACHE_LOOKUPS.labels("bypass").inc()
        response.headers["X-Cache"] = "BYPASS"
        return build_fresh(user_id, month)

    CACHE_LOOKUPS.labels("miss").inc()
    try:
        payload = build_fresh(user_id, month)
    except Exception:
        if owns_lock:
            cache.release_lock_quietly(user_id, month)
        raise

    cache.store_summary(user_id, month, payload, release_lock=owns_lock)
    response.headers["X-Cache"] = "MISS"
    return payload


@app.post("/api/expenses", status_code=201)
def create_expense(body: ExpenseIn):
    try:
        expense_id = db.insert_expense(
            body.user_id, body.category_id, body.amount, body.spent_on
        )
    except db.MissingRow as exc:
        raise HTTPException(status_code=404, detail=f"{exc.what} not found")

    month = body.spent_on.strftime("%Y-%m")
    invalidated = cache.invalidate_summary(body.user_id, month)
    if invalidated:
        INVALIDATIONS.inc()
    return {
        "id": expense_id,
        "user_id": body.user_id,
        "month": month,
        "cache_invalidated": invalidated,
    }
