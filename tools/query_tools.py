"""
Query execution tools for LOS database.
"""

import re
from typing import Any
from claude_agent_sdk import tool
from .db import get_connection
from config import get_query_timeout, get_max_result_rows


# Allowed SQL query prefixes (case-insensitive)
ALLOWED_PREFIXES = re.compile(
    r"^\s*(SELECT|SHOW|DESCRIBE|DESC|EXPLAIN|WITH)\s",
    re.IGNORECASE | re.MULTILINE
)

# Forbidden SQL patterns (prevent destructive operations)
FORBIDDEN_PATTERNS = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|REPLACE|GRANT|REVOKE|EXECUTE|CALL)\b",
    re.IGNORECASE
)


@tool(
    "run_read_only_query",
    "Execute a read-only SQL query against the LOS database. Only SELECT, SHOW, DESCRIBE, EXPLAIN, and WITH queries are allowed. Query will be limited to configured max rows. Requires 'query' parameter.",
    {"query": str, "limit": int}
)
async def run_read_only_query(args: dict[str, Any]) -> dict[str, Any]:
    """
    Execute a read-only SQL query.

    Args:
        query: SQL query string (must be SELECT/SHOW/DESCRIBE/EXPLAIN/WITH)
        limit: Optional row limit (defaults to config value)

    Returns:
        Query results formatted as a table
    """
    query = args.get("query", "").strip()
    user_limit = args.get("limit")

    if not query:
        return {
            "content": [{"type": "text", "text": "Error: query parameter is required"}],
            "is_error": True
        }

    # Security check 1: Validate query starts with allowed prefix
    if not ALLOWED_PREFIXES.match(query):
        return {
            "content": [{
                "type": "text",
                "text": "Error: Only SELECT, SHOW, DESCRIBE, EXPLAIN, and WITH queries are allowed. "
                       "This database connection is read-only."
            }],
            "is_error": True
        }

    # Security check 2: Ensure no forbidden patterns
    if FORBIDDEN_PATTERNS.search(query):
        return {
            "content": [{
                "type": "text",
                "text": "Error: Query contains forbidden SQL keywords (INSERT, UPDATE, DELETE, DROP, ALTER, etc.). "
                       "Only read-only queries are permitted."
            }],
            "is_error": True
        }

    # Apply row limit
    max_rows = user_limit if user_limit else get_max_result_rows()

    # Add LIMIT if not already present (for SELECT queries)
    if query.upper().startswith("SELECT") and "LIMIT" not in query.upper():
        query = f"{query}\nLIMIT {max_rows}"

    conn = None
    cursor = None

    try:
        conn = get_connection()
        cursor = conn.cursor()

        # Set query timeout
        timeout_ms = get_query_timeout() * 1000
        cursor.execute(f"SET statement_timeout = {timeout_ms}")

        # Execute query
        cursor.execute(query)

        # Get column names
        if cursor.description:
            columns = [desc[0] for desc in cursor.description]

            # Fetch results
            rows = cursor.fetchall()
            row_count = len(rows)

            # Check if results were limited
            is_partial = row_count >= max_rows

            # Format results as markdown table
            output = f"# Query Results\n\n"
            output += f"**Rows returned:** {row_count}"

            if is_partial:
                output += f" (limited to {max_rows}; more rows may exist)"

            output += "\n\n"

            if row_count == 0:
                output += "*No results found.*\n"
            else:
                # Create markdown table
                output += "| " + " | ".join(columns) + " |\n"
                output += "|" + "|".join(["---" for _ in columns]) + "|\n"

                for row in rows:
                    formatted_row = []
                    for value in row:
                        if value is None:
                            formatted_row.append("NULL")
                        else:
                            # Handle long strings
                            str_value = str(value)
                            if len(str_value) > 100:
                                str_value = str_value[:97] + "..."
                            formatted_row.append(str_value)

                    output += "| " + " | ".join(formatted_row) + " |\n"

            return {
                "content": [{"type": "text", "text": output}]
            }
        else:
            # Query executed but no results (e.g., SHOW command)
            return {
                "content": [{"type": "text", "text": "Query executed successfully (no result set)"}]
            }

    except Exception as e:
        error_msg = str(e)

        # Parse common PostgreSQL errors
        if "timeout" in error_msg.lower() or "statement timeout" in error_msg.lower():
            return {
                "content": [{
                    "type": "text",
                    "text": f"Error: Query timed out after {get_query_timeout()} seconds. "
                           f"Try simplifying your query or adding more specific filters."
                }],
                "is_error": True
            }
        elif "does not exist" in error_msg:
            return {
                "content": [{
                    "type": "text",
                    "text": f"Error: {error_msg}\n\n"
                           f"The table or column you referenced doesn't exist. "
                           f"Use the list_tables or describe_table tools to see what's available."
                }],
                "is_error": True
            }
        elif "permission denied" in error_msg.lower():
            return {
                "content": [{
                    "type": "text",
                    "text": f"Error: Permission denied. This account has read-only access. "
                           f"Ensure your query doesn't attempt to modify data."
                }],
                "is_error": True
            }
        else:
            return {
                "content": [{
                    "type": "text",
                    "text": f"Error executing query: {error_msg}"
                }],
                "is_error": True
            }

    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()
