import re
import socket
import sqlparse


def is_valid_host(host: str) -> bool:
    """Validate host - accepts both IP addresses and hostnames."""
    try:
        socket.gethostbyname(host)
        return True
    except socket.gaierror:
        return False


def is_valid_port(port: int) -> bool:
    return 1 <= port <= 65535


def is_valid_postgres_database_url(url: str) -> bool:
    return url.startswith(('postgresql://', 'postgres://'))


def is_valid_identifier(name: str) -> bool:
    """
    Validate PostgreSQL identifier (schema/table names).
    Allows alphanumeric characters and underscores, must start with letter or underscore.
    """
    return bool(re.match(r'^[a-zA-Z_][a-zA-Z0-9_]*$', name)) and len(name) <= 63


def is_safe_select_query(query: str) -> tuple[bool, str]:
    """
    Validate that a query is a safe SELECT statement.
    Returns (is_safe, error_message).
    """
    if not query or not query.strip():
        return False, "Query cannot be empty"

    try:
        parsed = sqlparse.parse(query)
    except Exception:
        return False, "Failed to parse query"

    if len(parsed) == 0:
        return False, "No valid SQL statement found"

    if len(parsed) > 1:
        return False, "Multiple statements not allowed"

    stmt = parsed[0]
    stmt_type = stmt.get_type()

    if stmt_type != 'SELECT':
        return False, f"Only SELECT statements allowed, got: {stmt_type or 'UNKNOWN'}"

    query_upper = query.upper()

    dangerous_keywords = [
        'INTO OUTFILE', 'INTO DUMPFILE', 'LOAD_FILE',
        'EXEC ', 'EXECUTE ', 'XP_', 'SP_',
    ]
    for keyword in dangerous_keywords:
        if keyword in query_upper:
            return False, f"Potentially dangerous keyword detected: {keyword.strip()}"

    return True, ""


def sanitize_error_message(error: Exception) -> str:
    """
    Sanitize error messages to avoid leaking sensitive information.
    """
    error_str = str(error)

    sensitive_patterns = [
        (r'password[=:][^\s]+', 'password=***'),
        (r'postgresql://[^@]+@', 'postgresql://***@'),
        (r'postgres://[^@]+@', 'postgres://***@'),
    ]

    for pattern, replacement in sensitive_patterns:
        error_str = re.sub(pattern, replacement, error_str, flags=re.IGNORECASE)

    return error_str
