from typing import Annotated, Any
from pydantic import Field
from fastmcp import Context
from db import Database
from utils import is_valid_identifier, sanitize_error_message


def get_table_stats_tool(db: Database):
    async def get_table_stats(
        table_name: Annotated[str | None, Field(default=None, description="Specific table name to get stats for (optional, returns all tables if not specified)")] = None,
        schema_name: Annotated[str, Field(default="public", description="Schema name (default: public)")] = "public",
        ctx: Context | None = None
    ) -> dict[str, Any]:
        """
        Get table statistics including row counts, table sizes, and dead tuples.
        Useful for understanding database health and identifying tables that need maintenance.
        """
        if table_name and not is_valid_identifier(table_name):
            raise ValueError("Invalid table name format")

        if not is_valid_identifier(schema_name):
            raise ValueError("Invalid schema name format")

        if ctx:
            if table_name:
                await ctx.info(f"Getting stats for table: {schema_name}.{table_name}")
            else:
                await ctx.info(f"Getting stats for all tables in schema: {schema_name}")

        query = """
        SELECT
            s.relname as table_name,
            s.n_live_tup as row_count,
            s.n_dead_tup as dead_tuples,
            s.n_mod_since_analyze as modifications_since_analyze,
            s.last_vacuum,
            s.last_autovacuum,
            s.last_analyze,
            s.last_autoanalyze,
            pg_size_pretty(pg_total_relation_size(c.oid)) as total_size,
            pg_size_pretty(pg_relation_size(c.oid)) as table_size,
            pg_size_pretty(pg_indexes_size(c.oid)) as index_size,
            pg_total_relation_size(c.oid) as total_size_bytes
        FROM pg_stat_user_tables s
        JOIN pg_class c ON c.relname = s.relname
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = $1
        """

        params = [schema_name]

        if table_name:
            query += " AND s.relname = $2"
            params.append(table_name)

        query += " ORDER BY pg_total_relation_size(c.oid) DESC"

        try:
            async with db.get_connection() as connection:
                async with connection.transaction(readonly=True):
                    rows = await connection.fetch(query, *params)

                    if table_name and not rows:
                        return {
                            "success": False,
                            "error": "Table not found",
                            "schema_name": schema_name,
                            "table_name": table_name,
                            "stats": []
                        }

                    stats = []
                    for row in rows:
                        stat = {
                            "table_name": row['table_name'],
                            "row_count": row['row_count'],
                            "dead_tuples": row['dead_tuples'],
                            "modifications_since_analyze": row['modifications_since_analyze'],
                            "total_size": row['total_size'],
                            "table_size": row['table_size'],
                            "index_size": row['index_size'],
                            "total_size_bytes": row['total_size_bytes'],
                            "last_vacuum": row['last_vacuum'].isoformat() if row['last_vacuum'] else None,
                            "last_autovacuum": row['last_autovacuum'].isoformat() if row['last_autovacuum'] else None,
                            "last_analyze": row['last_analyze'].isoformat() if row['last_analyze'] else None,
                            "last_autoanalyze": row['last_autoanalyze'].isoformat() if row['last_autoanalyze'] else None
                        }
                        stats.append(stat)

                    if ctx:
                        await ctx.info(f"Retrieved stats for {len(stats)} tables")

                    return {
                        "success": True,
                        "schema_name": schema_name,
                        "table_count": len(stats),
                        "stats": stats
                    }

        except Exception as e:
            error_message = sanitize_error_message(e)
            if ctx:
                await ctx.error(f"Failed to get table stats: {error_message}")
            return {
                "success": False,
                "error": error_message,
                "schema_name": schema_name,
                "table_count": 0,
                "stats": []
            }

    return get_table_stats
