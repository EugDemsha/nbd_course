import json
import os
import random
import time

import redis

REDIS_URL = os.environ.get("REDIS_URL", "redis://redis:6379/0")
CACHE_TTL = int(os.environ.get("CACHE_TTL_SECONDS", "90"))
TTL_JITTER = int(os.environ.get("CACHE_TTL_JITTER_SECONDS", "15"))

client = redis.Redis.from_url(
    REDIS_URL,
    decode_responses=True,
    socket_timeout=0.4,
    socket_connect_timeout=0.4,
)


def summary_key(user_id: int, month: str) -> str:
    return f"finance:summary:{user_id}:{month}"


def ping() -> bool:
    try:
        return bool(client.ping())
    except redis.RedisError:
        return False


def read_summary(user_id: int, month: str) -> tuple[dict | None, str, bool]:
    """Читает готовый отчёт.

    Возвращает (payload, outcome, owns_lock).
    outcome: hit, wait_hit, miss, error.
    owns_lock=True значит, что этот запрос должен посчитать отчёт и записать его.
    """
    key = summary_key(user_id, month)
    lock_key = key + ":lock"
    try:
        cached = client.get(key)
        if cached:
            return json.loads(cached), "hit", False

        acquired = bool(client.set(lock_key, "1", nx=True, ex=5))
        if not acquired:
            deadline = time.monotonic() + 0.4
            while time.monotonic() < deadline:
                time.sleep(0.05)
                cached = client.get(key)
                if cached:
                    return json.loads(cached), "wait_hit", False
            return None, "miss", False

        cached = client.get(key)
        if cached:
            client.delete(lock_key)
            return json.loads(cached), "hit", False
        return None, "miss", True
    except redis.RedisError:
        return None, "error", False


def store_summary(user_id: int, month: str, payload: dict, release_lock: bool) -> bool:
    key = summary_key(user_id, month)
    ttl = CACHE_TTL + random.randint(0, TTL_JITTER)
    try:
        client.set(key, json.dumps(payload, ensure_ascii=False), ex=ttl)
        if release_lock:
            client.delete(key + ":lock")
        return True
    except redis.RedisError:
        if release_lock:
            release_lock_quietly(user_id, month)
        return False


def invalidate_summary(user_id: int, month: str) -> bool:
    try:
        client.delete(summary_key(user_id, month))
        return True
    except redis.RedisError:
        return False


def release_lock_quietly(user_id: int, month: str) -> None:
    try:
        client.delete(summary_key(user_id, month) + ":lock")
    except redis.RedisError:
        return
