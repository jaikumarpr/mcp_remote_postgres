from typing import Annotated, Any
from pydantic import Field
from fastmcp import Context
from db import Database
from utils import is_valid_identifier, sanitize_error_message


def count_by_column_tool(db: Database):
    async def count_by_column(
        table_name: Annotated[str, Field(description="Table name to aggregate")],
        column_name: Annotated[str, Field(description="Column to group by")],
        schema_name: Annotated[str, Field(default="public", description="Schema name (default: public)")] = "public",
        limit: Annotated[int, Field(default=50, ge=1, le=1000, description="Maximum number of groups to return")] = 50,
        order_by: Annotated[str, Field(default="count", description="Order by: 'count' (descending) or 'value' (ascending)")] = "count",
        include_null: Annotated[bool, Field(default=True, description="Include NULL values as a group")] = True,
        ctx: Context | None = None
    ) -> dict[str, Any]:
        """
        Get value counts grouped by a column.
        Useful for quick analytics, understanding data distribution, and validating enum/status fields.
        """
        if not is_valid_identifier(table_name):
            raise ValueError("Invalid table name format")

        if not is_valid_identifier(column_name):
            raise ValueError("Invalid column name format")

        if not is_valid_identifier(schema_name):
            raise ValueError("Invalid schema name format")

        if order_by not in ["count", "value"]:
            raise ValueError("order_by must be 'count' or 'value'")

        if ctx:
            await ctx.info(f"Counting by {column_name} in {schema_name}.{table_name}")

        order_clause = "cnt DESC" if order_by == "count" else f'"{column_name}" ASC'

        query = f"""
        SELECT
            "{column_name}" as value,
            COUNT(*) as cnt,
            ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) as percentage
        FROM "{schema_name}"."{table_name}"
        GROUP BY "{column_name}"
        ORDER BY {order_clause}
        LIMIT {limit}
        """

        total_query = f"""
        SELECT COUNT(*) as total FROM "{schema_name}"."{table_name}"
        """

        try:
            async with db.get_connection() as connection:
                async with connection.transaction(readonly=True):
                    rows = await connection.fetch(query)
                    total_result = await connection.fetchrow(total_query)
                    total_rows = total_result['total']

                    groups = []
                    for row in rows:
                        value = row['value']

                        # Handle NULL values
                        if value is None:
                            if not include_null:
                                continue
                            display_value = None
                        elif hasattr(value, 'isoformat'):
                            display_value = value.isoformat()
                        elif isinstance(value, (bytes, bytearray)):
                            display_value = f"<binary>"
                        else:
                            display_value = value

                        groups.append({
                            "value": display_value,
                            "count": row['cnt'],
                            "percentage": float(row['percentage'])
                        })

                    if ctx:
                        await ctx.info(f"Found {len(groups)} distinct values")

                    return {
                        "success": True,
                        "table_name": table_name,
                        "schema_name": schema_name,
                        "column_name": column_name,
                        "total_rows": total_rows,
                        "distinct_values": len(groups),
                        "groups": groups
                    }

        except Exception as e:
            error_message = sanitize_error_message(e)
            if ctx:
                await ctx.error(f"Failed to count by column: {error_message}")
            return {
                "success": False,
                "error": error_message,
                "table_name": table_name,
                "schema_name": schema_name,
                "column_name": column_name,
                "total_rows": 0,
                "distinct_values": 0,
                "groups": []
            }

    return count_by_column
