from typing import Annotated, Any
from pydantic import Field
from fastmcp import Context
from db import Database
from utils import sanitize_error_message


def list_slow_queries_tool(db: Database):
    async def list_slow_queries(
        min_avg_time_ms: Annotated[float, Field(default=10.0, ge=0, description="Minimum average execution time in milliseconds")] = 10.0,
        min_calls: Annotated[int, Field(default=1, ge=1, description="Minimum number of calls")] = 1,
        limit: Annotated[int, Field(default=20, ge=1, le=100, description="Maximum number of queries to return")] = 20,
        order_by: Annotated[str, Field(default="total_time", description="Order by: 'total_time', 'mean_time', 'calls', or 'rows'")] = "total_time",
        ctx: Context | None = None
    ) -> dict[str, Any]:
        """
        List slow queries from pg_stat_statements.
        Requires pg_stat_statements extension to be enabled.
        Useful for identifying performance bottlenecks.
        """
        valid_order_by = ["total_time", "mean_time", "calls", "rows"]
        if order_by not in valid_order_by:
            raise ValueError(f"Invalid order_by value. Must be one of: {valid_order_by}")

        # Map user-friendly names to actual column names
        order_by_map = {
            "total_time": "total_exec_time",
            "mean_time": "mean_exec_time",
            "calls": "calls",
            "rows": "rows"
        }
        order_column = order_by_map[order_by]

        if ctx:
            await ctx.info(f"Listing slow queries (min avg time: {min_avg_time_ms}ms)")

        # First check if pg_stat_statements is available
        check_query = """
        SELECT EXISTS (
            SELECT 1 FROM pg_extension WHERE extname = 'pg_stat_statements'
        ) as has_extension
        """

        query = f"""
        SELECT
            queryid,
            LEFT(query, 500) as query_preview,
            calls,
            round(total_exec_time::numeric, 2) as total_time_ms,
            round(mean_exec_time::numeric, 2) as mean_time_ms,
            round(min_exec_time::numeric, 2) as min_time_ms,
            round(max_exec_time::numeric, 2) as max_time_ms,
            round(stddev_exec_time::numeric, 2) as stddev_time_ms,
            rows,
            round((100.0 * shared_blks_hit / NULLIF(shared_blks_hit + shared_blks_read, 0))::numeric, 2) as cache_hit_ratio
        FROM pg_stat_statements
        WHERE mean_exec_time >= $1
            AND calls >= $2
            AND query NOT LIKE '%pg_stat_statements%'
        ORDER BY {order_column} DESC
        LIMIT $3
        """

        try:
            async with db.get_connection() as connection:
                async with connection.transaction(readonly=True):
                    # Check for extension
                    ext_check = await connection.fetchrow(check_query)
                    if not ext_check['has_extension']:
                        return {
                            "success": False,
                            "error": "pg_stat_statements extension is not installed. Run: CREATE EXTENSION pg_stat_statements;",
                            "query_count": 0,
                            "queries": []
                        }

                    rows = await connection.fetch(query, min_avg_time_ms, min_calls, limit)

                    queries = []
                    for row in rows:
                        query_info = {
                            "query_id": str(row['queryid']),
                            "query_preview": row['query_preview'],
                            "calls": row['calls'],
                            "total_time_ms": float(row['total_time_ms']),
                            "mean_time_ms": float(row['mean_time_ms']),
                            "min_time_ms": float(row['min_time_ms']),
                            "max_time_ms": float(row['max_time_ms']),
                            "stddev_time_ms": float(row['stddev_time_ms']) if row['stddev_time_ms'] else 0,
                            "rows": row['rows'],
                            "cache_hit_ratio": float(row['cache_hit_ratio']) if row['cache_hit_ratio'] else None
                        }
                        queries.append(query_info)

                    if ctx:
                        await ctx.info(f"Found {len(queries)} slow queries")

                    return {
                        "success": True,
                        "min_avg_time_ms": min_avg_time_ms,
                        "order_by": order_by,
                        "query_count": len(queries),
                        "queries": queries
                    }

        except Exception as e:
            error_message = sanitize_error_message(e)
            if ctx:
                await ctx.error(f"Failed to list slow queries: {error_message}")
            return {
                "success": False,
                "error": error_message,
                "query_count": 0,
                "queries": []
            }

    return list_slow_queries
