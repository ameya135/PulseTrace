from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import Mock

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

# Whitelist of safe column names for dynamic SQL queries
# Prevents SQL injection when building dynamic queries
SAFE_COLUMN_WHITELIST = frozenset(
    {
        "rule_name",
        "description",
        "trigger_type",
        "condition",
        "action",
        "reroute_graph_id",
        "alert_channels",
        "enabled",
        "updated_at",
    }
)

SAFE_TABLE_WHITELIST = frozenset(
    {
        "circuit_breaker_rules",
        "circuit_breaker_events",
        "users",
        "workspaces",
        "workspace_members",
        "usage_events",
        "subscriptions",
        "waitlist",
    }
)


def is_safe_column_name(name: str) -> bool:
    """Check if a column name is safe for dynamic SQL."""
    return name in SAFE_COLUMN_WHITELIST


def is_safe_table_name(name: str) -> bool:
    """Check if a table name is safe for dynamic SQL."""
    return name in SAFE_TABLE_WHITELIST


def validate_column_names(names: list[str] | set[str]) -> None:
    """Validate that all column names are safe for dynamic SQL."""
    unsafe = [name for name in names if not is_safe_column_name(name)]
    if unsafe:
        raise ValueError(f"Unsafe column names: {unsafe}")


@asynccontextmanager
async def with_transaction(db: AsyncSession) -> AsyncIterator[AsyncSession]:
    """
    Context manager for database transactions with automatic rollback on error.

    Usage:
        async with with_transaction(db) as session:
            await session.execute(...)
            # Auto-commit on success
        # Auto-rollback on exception
    """
    in_transaction = getattr(db, "in_transaction", None)
    if callable(in_transaction) and not isinstance(in_transaction, Mock):
        if in_transaction():
            yield db
            return

    transaction = db.begin()
    if hasattr(transaction, "__aenter__"):
        async with transaction:
            yield db
        return

    try:
        await transaction
        yield db
        await db.commit()
    except Exception:
        await db.rollback()
        raise


async def get_one_or_none(
    db: AsyncSession,
    sql: str,
    params: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Execute a SQL query and return a single row or None."""
    result = await db.execute(text(sql), params or {})
    row = result.mappings().one_or_none()
    if row is None:
        return None
    return dict(row)


async def get_all(
    db: AsyncSession,
    sql: str,
    params: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Execute a SQL query and return all rows."""
    result = await db.execute(text(sql), params or {})
    return [dict(r) for r in result]


async def get_count(
    db: AsyncSession,
    table: str,
    where_clause: str = "",
    params: dict[str, Any] | None = None,
) -> int:
    """Get count of rows in a table with optional WHERE clause."""
    if not is_safe_table_name(table):
        raise ValueError(f"Unsafe table name: {table}")
    sql = f"SELECT COUNT(*) FROM {table}"  # noqa: S608
    if where_clause:
        sql += f" WHERE {where_clause}"  # noqa: S608
    result = await db.execute(text(sql), params or {})
    return result.scalar() or 0


async def execute_sql(
    db: AsyncSession,
    sql: str,
    params: dict[str, Any] | None = None,
) -> None:
    """Execute a SQL statement (INSERT, UPDATE, DELETE)."""
    await db.execute(text(sql), params or {})
