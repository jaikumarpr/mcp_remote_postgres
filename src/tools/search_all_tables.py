from typing import Annotated, Any
from pydantic import Field
from fastmcp import Context
from db import Database
from utils import is_valid_identifier, sanitize_error_message


def search_all_tables_tool(db: Database):
    async def search_all_tables(
        search_value: Annotated[str, Field(description="Value to search for (UUID, email, string, etc.)")],
        schema_name: Annotated[str, Field(default="public", description="Schema name (default: public)")] = "public",
        column_types: Annotated[list[str] | None, Field(default=None, description="Column types to search: 'uuid', 'text', 'varchar', 'integer'. Default: ['uuid', 'text', 'varchar']")] = None,
        exact_match: Annotated[bool, Field(default=True, description="If true, matches exactly. If false, uses ILIKE for partial matching")] = True,
        limit_per_table: Annotated[int, Field(default=10, ge=1, le=100, description="Maximum rows to return per table")] = 10,
        ctx: Context | None = None
    ) -> dict[str, Any]:
        """
        Search for a value across all tables in the schema.
        Useful for finding where a UUID, email, or other value appears in the database.
        """
        if not is_valid_identifier(schema_name):
            raise ValueError("Invalid schema name format")

        search_types = column_types or ["uuid", "character varying", "text"]

        # Map common shorthand to actual PostgreSQL types
        type_mapping = {
            "varchar": "character varying",
            "string": "character varying",
            "int": "integer",
            "bigint": "bigint",
            "uuid": "uuid",
            "text": "text",
            "integer": "integer"
        }

        normalized_types = []
        for t in search_types:
            normalized_types.append(type_mapping.get(t.lower(), t.lower()))

        if ctx:
            await ctx.info(f"Searching for '{search_value}' across all tables in {schema_name}")

        # Get all columns of the specified types
        columns_query = """
        SELECT
            table_name,
            column_name,
            data_type
        FROM information_schema.columns
        WHERE table_schema = $1
            AND data_type = ANY($2)
        ORDER BY table_name, ordinal_position
        """

        try:
            async with db.get_connection() as connection:
                async with connection.transaction(readonly=True):
                    columns = await connection.fetch(columns_query, schema_name, normalized_types)

                    if not columns:
                        return {
                            "success": True,
                            "search_value": search_value,
                            "schema_name": schema_name,
                            "message": "No searchable columns found",
                            "tables_searched": 0,
                            "total_matches": 0,
                            "results": []
                        }

                    # Group columns by table
                    tables_columns = {}
                    for col in columns:
                        table = col['table_name']
                        if table not in tables_columns:
                            tables_columns[table] = []
                        tables_columns[table].append({
                            "name": col['column_name'],
                            "type": col['data_type']
                        })

                    results = []
                    total_matches = 0

                    for table_name, cols in tables_columns.items():
                        # Build search conditions for this table
                        conditions = []
                        for col in cols:
                            col_name = f'"{col["name"]}"'
                            if col["type"] == "uuid":
                                # For UUID, try exact match only
                                try:
                                    # Validate it's a valid UUID format
                                    conditions.append(f"{col_name}::text = $1")
                                except Exception:
                                    continue
                            elif exact_match:
                                conditions.append(f"{col_name}::text = $1")
                            else:
                                conditions.append(f"{col_name}::text ILIKE $1")

                        if not conditions:
                            continue

                        where_clause = " OR ".join(conditions)
                        search_param = search_value if exact_match else f"%{search_value}%"

                        search_query = f"""
                        SELECT * FROM "{schema_name}"."{table_name}"
                        WHERE {where_clause}
                        LIMIT {limit_per_table}
                        """

                        try:
                            rows = await connection.fetch(search_query, search_param)

                            if rows:
                                # Find which columns matched
                                matched_columns = []
                                for col in cols:
                                    for row in rows:
                                        val = row.get(col["name"])
                                        if val is not None:
                                            val_str = str(val)
                                            if exact_match and val_str == search_value:
                                                if col["name"] not in matched_columns:
                                                    matched_columns.append(col["name"])
                                            elif not exact_match and search_value.lower() in val_str.lower():
                                                if col["name"] not in matched_columns:
                                                    matched_columns.append(col["name"])

                                # Convert rows to dicts with serializable values
                                row_data = []
                                for row in rows:
                                    row_dict = {}
                                    for key, value in row.items():
                                        if hasattr(value, 'isoformat'):
                                            row_dict[key] = value.isoformat()
                                        elif isinstance(value, (bytes, bytearray)):
                                            row_dict[key] = f"<binary: {len(value)} bytes>"
                                        else:
                                            row_dict[key] = value
                                    row_data.append(row_dict)

                                results.append({
                                    "table_name": table_name,
                                    "matched_columns": matched_columns,
                                    "row_count": len(rows),
                                    "rows": row_data
                                })
                                total_matches += len(rows)

                        except Exception as e:
                            # Skip tables that fail (e.g., permission issues)
                            if ctx:
                                await ctx.warning(f"Skipped {table_name}: {str(e)[:50]}")
                            continue

                    if ctx:
                        await ctx.info(f"Found {total_matches} matches in {len(results)} tables")

                    return {
                        "success": True,
                        "search_value": search_value,
                        "schema_name": schema_name,
                        "exact_match": exact_match,
                        "tables_searched": len(tables_columns),
                        "tables_with_matches": len(results),
                        "total_matches": total_matches,
                        "results": results
                    }

        except Exception as e:
            error_message = sanitize_error_message(e)
            if ctx:
                await ctx.error(f"Search failed: {error_message}")
            return {
                "success": False,
                "error": error_message,
                "search_value": search_value,
                "schema_name": schema_name,
                "total_matches": 0,
                "results": []
            }

    return search_all_tables
