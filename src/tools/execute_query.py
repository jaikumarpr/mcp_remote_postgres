from typing import Annotated, Any
from pydantic import Field
from fastmcp import Context
from db import Database
from utils import is_safe_select_query, sanitize_error_message


def execute_query_tool(db: Database):
    async def execute_query(
        query: Annotated[str, Field(description="SQL SELECT query to execute")],
        params: Annotated[list[Any] | None, Field(default=None, description="Query parameters for prepared statements")] = None,
        ctx: Context | None = None
    ) -> dict[str, Any]:
        """
        Execute a SELECT query and return results.
        Use this for data retrieval operations only.
        """
        if ctx:
            await ctx.info(f"Executing query: {query[:100]}...")

        is_safe, error_msg = is_safe_select_query(query)
        if not is_safe:
            raise ValueError(f"Query validation failed: {error_msg}")

        query_params = params or []

        try:
            async with db.get_connection() as connection:
                async with connection.transaction(readonly=True):
                    rows = await connection.fetch(query, *query_params)

                    results = [dict(row) for row in rows]

                    if ctx:
                        await ctx.info(f"Query returned {len(results)} rows")

                    return {
                        "success": True,
                        "row_count": len(results),
                        "data": results
                    }

        except Exception as e:
            error_message = sanitize_error_message(e)
            if ctx:
                await ctx.error(f"Query failed: {error_message}")
            return {
                "success": False,
                "error": error_message,
                "row_count": 0,
                "data": []
            }

    return execute_query
