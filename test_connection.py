#!/usr/bin/env python3
"""
Test database connection and list available tables
"""

import sys
sys.path.insert(0, '/home/murari/Desktop/experiments/claude-skills/los-query-agent')

from tools.db import get_connection

def test_connection():
    """Test database connection and list tables"""
    conn = None
    cursor = None

    try:
        conn = get_connection()
        cursor = conn.cursor()

        # Check which schemas exist
        print("\nAvailable schemas:")
        cursor.execute("""
            SELECT schema_name
            FROM information_schema.schemata
            WHERE schema_name NOT IN ('pg_catalog', 'information_schema')
            ORDER BY schema_name
        """)
        schemas = cursor.fetchall()
        for schema in schemas:
            print(f"  - {schema[0]}")

        # List tables in los schema (if it exists)
        print("\nTables in 'los' schema:")
        cursor.execute("""
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'los'
            ORDER BY table_name
        """)
        tables = cursor.fetchall()
        if tables:
            for table in tables:
                print(f"  - {table[0]}")
        else:
            print("  (no tables or schema doesn't exist)")

        # List all tables across common schemas
        print("\nAll tables in configured schemas:")
        cursor.execute("""
            SELECT table_schema, table_name
            FROM information_schema.tables
            WHERE table_schema IN ('los', 'reports', 'master', 'dataplatform', 'public')
            ORDER BY table_schema, table_name
        """)
        all_tables = cursor.fetchall()
        for schema, table in all_tables:
            print(f"  - {schema}.{table}")

    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

if __name__ == "__main__":
    test_connection()
