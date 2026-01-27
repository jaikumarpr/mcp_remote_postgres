from typing import Annotated, Any
from pydantic import Field
from fastmcp import Context
from db import Database
from utils import is_valid_identifier, sanitize_error_message


def get_sample_data_tool(db: Database):
    async def get_sample_data(
        table_name: Annotated[str, Field(description="Name of the table to sample data from")],
        schema_name: Annotated[str, Field(default="public", description="Schema name (default: public)")] = "public",
        limit: Annotated[int, Field(default=5, ge=1, le=100, description="Number of rows to return (1-100, default: 5)")] = 5,
        order_by: Annotated[str | None, Field(default=None, description="Column to order by (e.g., 'created_at DESC'). If not specified, returns arbitrary rows.")] = None,
        ctx: Context | None = None
    ) -> dict[str, Any]:
        """
        Get sample rows from a table to understand data patterns.
        Useful for exploring table contents and verifying data structures.
        """
        if not is_valid_identifier(table_name):
            raise ValueError("Invalid table name format")

        if not is_valid_identifier(schema_name):
            raise ValueError("Invalid schema name format")

        if order_by:
            parts = order_by.split()
            column_name = parts[0]
            if not is_valid_identifier(column_name):
                raise ValueError("Invalid column name in order_by")
            if len(parts) > 1 and parts[1].upper() not in ('ASC', 'DESC'):
                raise ValueError("Invalid sort direction in order_by (use ASC or DESC)")

        if ctx:
            await ctx.info(f"Getting sample data from: {schema_name}.{table_name}")

        qualified_table = f'"{schema_name}"."{table_name}"'

        query = f"SELECT * FROM {qualified_table}"

        if order_by:
            parts = order_by.split()
            column_name = parts[0]
            direction = parts[1].upper() if len(parts) > 1 else "ASC"
            query += f' ORDER BY "{column_name}" {direction}'

        query += f" LIMIT {limit}"

        try:
            async with db.get_connection() as connection:
                async with connection.transaction(readonly=True):
                    rows = await connection.fetch(query)

                    results = []
                    columns = []

                    for row in rows:
                        row_dict = {}
                        for key, value in row.items():
                            if not columns or key not in columns:
                                columns.append(key)
                            if hasattr(value, 'isoformat'):
                                row_dict[key] = value.isoformat()
                            elif isinstance(value, (bytes, bytearray)):
                                row_dict[key] = f"<binary: {len(value)} bytes>"
                            else:
                                row_dict[key] = value
                        results.append(row_dict)

                    if ctx:
                        await ctx.info(f"Retrieved {len(results)} sample rows")

                    return {
                        "success": True,
                        "table_name": table_name,
                        "schema_name": schema_name,
                        "columns": columns,
                        "row_count": len(results),
                        "data": results
                    }

        except Exception as e:
            error_message = sanitize_error_message(e)
            if ctx:
                await ctx.error(f"Failed to get sample data: {error_message}")
            return {
                "success": False,
                "error": error_message,
                "table_name": table_name,
                "schema_name": schema_name,
                "columns": [],
                "row_count": 0,
                "data": []
            }

    return get_sample_data
