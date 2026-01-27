from typing import Annotated, Any
from pydantic import Field
from fastmcp import Context
from db import Database
from utils import is_valid_identifier, sanitize_error_message


def list_indexes_tool(db: Database):
    async def list_indexes(
        table_name: Annotated[str | None, Field(default=None, description="Specific table name to list indexes for (optional, returns all indexes if not specified)")] = None,
        schema_name: Annotated[str, Field(default="public", description="Schema name (default: public)")] = "public",
        ctx: Context | None = None
    ) -> dict[str, Any]:
        """
        List all indexes in the schema or for a specific table.
        Includes index type, columns, uniqueness, and size information.
        """
        if table_name and not is_valid_identifier(table_name):
            raise ValueError("Invalid table name format")

        if not is_valid_identifier(schema_name):
            raise ValueError("Invalid schema name format")

        if ctx:
            if table_name:
                await ctx.info(f"Listing indexes for table: {schema_name}.{table_name}")
            else:
                await ctx.info(f"Listing all indexes in schema: {schema_name}")

        query = """
        SELECT
            i.relname as index_name,
            t.relname as table_name,
            ix.indisunique as is_unique,
            ix.indisprimary as is_primary,
            am.amname as index_type,
            pg_size_pretty(pg_relation_size(i.oid)) as index_size,
            pg_relation_size(i.oid) as index_size_bytes,
            array_agg(a.attname ORDER BY array_position(ix.indkey, a.attnum)) as columns,
            pg_get_indexdef(ix.indexrelid) as index_definition
        FROM pg_index ix
        JOIN pg_class i ON i.oid = ix.indexrelid
        JOIN pg_class t ON t.oid = ix.indrelid
        JOIN pg_namespace n ON n.oid = t.relnamespace
        JOIN pg_am am ON am.oid = i.relam
        JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = ANY(ix.indkey)
        WHERE n.nspname = $1
        """

        params = [schema_name]

        if table_name:
            query += " AND t.relname = $2"
            params.append(table_name)

        query += """
        GROUP BY i.relname, t.relname, ix.indisunique, ix.indisprimary, am.amname, i.oid, ix.indexrelid
        ORDER BY t.relname, i.relname
        """

        try:
            async with db.get_connection() as connection:
                async with connection.transaction(readonly=True):
                    rows = await connection.fetch(query, *params)

                    indexes = []
                    for row in rows:
                        index_info = {
                            "index_name": row['index_name'],
                            "table_name": row['table_name'],
                            "columns": list(row['columns']),
                            "is_unique": row['is_unique'],
                            "is_primary": row['is_primary'],
                            "index_type": row['index_type'],
                            "index_size": row['index_size'],
                            "index_size_bytes": row['index_size_bytes'],
                            "definition": row['index_definition']
                        }
                        indexes.append(index_info)

                    if ctx:
                        await ctx.info(f"Found {len(indexes)} indexes")

                    return {
                        "success": True,
                        "schema_name": schema_name,
                        "table_name": table_name,
                        "index_count": len(indexes),
                        "indexes": indexes
                    }

        except Exception as e:
            error_message = sanitize_error_message(e)
            if ctx:
                await ctx.error(f"Failed to list indexes: {error_message}")
            return {
                "success": False,
                "error": error_message,
                "schema_name": schema_name,
                "table_name": table_name,
                "index_count": 0,
                "indexes": []
            }

    return list_indexes
