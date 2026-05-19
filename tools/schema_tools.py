"""
Schema discovery tools for LOS database.
"""

import re
from typing import Any
from claude_agent_sdk import tool
from .db import get_connection


@tool(
    "discover_schema",
    "Discover the full database schema including all tables, columns, types, and keys across all configured schemas (los, reports, master, dataplatform). Use this at the start of a session to understand available data.",
    {}
)
async def discover_schema(args: dict[str, Any]) -> dict[str, Any]:
    """
    Discover full schema across all configured schemas.

    Returns detailed information about tables, columns, data types, and keys.
    """
    conn = None
    cursor = None

    try:
        conn = get_connection()
        cursor = conn.cursor()

        # Get all tables across configured schemas
        cursor.execute("""
            SELECT
                table_schema,
                table_name,
                table_type
            FROM information_schema.tables
            WHERE table_schema IN ('los', 'reports', 'master', 'dataplatform')
            ORDER BY table_schema, table_name
        """)

        tables = cursor.fetchall()

        schema_info = []

        for table_schema, table_name, table_type in tables:
            # Get columns for this table
            cursor.execute("""
                SELECT
                    column_name,
                    data_type,
                    is_nullable,
                    column_default,
                    character_maximum_length
                FROM information_schema.columns
                WHERE table_schema = %s AND table_name = %s
                ORDER BY ordinal_position
            """, (table_schema, table_name))

            columns = cursor.fetchall()

            # Get primary keys
            cursor.execute("""
                SELECT a.attname
                FROM pg_index i
                JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)
                WHERE i.indrelid = %s::regclass AND i.indisprimary
            """, (f"{table_schema}.{table_name}",))

            pk_result = cursor.fetchall()
            primary_keys = [row[0] for row in pk_result] if pk_result else []

            # Get foreign keys
            cursor.execute("""
                SELECT
                    kcu.column_name,
                    ccu.table_schema AS foreign_table_schema,
                    ccu.table_name AS foreign_table_name,
                    ccu.column_name AS foreign_column_name
                FROM information_schema.table_constraints AS tc
                JOIN information_schema.key_column_usage AS kcu
                    ON tc.constraint_name = kcu.constraint_name
                    AND tc.table_schema = kcu.table_schema
                JOIN information_schema.constraint_column_usage AS ccu
                    ON ccu.constraint_name = tc.constraint_name
                    AND ccu.table_schema = tc.table_schema
                WHERE tc.constraint_type = 'FOREIGN KEY'
                    AND tc.table_schema = %s
                    AND tc.table_name = %s
            """, (table_schema, table_name))

            foreign_keys = cursor.fetchall()

            table_info = {
                "schema": table_schema,
                "table": table_name,
                "type": table_type,
                "columns": [
                    {
                        "name": col[0],
                        "type": col[1],
                        "nullable": col[2] == "YES",
                        "default": col[3],
                        "max_length": col[4]
                    }
                    for col in columns
                ],
                "primary_keys": primary_keys,
                "foreign_keys": [
                    {
                        "column": fk[0],
                        "references": f"{fk[1]}.{fk[2]}({fk[3]})"
                    }
                    for fk in foreign_keys
                ]
            }

            schema_info.append(table_info)

        # Format output
        output = "# LOS Database Schema\n\n"

        # Group by schema
        schemas = {}
        for table in schema_info:
            schema_name = table["schema"]
            if schema_name not in schemas:
                schemas[schema_name] = []
            schemas[schema_name].append(table)

        for schema_name, tables in schemas.items():
            output += f"## Schema: {schema_name}\n\n"

            for table in tables:
                output += f"### {table['table']} ({table['type']})\n\n"

                if table["primary_keys"]:
                    output += f"**Primary Key(s):** {', '.join(table['primary_keys'])}\n\n"

                if table["foreign_keys"]:
                    output += "**Foreign Keys:**\n"
                    for fk in table["foreign_keys"]:
                        output += f"- {fk['column']} → {fk['references']}\n"
                    output += "\n"

                output += "**Columns:**\n\n"
                output += "| Column | Type | Nullable | Default | Max Length |\n"
                output += "|--------|------|----------|---------|------------|\n"

                for col in table["columns"]:
                    nullable = "Yes" if col["nullable"] else "No"
                    default = col["default"] if col["default"] else "-"
                    max_len = str(col["max_length"]) if col["max_length"] else "-"
                    output += f"| {col['name']} | {col['type']} | {nullable} | {default} | {max_len} |\n"

                output += "\n"

        return {
            "content": [{"type": "text", "text": output}]
        }

    except Exception as e:
        return {
            "content": [{"type": "text", "text": f"Error discovering schema: {str(e)}"}],
            "is_error": True
        }
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


@tool(
    "list_tables",
    "List all tables in the LOS database across configured schemas (los, reports, master, dataplatform). Lightweight alternative to discover_schema when you just need table names.",
    {}
)
async def list_tables(args: dict[str, Any]) -> dict[str, Any]:
    """
    List all tables across configured schemas.
    """
    conn = None
    cursor = None

    try:
        conn = get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                table_schema,
                table_name,
                table_type
            FROM information_schema.tables
            WHERE table_schema IN ('los', 'reports', 'master', 'dataplatform')
            ORDER BY table_schema, table_name
        """)

        tables = cursor.fetchall()

        output = "# LOS Database Tables\n\n"

        current_schema = None
        for table_schema, table_name, table_type in tables:
            if current_schema != table_schema:
                current_schema = table_schema
                output += f"\n## Schema: {current_schema}\n\n"

            output += f"- **{table_name}** ({table_type})\n"

        return {
            "content": [{"type": "text", "text": output}]
        }

    except Exception as e:
        return {
            "content": [{"type": "text", "text": f"Error listing tables: {str(e)}"}],
            "is_error": True
        }
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


@tool(
    "describe_table",
    "Get detailed information about a specific table including all columns, types, and constraints. Requires 'table_name' parameter (format: 'schema.table' or just 'table').",
    {"table_name": str}
)
async def describe_table(args: dict[str, Any]) -> dict[str, Any]:
    """
    Describe a specific table in detail.

    Args:
        table_name: Name of the table (format: 'schema.table' or just 'table')
    """
    table_name = args.get("table_name", "").strip()

    if not table_name:
        return {
            "content": [{"type": "text", "text": "Error: table_name parameter is required"}],
            "is_error": True
        }

    # Validate table name to prevent SQL injection
    if not re.match(r"^[a-zA-Z0-9_\.]+$", table_name):
        return {
            "content": [{"type": "text", "text": f"Error: Invalid table name format: {table_name}"}],
            "is_error": True
        }

    conn = None
    cursor = None

    try:
        conn = get_connection()
        cursor = conn.cursor()

        # Parse schema and table name
        if "." in table_name:
            schema_name, table_only = table_name.split(".", 1)
        else:
            # Try to find the table in any configured schema
            cursor.execute("""
                SELECT table_schema
                FROM information_schema.tables
                WHERE table_name = %s
                    AND table_schema IN ('los', 'reports', 'master', 'dataplatform')
                LIMIT 1
            """, (table_name,))

            result = cursor.fetchone()
            if not result:
                return {
                    "content": [{"type": "text", "text": f"Error: Table '{table_name}' not found in configured schemas"}],
                    "is_error": True
                }

            schema_name = result[0]
            table_only = table_name

        # Get table info
        cursor.execute("""
            SELECT table_type
            FROM information_schema.tables
            WHERE table_schema = %s AND table_name = %s
        """, (schema_name, table_only))

        result = cursor.fetchone()
        if not result:
            return {
                "content": [{"type": "text", "text": f"Error: Table '{schema_name}.{table_only}' not found"}],
                "is_error": True
            }

        table_type = result[0]

        # Get columns
        cursor.execute("""
            SELECT
                column_name,
                data_type,
                is_nullable,
                column_default,
                character_maximum_length
            FROM information_schema.columns
            WHERE table_schema = %s AND table_name = %s
            ORDER BY ordinal_position
        """, (schema_name, table_only))

        columns = cursor.fetchall()

        # Get primary keys
        cursor.execute("""
            SELECT a.attname
            FROM pg_index i
            JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)
            WHERE i.indrelid = %s::regclass AND i.indisprimary
        """, (f"{schema_name}.{table_only}",))

        pk_result = cursor.fetchall()
        primary_keys = [row[0] for row in pk_result] if pk_result else []

        # Format output
        output = f"# Table: {schema_name}.{table_only}\n\n"
        output += f"**Type:** {table_type}\n\n"

        if primary_keys:
            output += f"**Primary Key(s):** {', '.join(primary_keys)}\n\n"

        output += "## Columns\n\n"
        output += "| Column | Type | Nullable | Default | Max Length |\n"
        output += "|--------|------|----------|---------|------------|\n"

        for col in columns:
            nullable = "Yes" if col[2] == "YES" else "No"
            default = col[3] if col[3] else "-"
            max_len = str(col[4]) if col[4] else "-"
            output += f"| {col[0]} | {col[1]} | {nullable} | {default} | {max_len} |\n"

        return {
            "content": [{"type": "text", "text": output}]
        }

    except Exception as e:
        return {
            "content": [{"type": "text", "text": f"Error describing table: {str(e)}"}],
            "is_error": True
        }
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()
