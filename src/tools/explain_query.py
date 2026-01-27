from typing import Annotated, Any, Literal
from pydantic import Field
from fastmcp import Context
from db import Database
from utils import is_safe_select_query, sanitize_error_message


def explain_query_tool(db: Database):
    async def explain_query(
        query: Annotated[str, Field(description="SQL SELECT query to explain")],
        analyze: Annotated[bool, Field(default=False, description="Actually execute the query to get real timing stats (slower but more accurate)")] = False,
        format: Annotated[Literal["text", "json"], Field(default="json", description="Output format: 'text' for human-readable, 'json' for structured data")] = "json",
        ctx: Context | None = None
    ) -> dict[str, Any]:
        """
        Get the execution plan for a SELECT query.
        Use this to analyze query performance and identify optimization opportunities.
        """
        if ctx:
            await ctx.info(f"Explaining query: {query[:100]}...")

        is_safe, error_msg = is_safe_select_query(query)
        if not is_safe:
            raise ValueError(f"Query validation failed: {error_msg}")

        format_option = "JSON" if format == "json" else "TEXT"
        analyze_option = ", ANALYZE" if analyze else ""
        explain_query_str = f"EXPLAIN (FORMAT {format_option}{analyze_option}) {query}"

        try:
            async with db.get_connection() as connection:
                async with connection.transaction(readonly=True):
                    rows = await connection.fetch(explain_query_str)

                    if format == "json":
                        plan = rows[0][0] if rows else []
                        result = {
                            "success": True,
                            "query": query,
                            "analyzed": analyze,
                            "plan": plan
                        }
                    else:
                        plan_text = "\n".join(row[0] for row in rows)
                        result = {
                            "success": True,
                            "query": query,
                            "analyzed": analyze,
                            "plan_text": plan_text
                        }

                    if ctx:
                        await ctx.info("Query plan generated successfully")

                    return result

        except Exception as e:
            error_message = sanitize_error_message(e)
            if ctx:
                await ctx.error(f"Failed to explain query: {error_message}")
            return {
                "success": False,
                "error": error_message,
                "query": query,
                "analyzed": analyze,
                "plan": [] if format == "json" else None,
                "plan_text": None if format == "json" else ""
            }

    return explain_query
