"""
Database connection utilities for LOS PostgreSQL database.
"""

import psycopg2
from psycopg2 import pool
from typing import Any
from config import get_db_config


# Connection pool (optional, for better performance)
_connection_pool = None


def get_connection():
    """
    Create and return a PostgreSQL database connection.

    Returns:
        psycopg2 connection object

    Raises:
        Exception if connection fails
    """
    try:
        db_config = get_db_config()

        conn = psycopg2.connect(
            host=db_config["host"],
            port=db_config["port"],
            database=db_config["database"],
            user=db_config["user"],
            password=db_config["password"],
            connect_timeout=10,
            options=f'-c search_path={",".join(db_config["schemas"])}'
        )

        return conn

    except psycopg2.OperationalError as e:
        raise Exception(
            f"Failed to connect to PostgreSQL database: {str(e)}. "
            f"Please check your .env configuration and ensure the database is accessible."
        )
    except Exception as e:
        raise Exception(f"Database connection error: {str(e)}")


def execute_query(query: str, params: tuple = None, fetch_results: bool = True):
    """
    Execute a SQL query and return results.

    Args:
        query: SQL query string
        params: Query parameters (optional)
        fetch_results: Whether to fetch and return results

    Returns:
        List of dictionaries (if fetch_results=True) or None

    Raises:
        Exception if query execution fails
    """
    conn = None
    cursor = None

    try:
        conn = get_connection()
        cursor = conn.cursor()

        # Execute query
        if params:
            cursor.execute(query, params)
        else:
            cursor.execute(query)

        if fetch_results:
            # Get column names
            columns = [desc[0] for desc in cursor.description]

            # Fetch all rows
            rows = cursor.fetchall()

            # Convert to list of dictionaries
            results = [dict(zip(columns, row)) for row in rows]

            return results
        else:
            conn.commit()
            return None

    except Exception as e:
        if conn:
            conn.rollback()
        raise Exception(f"Query execution failed: {str(e)}")

    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()
