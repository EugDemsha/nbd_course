import os
from datetime import date

from psycopg_pool import ConnectionPool

DATABASE_URL = os.environ["DATABASE_URL"]

pool = ConnectionPool(
    conninfo=DATABASE_URL,
    min_size=2,
    max_size=10,
    timeout=5,
    open=True,
    kwargs={"autocommit": True},
)


class MissingRow(Exception):
    def __init__(self, what: str):
        self.what = what


def ping() -> bool:
    try:
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
        return True
    except Exception:
        return False


def month_bounds(month: str) -> tuple[date, date]:
    year_s, month_s = month.split("-", 1)
    year, mon = int(year_s), int(month_s)
    if mon < 1 or mon > 12:
        raise ValueError("month")
    start = date(year, mon, 1)
    end = date(year + 1, 1, 1) if mon == 12 else date(year, mon + 1, 1)
    return start, end


def build_summary(user_id: int, month: str) -> dict:
    start, end = month_bounds(month)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT name FROM users WHERE id = %s", (user_id,))
            user = cur.fetchone()
            if user is None:
                raise MissingRow("user")
            cur.execute(
                """
                SELECT c.name,
                       COALESCE(SUM(e.amount), 0)::int,
                       COUNT(e.id)::int
                FROM categories c
                LEFT JOIN expenses e
                  ON e.category_id = c.id
                 AND e.user_id = %s
                 AND e.spent_on >= %s
                 AND e.spent_on < %s
                GROUP BY c.id, c.name
                ORDER BY c.id
                """,
                (user_id, start, end),
            )
            rows = cur.fetchall()

    by_category = [
        {"category": name, "total": total, "count": count}
        for name, total, count in rows
    ]
    return {
        "user_id": user_id,
        "user_name": user[0],
        "month": month,
        "total": sum(item["total"] for item in by_category),
        "operations": sum(item["count"] for item in by_category),
        "by_category": by_category,
    }


def insert_expense(user_id: int, category_id: int, amount: int, spent_on: date) -> int:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM users WHERE id = %s", (user_id,))
            if cur.fetchone() is None:
                raise MissingRow("user")
            cur.execute("SELECT 1 FROM categories WHERE id = %s", (category_id,))
            if cur.fetchone() is None:
                raise MissingRow("category")
            cur.execute(
                """
                INSERT INTO expenses (user_id, category_id, amount, spent_on)
                VALUES (%s, %s, %s, %s)
                RETURNING id
                """,
                (user_id, category_id, amount, spent_on),
            )
            return cur.fetchone()[0]


def list_users() -> list[dict]:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, name FROM users ORDER BY id")
            return [{"id": row[0], "name": row[1]} for row in cur.fetchall()]
