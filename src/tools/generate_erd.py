from typing import Annotated, Any
from pydantic import Field
from fastmcp import Context
from db import Database
from utils import is_valid_identifier, sanitize_error_message


def generate_erd_tool(db: Database):
    async def generate_erd(
        schema_name: Annotated[str, Field(default="public", description="Schema name (default: public)")] = "public",
        tables: Annotated[list[str] | None, Field(default=None, description="Specific tables to include (optional, includes all if not specified)")] = None,
        include_columns: Annotated[bool, Field(default=True, description="Include column details in the diagram")] = True,
        ctx: Context | None = None
    ) -> dict[str, Any]:
        """
        Generate an Entity-Relationship Diagram in Mermaid format.
        Can be rendered in GitHub, Notion, or any Mermaid-compatible viewer.
        """
        if not is_valid_identifier(schema_name):
            raise ValueError("Invalid schema name format")

        if tables:
            for table in tables:
                if not is_valid_identifier(table):
                    raise ValueError(f"Invalid table name format: {table}")

        if ctx:
            await ctx.info(f"Generating ERD for schema: {schema_name}")

        # Get tables
        tables_query = """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = $1
            AND table_type = 'BASE TABLE'
        ORDER BY table_name
        """

        # Get columns
        columns_query = """
        SELECT
            c.table_name,
            c.column_name,
            CASE
                WHEN c.data_type = 'USER-DEFINED' THEN c.udt_name
                WHEN c.data_type = 'character varying' THEN 'varchar'
                WHEN c.data_type = 'timestamp with time zone' THEN 'timestamptz'
                WHEN c.data_type = 'timestamp without time zone' THEN 'timestamp'
                ELSE c.data_type
            END as data_type,
            c.is_nullable,
            CASE WHEN pk.column_name IS NOT NULL THEN true ELSE false END as is_pk,
            CASE WHEN fk.column_name IS NOT NULL THEN true ELSE false END as is_fk
        FROM information_schema.columns c
        LEFT JOIN (
            SELECT kcu.table_name, kcu.column_name
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
                ON tc.constraint_name = kcu.constraint_name
            WHERE tc.table_schema = $1 AND tc.constraint_type = 'PRIMARY KEY'
        ) pk ON c.table_name = pk.table_name AND c.column_name = pk.column_name
        LEFT JOIN (
            SELECT kcu.table_name, kcu.column_name
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
                ON tc.constraint_name = kcu.constraint_name
            WHERE tc.table_schema = $1 AND tc.constraint_type = 'FOREIGN KEY'
        ) fk ON c.table_name = fk.table_name AND c.column_name = fk.column_name
        WHERE c.table_schema = $1
        ORDER BY c.table_name, c.ordinal_position
        """

        # Get relationships
        relationships_query = """
        SELECT
            tc.table_name as source_table,
            kcu.column_name as source_column,
            ccu.table_name as target_table,
            ccu.column_name as target_column,
            rc.delete_rule
        FROM information_schema.table_constraints tc
        JOIN information_schema.key_column_usage kcu
            ON tc.constraint_name = kcu.constraint_name
        JOIN information_schema.constraint_column_usage ccu
            ON ccu.constraint_name = tc.constraint_name
        JOIN information_schema.referential_constraints rc
            ON tc.constraint_name = rc.constraint_name
        WHERE tc.constraint_type = 'FOREIGN KEY'
            AND tc.table_schema = $1
        ORDER BY tc.table_name
        """

        try:
            async with db.get_connection() as connection:
                async with connection.transaction(readonly=True):
                    # Get all tables
                    table_rows = await connection.fetch(tables_query, schema_name)
                    all_tables = [r['table_name'] for r in table_rows]

                    # Filter tables if specified
                    if tables:
                        all_tables = [t for t in all_tables if t in tables]

                    if not all_tables:
                        return {
                            "success": False,
                            "error": "No tables found",
                            "schema_name": schema_name,
                            "mermaid": ""
                        }

                    # Get columns
                    column_rows = await connection.fetch(columns_query, schema_name)
                    table_columns = {}
                    for row in column_rows:
                        table = row['table_name']
                        if table not in all_tables:
                            continue
                        if table not in table_columns:
                            table_columns[table] = []
                        table_columns[table].append({
                            "name": row['column_name'],
                            "type": row['data_type'],
                            "nullable": row['is_nullable'] == 'YES',
                            "is_pk": row['is_pk'],
                            "is_fk": row['is_fk']
                        })

                    # Get relationships
                    rel_rows = await connection.fetch(relationships_query, schema_name)
                    relationships = []
                    for row in rel_rows:
                        if row['source_table'] in all_tables and row['target_table'] in all_tables:
                            relationships.append({
                                "source": row['source_table'],
                                "source_col": row['source_column'],
                                "target": row['target_table'],
                                "target_col": row['target_column'],
                                "on_delete": row['delete_rule']
                            })

                    # Generate Mermaid ERD
                    mermaid_lines = ["erDiagram"]

                    # Add tables with columns
                    for table in all_tables:
                        cols = table_columns.get(table, [])
                        if include_columns and cols:
                            mermaid_lines.append(f"    {table} {{")
                            for col in cols:
                                pk_marker = "PK" if col['is_pk'] else ""
                                fk_marker = "FK" if col['is_fk'] else ""
                                markers = ",".join(filter(None, [pk_marker, fk_marker]))
                                marker_str = f" {markers}" if markers else ""
                                mermaid_lines.append(f"        {col['type']} {col['name']}{marker_str}")
                            mermaid_lines.append("    }")
                        else:
                            mermaid_lines.append(f"    {table}")

                    # Add relationships
                    for rel in relationships:
                        # Determine cardinality based on typical patterns
                        # ||--o{ means "one to zero or more"
                        # ||--|| means "one to one"
                        mermaid_lines.append(f"    {rel['target']} ||--o{{ {rel['source']} : \"{rel['source_col']}\"")

                    mermaid = "\n".join(mermaid_lines)

                    if ctx:
                        await ctx.info(f"Generated ERD with {len(all_tables)} tables and {len(relationships)} relationships")

                    return {
                        "success": True,
                        "schema_name": schema_name,
                        "table_count": len(all_tables),
                        "relationship_count": len(relationships),
                        "tables": all_tables,
                        "mermaid": mermaid
                    }

        except Exception as e:
            error_message = sanitize_error_message(e)
            if ctx:
                await ctx.error(f"Failed to generate ERD: {error_message}")
            return {
                "success": False,
                "error": error_message,
                "schema_name": schema_name,
                "mermaid": ""
            }

    return generate_erd
