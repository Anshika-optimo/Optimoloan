"""
Configuration management for LOS Query Agent.

Loads environment variables from .env file and provides typed access functions.
"""

import os
from dotenv import load_dotenv
from typing import Dict, List

# Load environment variables from .env file
load_dotenv()


def get_db_config() -> Dict[str, any]:
    """
    Get PostgreSQL database configuration.

    Returns:
        Dictionary with database connection parameters
    """
    return {
        "host": os.getenv("DB_HOST", "localhost"),
        "port": int(os.getenv("DB_PORT", "5432")),
        "database": os.getenv("DB_NAME", "postgres"),
        "user": os.getenv("DB_USER", "postgres"),
        "password": os.getenv("DB_PASSWORD", ""),
        "schemas": os.getenv("DB_SCHEMAS", "los,reports,master,dataplatform").split(",")
    }


def get_query_timeout() -> int:
    """
    Get query timeout in seconds.

    Returns:
        Timeout value (default: 30 seconds)
    """
    return int(os.getenv("QUERY_TIMEOUT", "30"))


def get_max_result_rows() -> int:
    """
    Get maximum number of rows to return from queries.

    Returns:
        Max rows (default: 100)
    """
    return int(os.getenv("MAX_RESULT_ROWS", "100"))


def get_documentation_path() -> str:
    """
    Get path to documentation files.

    Returns:
        Path to documentation directory
    """
    return os.getenv("DOCUMENTATION_PATH", "./documentations")
