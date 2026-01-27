from typing import Annotated, Any
from pydantic import Field
from fastmcp import Context
from db import Database
from utils import is_valid_identifier, sanitize_error_message


def list_foreign_keys_tool(db: Database):
    async def list_foreign_keys(
        table_name: Annotated[str | None, Field(default=None, description="Filter by specific table name (optional)")] = None,
        schema_name: Annotated[str, Field(default="public", description="Schema name (default: public)")] = "public",
        ctx: Context | None = None
    ) -> dict[str, Any]:
        """
        List all foreign key relationships in the database.
        Shows source table/column, target table/column, and ON DELETE/UPDATE actions.
        Useful for understanding table relationships before migrations.
        """
        if table_name and not is_valid_identifier(table_name):
            raise ValueError("Invalid table name format")

        if not is_valid_identifier(schema_name):
            raise ValueError("Invalid schema name format")

        if ctx:
            if table_name:
                await ctx.info(f"Listing foreign keys for table: {schema_name}.{table_name}")
            else:
                await ctx.info(f"Listing all foreign keys in schema: {schema_name}")

        query = """
        SELECT
            tc.constraint_name,
            tc.table_name as source_table,
            kcu.column_name as source_column,
            ccu.table_schema as target_schema,
            ccu.table_name as target_table,
            ccu.column_name as target_column,
            rc.update_rule as on_update,
            rc.delete_rule as on_delete
        FROM information_schema.table_constraints tc
        JOIN information_schema.key_column_usage kcu
            ON tc.constraint_name = kcu.constraint_name
            AND tc.table_schema = kcu.table_schema
        JOIN information_schema.constraint_column_usage ccu
            ON ccu.constraint_name = tc.constraint_name
            AND ccu.table_schema = tc.table_schema
        JOIN information_schema.referential_constraints rc
            ON tc.constraint_name = rc.constraint_name
            AND tc.table_schema = rc.constraint_schema
        WHERE tc.constraint_type = 'FOREIGN KEY'
            AND tc.table_schema = $1
        """

        params = [schema_name]

        if table_name:
            query += " AND (tc.table_name = $2 OR ccu.table_name = $2)"
            params.append(table_name)

        query += " ORDER BY tc.table_name, kcu.column_name"

        try:
            async with db.get_connection() as connection:
                async with connection.transaction(readonly=True):
                    rows = await connection.fetch(query, *params)

                    foreign_keys = []
                    for row in rows:
                        fk_info = {
                            "constraint_name": row['constraint_name'],
                            "source_table": row['source_table'],
                            "source_column": row['source_column'],
                            "target_schema": row['target_schema'],
                            "target_table": row['target_table'],
                            "target_column": row['target_column'],
                            "on_update": row['on_update'],
                            "on_delete": row['on_delete']
                        }
                        foreign_keys.append(fk_info)

                    if ctx:
                        await ctx.info(f"Found {len(foreign_keys)} foreign key relationships")

                    return {
                        "success": True,
                        "schema_name": schema_name,
                        "table_name": table_name,
                        "foreign_key_count": len(foreign_keys),
                        "foreign_keys": foreign_keys
                    }

        except Exception as e:
            error_message = sanitize_error_message(e)
            if ctx:
                await ctx.error(f"Failed to list foreign keys: {error_message}")
            return {
                "success": False,
                "error": error_message,
                "schema_name": schema_name,
                "table_name": table_name,
                "foreign_key_count": 0,
                "foreign_keys": []
            }

    return list_foreign_keys
