from typing import Annotated, Any
from pydantic import Field
from fastmcp import Context
from db import Database
from utils import is_valid_identifier, sanitize_error_message


def get_table_dependencies_tool(db: Database):
    async def get_table_dependencies(
        table_name: Annotated[str, Field(description="Table name to analyze dependencies for")],
        schema_name: Annotated[str, Field(default="public", description="Schema name (default: public)")] = "public",
        direction: Annotated[str, Field(default="both", description="Direction: 'incoming' (tables that reference this), 'outgoing' (tables this references), or 'both'")] = "both",
        ctx: Context | None = None
    ) -> dict[str, Any]:
        """
        Get table dependencies showing what tables reference this table and what tables this table references.
        Essential for understanding impact before migrations or schema changes.
        """
        if not is_valid_identifier(table_name):
            raise ValueError("Invalid table name format")

        if not is_valid_identifier(schema_name):
            raise ValueError("Invalid schema name format")

        if direction not in ["incoming", "outgoing", "both"]:
            raise ValueError("Direction must be 'incoming', 'outgoing', or 'both'")

        if ctx:
            await ctx.info(f"Getting dependencies for table: {schema_name}.{table_name}")

        # Tables that reference this table (incoming)
        incoming_query = """
        SELECT
            tc.table_name as source_table,
            kcu.column_name as source_column,
            ccu.column_name as target_column,
            tc.constraint_name,
            rc.delete_rule as on_delete,
            rc.update_rule as on_update
        FROM information_schema.table_constraints tc
        JOIN information_schema.key_column_usage kcu
            ON tc.constraint_name = kcu.constraint_name
            AND tc.table_schema = kcu.table_schema
        JOIN information_schema.constraint_column_usage ccu
            ON ccu.constraint_name = tc.constraint_name
        JOIN information_schema.referential_constraints rc
            ON tc.constraint_name = rc.constraint_name
        WHERE tc.constraint_type = 'FOREIGN KEY'
            AND ccu.table_schema = $1
            AND ccu.table_name = $2
        ORDER BY tc.table_name
        """

        # Tables that this table references (outgoing)
        outgoing_query = """
        SELECT
            ccu.table_name as target_table,
            kcu.column_name as source_column,
            ccu.column_name as target_column,
            tc.constraint_name,
            rc.delete_rule as on_delete,
            rc.update_rule as on_update
        FROM information_schema.table_constraints tc
        JOIN information_schema.key_column_usage kcu
            ON tc.constraint_name = kcu.constraint_name
            AND tc.table_schema = kcu.table_schema
        JOIN information_schema.constraint_column_usage ccu
            ON ccu.constraint_name = tc.constraint_name
        JOIN information_schema.referential_constraints rc
            ON tc.constraint_name = rc.constraint_name
        WHERE tc.constraint_type = 'FOREIGN KEY'
            AND tc.table_schema = $1
            AND tc.table_name = $2
        ORDER BY ccu.table_name
        """

        try:
            async with db.get_connection() as connection:
                async with connection.transaction(readonly=True):
                    incoming = []
                    outgoing = []

                    if direction in ["incoming", "both"]:
                        rows = await connection.fetch(incoming_query, schema_name, table_name)
                        for row in rows:
                            incoming.append({
                                "table": row['source_table'],
                                "column": row['source_column'],
                                "references_column": row['target_column'],
                                "constraint_name": row['constraint_name'],
                                "on_delete": row['on_delete'],
                                "on_update": row['on_update']
                            })

                    if direction in ["outgoing", "both"]:
                        rows = await connection.fetch(outgoing_query, schema_name, table_name)
                        for row in rows:
                            outgoing.append({
                                "table": row['target_table'],
                                "column": row['source_column'],
                                "references_column": row['target_column'],
                                "constraint_name": row['constraint_name'],
                                "on_delete": row['on_delete'],
                                "on_update": row['on_update']
                            })

                    # Generate impact summary
                    impact_summary = []
                    if incoming:
                        cascade_deletes = [i for i in incoming if i['on_delete'] == 'CASCADE']
                        restrict_deletes = [i for i in incoming if i['on_delete'] in ['RESTRICT', 'NO ACTION']]

                        if cascade_deletes:
                            impact_summary.append(f"Deleting rows will CASCADE to {len(cascade_deletes)} table(s): {', '.join(set(i['table'] for i in cascade_deletes))}")
                        if restrict_deletes:
                            impact_summary.append(f"Deleting rows may be BLOCKED by {len(restrict_deletes)} table(s): {', '.join(set(i['table'] for i in restrict_deletes))}")

                    if ctx:
                        await ctx.info(f"Found {len(incoming)} incoming and {len(outgoing)} outgoing dependencies")

                    return {
                        "success": True,
                        "table_name": table_name,
                        "schema_name": schema_name,
                        "incoming_count": len(incoming),
                        "outgoing_count": len(outgoing),
                        "incoming": incoming,
                        "outgoing": outgoing,
                        "impact_summary": impact_summary
                    }

        except Exception as e:
            error_message = sanitize_error_message(e)
            if ctx:
                await ctx.error(f"Failed to get dependencies: {error_message}")
            return {
                "success": False,
                "error": error_message,
                "table_name": table_name,
                "schema_name": schema_name,
                "incoming_count": 0,
                "outgoing_count": 0,
                "incoming": [],
                "outgoing": [],
                "impact_summary": []
            }

    return get_table_dependencies
