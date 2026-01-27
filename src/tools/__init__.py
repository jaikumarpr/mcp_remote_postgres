from .execute_query import execute_query_tool
from .get_table_schema import get_table_schema_tool
from .table_list import list_tables_tool
from .explain_query import explain_query_tool
from .get_table_stats import get_table_stats_tool
from .list_indexes import list_indexes_tool
from .get_sample_data import get_sample_data_tool
from .list_foreign_keys import list_foreign_keys_tool
from .list_slow_queries import list_slow_queries_tool
from .search_all_tables import search_all_tables_tool
from .get_table_dependencies import get_table_dependencies_tool
from .count_by_column import count_by_column_tool
from .generate_erd import generate_erd_tool
from fastmcp import FastMCP
from db import Database


def register_tools(mcp: FastMCP, db: Database):
    # Core tools
    mcp.tool(execute_query_tool(db))
    mcp.tool(get_table_schema_tool(db))
    mcp.tool(list_tables_tool(db))

    # Query analysis
    mcp.tool(explain_query_tool(db))
    mcp.tool(list_slow_queries_tool(db))

    # Database introspection
    mcp.tool(get_table_stats_tool(db))
    mcp.tool(list_indexes_tool(db))
    mcp.tool(list_foreign_keys_tool(db))
    mcp.tool(get_table_dependencies_tool(db))

    # Data exploration
    mcp.tool(get_sample_data_tool(db))
    mcp.tool(search_all_tables_tool(db))
    mcp.tool(count_by_column_tool(db))

    # Documentation
    mcp.tool(generate_erd_tool(db))


__all__ = ["register_tools"]

