#!/usr/bin/env python3
"""
LOS MCP Server — HTTP + SSE transport for the Claude.ai web interface.
======================================================================

This is a standalone entry point that sits **alongside** agent.py.
It exposes 5 MCP tools backed by a connection pool and a health-check
endpoint.  Nothing in tools/, config.py, or agent_config.py is touched.

Architecture
------------
    agent.py       ← Terminal / Claude Code  (unchanged, works today)
    mcp_server.py  ← Claude.ai web interface (this file)
    tools/         ← Shared business logic   (never modified)

Quick start
-----------
    pip install "mcp[cli]" uvicorn          # one-time
    python mcp_server.py                    # start server

Test
----
    mcp dev mcp_server.py                   # MCP Inspector (browser UI)
    curl http://localhost:8000/health       # DB connectivity check
    ngrok http 8000                         # expose HTTPS for Claude.ai
"""

import logging
import os
import re
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import uvicorn
from mcp.server.fastmcp import FastMCP
from psycopg2 import pool as pg_pool
from starlette.applications import Starlette
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from mcp.server.sse import SseServerTransport
from mcp.server.transport_security import TransportSecuritySettings

# ─────────────────────────────────────────────────────────────────────────────
# Imports from the existing codebase — these files are NEVER modified
# ─────────────────────────────────────────────────────────────────────────────
from agent_config import SYSTEM_PROMPT          # Full business-rules prompt
from config import (
    get_db_config,              # DB host/port/user/password/schemas from .env
    get_documentation_path,     # DOCUMENTATION_PATH from .env (default: ./documentations)
    get_max_result_rows,        # MAX_RESULT_ROWS from .env  (default: 100)
    get_query_timeout,          # QUERY_TIMEOUT   from .env  (default: 30 s)
)
from tools.query_tools import (
    ALLOWED_PREFIXES,           # re: SELECT / WITH / EXPLAIN / SHOW / DESCRIBE
    FORBIDDEN_PATTERNS,         # re: INSERT / UPDATE / DELETE / DROP / ALTER …
)

# ─────────────────────────────────────────────────────────────────────────────
# Logging — structured, UTC timestamps, writes to stdout
# ─────────────────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
)
log = logging.getLogger("los.mcp")

# ─────────────────────────────────────────────────────────────────────────────
# Project root — directory that contains this file.
# Used by get_documentation to locate README.md and .claude/skills/.
# ─────────────────────────────────────────────────────────────────────────────
_PROJECT_ROOT = Path(__file__).parent

# ─────────────────────────────────────────────────────────────────────────────
# Connection pool
#
# tools/db.py declares `_connection_pool = None` but never initialises it —
# every query currently opens and closes a fresh connection.  Here we create
# a real ThreadedConnectionPool so multiple Claude.ai sessions share a warm
# pool rather than each paying the TCP + TLS + auth handshake overhead.
# ─────────────────────────────────────────────────────────────────────────────
_pool: Optional[pg_pool.ThreadedConnectionPool] = None


def _init_pool() -> pg_pool.ThreadedConnectionPool:
    """
    Initialise (or return) the shared ThreadedConnectionPool.
    Called once at startup; idempotent on subsequent calls.
    """
    global _pool
    if _pool is not None:
        return _pool

    cfg = get_db_config()
    schemas_path = ",".join(cfg["schemas"])

    log.info(
        "Initialising connection pool (min=2, max=10) → %s:%s/%s  schemas=%s",
        cfg["host"], cfg["port"], cfg["database"], schemas_path,
    )

    _pool = pg_pool.ThreadedConnectionPool(
        minconn=2,
        maxconn=10,
        host=cfg["host"],
        port=cfg["port"],
        database=cfg["database"],
        user=cfg["user"],
        password=cfg["password"],
        connect_timeout=10,
        options=f"-c search_path={schemas_path}",
    )
    return _pool


@contextmanager
def _connection():
    """
    Context manager — borrow a connection from the pool and return it when
    done.  Rolls back automatically on exception so the connection stays
    clean for the next caller.

    Usage:
        with _connection() as conn:
            cur = conn.cursor()
            cur.execute(...)
            cur.close()
    """
    p = _init_pool()
    conn = p.getconn()
    try:
        yield conn
    except Exception:
        conn.rollback()
        raise
    finally:
        p.putconn(conn)


# ─────────────────────────────────────────────────────────────────────────────
# FastMCP server
#
# `instructions=_MCP_SYSTEM_PROMPT` injects the full business-rules prompt
# (SYSTEM_PROMPT from agent_config.py) PLUS mandatory pre-flight tool-call
# instructions into the MCP protocol.  Claude reads this before deciding which
# tools to call, giving Claude.ai the same quality baseline as the terminal
# agent — and forcing it to always load skills + docs before answering.
# ─────────────────────────────────────────────────────────────────────────────

# ── CHANGE 2: Mandatory pre-flight instructions ───────────────────────────
# Appended to SYSTEM_PROMPT so agent_config.py is never modified.
# Claude must call get_documentation in this exact order before every answer.
_MCP_MANDATORY_PREAMBLE = """

## ══════════════════════════════════════════════════════════════════
## MANDATORY PRE-FLIGHT — DO THIS BEFORE ANSWERING ANY QUESTION
## ══════════════════════════════════════════════════════════════════

Before answering ANY question, you MUST always call these tools first
in this exact order:

1. get_documentation("skills")
   → Loads ALL skill files: SQL querying rules, output-formatting
     standards, business-logic validation, and requirement-analysis
     guides.  These contain mandatory SQL transformations that are NOT
     visible from the schema alone.
   → Call this FIRST for every query, without exception.

2. get_documentation("readme")
   → Loads the project README: schema overview, setup context, and
     high-level data model description.
   → Call this SECOND for every query, without exception.

3. get_documentation("los001")
   → Call this IF the question involves inquiries, funnel data,
     lead counts, conversion rates, channel analysis, branch
     performance, or anything from los001_inquiry_report.

4. get_documentation("los016")
   → Call this IF the question involves disbursals, tranche data,
     sanctioned amounts, underwriting pipeline, or anything from
     los016_disbursal_report.

Never skip this pre-flight step.  Even for simple questions.
"""

_MCP_SYSTEM_PROMPT = SYSTEM_PROMPT + _MCP_MANDATORY_PREAMBLE

mcp = FastMCP("los-db", instructions=_MCP_SYSTEM_PROMPT)


# ─────────────────────────────────────────────────────────────────────────────
# Tool 1 — discover_schema
#
# SQL logic mirrors tools/schema_tools.py:discover_schema exactly.
# Connection management is replaced with the pool.
# ─────────────────────────────────────────────────────────────────────────────
@mcp.tool()
async def discover_schema() -> str:
    """
    Discover the full LOS database schema — all tables, columns, data types,
    primary keys, and foreign keys across every configured schema
    (los, reports, master, dataplatform).

    Use this at the start of a session to understand what data is available.
    For a quick table-name-only overview use list_tables instead; call
    discover_schema when you need column-level detail across multiple tables.
    """
    t0 = time.perf_counter()
    log.info("[discover_schema] invoked")

    try:
        with _connection() as conn:
            cur = conn.cursor()

            # ── All tables across configured schemas ──────────────────────
            cur.execute("""
                SELECT table_schema, table_name, table_type
                FROM   information_schema.tables
                WHERE  table_schema IN ('los', 'reports', 'master', 'dataplatform')
                ORDER  BY table_schema, table_name
            """)
            tables = cur.fetchall()

            schema_info = []
            for tbl_schema, tbl_name, tbl_type in tables:

                # Columns
                cur.execute("""
                    SELECT column_name, data_type, is_nullable,
                           column_default, character_maximum_length
                    FROM   information_schema.columns
                    WHERE  table_schema = %s AND table_name = %s
                    ORDER  BY ordinal_position
                """, (tbl_schema, tbl_name))
                columns = cur.fetchall()

                # Primary keys
                cur.execute("""
                    SELECT a.attname
                    FROM   pg_index i
                    JOIN   pg_attribute a
                           ON  a.attrelid = i.indrelid
                          AND  a.attnum   = ANY(i.indkey)
                    WHERE  i.indrelid  = %s::regclass
                      AND  i.indisprimary
                """, (f"{tbl_schema}.{tbl_name}",))
                primary_keys = [r[0] for r in cur.fetchall()]

                # Foreign keys
                cur.execute("""
                    SELECT kcu.column_name,
                           ccu.table_schema  AS foreign_schema,
                           ccu.table_name    AS foreign_table,
                           ccu.column_name   AS foreign_column
                    FROM   information_schema.table_constraints       AS tc
                    JOIN   information_schema.key_column_usage        AS kcu
                           ON  tc.constraint_name = kcu.constraint_name
                          AND  tc.table_schema    = kcu.table_schema
                    JOIN   information_schema.constraint_column_usage AS ccu
                           ON  ccu.constraint_name = tc.constraint_name
                          AND  ccu.table_schema    = tc.table_schema
                    WHERE  tc.constraint_type = 'FOREIGN KEY'
                      AND  tc.table_schema    = %s
                      AND  tc.table_name      = %s
                """, (tbl_schema, tbl_name))
                foreign_keys = [
                    {"column": r[0], "references": f"{r[1]}.{r[2]}({r[3]})"}
                    for r in cur.fetchall()
                ]

                schema_info.append({
                    "schema":       tbl_schema,
                    "table":        tbl_name,
                    "type":         tbl_type,
                    "columns": [
                        {
                            "name":       c[0],
                            "type":       c[1],
                            "nullable":   c[2] == "YES",
                            "default":    c[3],
                            "max_length": c[4],
                        }
                        for c in columns
                    ],
                    "primary_keys": primary_keys,
                    "foreign_keys": foreign_keys,
                })

            cur.close()

        # ── Format output (identical structure to the original tool) ──────
        out = "# LOS Database Schema\n\n"
        grouped: dict = {}
        for t in schema_info:
            grouped.setdefault(t["schema"], []).append(t)

        for schema_name, tbls in grouped.items():
            out += f"## Schema: {schema_name}\n\n"
            for t in tbls:
                out += f"### {t['table']} ({t['type']})\n\n"
                if t["primary_keys"]:
                    out += f"**Primary Key(s):** {', '.join(t['primary_keys'])}\n\n"
                if t["foreign_keys"]:
                    out += "**Foreign Keys:**\n"
                    for fk in t["foreign_keys"]:
                        out += f"- {fk['column']} → {fk['references']}\n"
                    out += "\n"
                out += "**Columns:**\n\n"
                out += "| Column | Type | Nullable | Default | Max Length |\n"
                out += "|--------|------|----------|---------|------------|\n"
                for c in t["columns"]:
                    out += (
                        f"| {c['name']} "
                        f"| {c['type']} "
                        f"| {'Yes' if c['nullable'] else 'No'} "
                        f"| {c['default'] or '-'} "
                        f"| {c['max_length'] or '-'} |\n"
                    )
                out += "\n"

        elapsed = time.perf_counter() - t0
        log.info("[discover_schema] done — %d tables  %.3fs", len(schema_info), elapsed)
        return out

    except Exception as exc:
        elapsed = time.perf_counter() - t0
        log.error("[discover_schema] failed  %.3fs  %s", elapsed, exc)
        return f"Error discovering schema: {exc}"


# ─────────────────────────────────────────────────────────────────────────────
# Tool 2 — list_tables
# ─────────────────────────────────────────────────────────────────────────────
@mcp.tool()
async def list_tables() -> str:
    """
    List all tables in the LOS database across the configured schemas
    (los, reports, master, dataplatform).

    Lightweight alternative to discover_schema — use this when you only need
    table names before deciding which ones to inspect in detail.
    """
    t0 = time.perf_counter()
    log.info("[list_tables] invoked")

    try:
        with _connection() as conn:
            cur = conn.cursor()
            cur.execute("""
                SELECT table_schema, table_name, table_type
                FROM   information_schema.tables
                WHERE  table_schema IN ('los', 'reports', 'master', 'dataplatform')
                ORDER  BY table_schema, table_name
            """)
            rows = cur.fetchall()
            cur.close()

        out = "# LOS Database Tables\n\n"
        cur_schema = None
        for schema, name, ttype in rows:
            if schema != cur_schema:
                cur_schema = schema
                out += f"\n## Schema: {schema}\n\n"
            out += f"- **{name}** ({ttype})\n"

        elapsed = time.perf_counter() - t0
        log.info("[list_tables] done — %d tables  %.3fs", len(rows), elapsed)
        return out

    except Exception as exc:
        elapsed = time.perf_counter() - t0
        log.error("[list_tables] failed  %.3fs  %s", elapsed, exc)
        return f"Error listing tables: {exc}"


# ─────────────────────────────────────────────────────────────────────────────
# Tool 3 — describe_table
# ─────────────────────────────────────────────────────────────────────────────
@mcp.tool()
async def describe_table(table_name: str) -> str:
    """
    Get detailed column information for a specific LOS table:
    column names, data types, nullable flags, defaults, and primary keys.

    Pass the table name as:
      • 'schema.table'  e.g. 'los.los001_inquiry_report'  ← preferred
      • 'table'         e.g. 'los001_inquiry_report'       ← auto-resolves schema

    Tip: call get_documentation(table_name) after this to get the full
    business-rules guide, quirk registry, and column LLM instructions.

    Args:
        table_name: Table identifier with optional schema prefix
    """
    t0 = time.perf_counter()
    table_name = (table_name or "").strip()
    log.info("[describe_table] invoked  table=%r", table_name)

    if not table_name:
        return "Error: table_name is required"

    # Reject anything that isn't alphanum / underscore / dot — prevents SQL injection
    if not re.match(r"^[a-zA-Z0-9_.]+$", table_name):
        return f"Error: invalid table name format: {table_name!r}"

    try:
        with _connection() as conn:
            cur = conn.cursor()

            # ── Resolve schema when not explicitly supplied ────────────────
            if "." in table_name:
                schema_name, table_only = table_name.split(".", 1)
            else:
                cur.execute("""
                    SELECT table_schema
                    FROM   information_schema.tables
                    WHERE  table_name   = %s
                      AND  table_schema IN ('los', 'reports', 'master', 'dataplatform')
                    LIMIT  1
                """, (table_name,))
                row = cur.fetchone()
                if not row:
                    return f"Error: table '{table_name}' not found in configured schemas"
                schema_name, table_only = row[0], table_name

            # ── Verify the table exists ───────────────────────────────────
            cur.execute("""
                SELECT table_type
                FROM   information_schema.tables
                WHERE  table_schema = %s AND table_name = %s
            """, (schema_name, table_only))
            row = cur.fetchone()
            if not row:
                return f"Error: '{schema_name}.{table_only}' not found"
            table_type = row[0]

            # ── Columns ───────────────────────────────────────────────────
            cur.execute("""
                SELECT column_name, data_type, is_nullable,
                       column_default, character_maximum_length
                FROM   information_schema.columns
                WHERE  table_schema = %s AND table_name = %s
                ORDER  BY ordinal_position
            """, (schema_name, table_only))
            columns = cur.fetchall()

            # ── Primary keys ──────────────────────────────────────────────
            cur.execute("""
                SELECT a.attname
                FROM   pg_index i
                JOIN   pg_attribute a
                       ON  a.attrelid = i.indrelid
                      AND  a.attnum   = ANY(i.indkey)
                WHERE  i.indrelid  = %s::regclass
                  AND  i.indisprimary
            """, (f"{schema_name}.{table_only}",))
            primary_keys = [r[0] for r in cur.fetchall()]
            cur.close()

        # ── Format ────────────────────────────────────────────────────────
        out = f"# Table: {schema_name}.{table_only}\n\n"
        out += f"**Type:** {table_type}\n\n"
        if primary_keys:
            out += f"**Primary Key(s):** {', '.join(primary_keys)}\n\n"
        out += "## Columns\n\n"
        out += "| Column | Type | Nullable | Default | Max Length |\n"
        out += "|--------|------|----------|---------|------------|\n"
        for col in columns:
            out += (
                f"| {col[0]} "
                f"| {col[1]} "
                f"| {'Yes' if col[2] == 'YES' else 'No'} "
                f"| {col[3] or '-'} "
                f"| {col[4] or '-'} |\n"
            )

        elapsed = time.perf_counter() - t0
        log.info("[describe_table] done  %s.%s  %.3fs", schema_name, table_only, elapsed)
        return out

    except Exception as exc:
        elapsed = time.perf_counter() - t0
        log.error("[describe_table] failed  %.3fs  %s", elapsed, exc)
        return f"Error describing table: {exc}"


# ─────────────────────────────────────────────────────────────────────────────
# Tool 4 — run_read_only_query
#
# ALLOWED_PREFIXES and FORBIDDEN_PATTERNS are imported directly from
# tools/query_tools.py — the exact same compiled regexes, zero duplication.
# Connection management is replaced with the pool; everything else is identical.
# ─────────────────────────────────────────────────────────────────────────────
@mcp.tool()
async def run_read_only_query(query: str, limit: int = 100) -> str:
    """
    Execute a read-only SQL query against the LOS PostgreSQL database.

    ALLOWED   : SELECT, WITH (CTEs), EXPLAIN, SHOW, DESCRIBE / DESC
    FORBIDDEN : INSERT, UPDATE, DELETE, DROP, ALTER, TRUNCATE, CREATE, GRANT …

    A LIMIT clause is automatically appended to SELECT queries that omit one,
    using either the supplied `limit` parameter or the server default (100).

    LOS business rules — always apply when writing queries:
      • Exclude copies      : is_copy_application = 'No'
      • Active pipeline     : current_status NOT LIKE '%Rejected%'
                              AND current_status != 'Disbursed-File sent to LMS'
      • Funnel entry date   : use inquiry_created_date  (NOT last_action_date)
      • Sanction date       : use first_sanction_date / latest_sanction_date
                              (NOT sanctioned_date — entirely NULL in the DB)
      • Branch grouping     : GROUP BY branch_code, branch_name
                              (NEVER branch_city alone — Bidar has two branches)
      • Whitespace quirk    : TRIM(inquiry_channel_type)
      • Distance cast       : CAST(REPLACE(distance_from_branch,' km','') AS FLOAT)
      • Dept casing         : LOWER(current_assigned_user_department)
      • Pre-application     : application_number = 'Not_generated'  (string sentinel)

    Entirely-NULL columns — do not query:
      voter_id, driving_license_no, religion,
      first_send_for_pd_date, last_pd_done_date, sanctioned_date,
      zone, psl_remarks, is_psl_applicable,
      weaker_category, weaker_subcategory, weaker_remarks,
      is_weaker_section_applicable, risk_score, risk_category,
      program, loan_type, engine_type, tentative_ltv, spoke_branch

    Args:
        query : A valid read-only SQL statement
        limit : Maximum rows to return (default 100)
    """
    t0 = time.perf_counter()
    query = (query or "").strip()
    log.info(
        "[run_read_only_query] query preview: %.120s",
        query.replace("\n", " "),
    )

    # ── Input guard ───────────────────────────────────────────────────────
    if not query:
        return "Error: query parameter is required"

    # Security gate 1 — must open with an allowed keyword
    if not ALLOWED_PREFIXES.match(query):
        log.warning("[run_read_only_query] BLOCKED — disallowed prefix")
        return (
            "Error: Only SELECT, WITH, EXPLAIN, SHOW, and DESCRIBE queries are "
            "allowed.  This connection is read-only."
        )

    # Security gate 2 — must not contain any forbidden DML / DDL keyword
    if FORBIDDEN_PATTERNS.search(query):
        log.warning("[run_read_only_query] BLOCKED — forbidden keyword in query")
        return (
            "Error: Query contains forbidden SQL keywords "
            "(INSERT, UPDATE, DELETE, DROP, ALTER, TRUNCATE, …).  "
            "Only read-only queries are permitted."
        )

    # ── Row-limit injection ───────────────────────────────────────────────
    max_rows = limit if (limit and limit > 0) else get_max_result_rows()
    if query.upper().startswith("SELECT") and "LIMIT" not in query.upper():
        query = f"{query}\nLIMIT {max_rows}"

    # ── Execute ───────────────────────────────────────────────────────────
    row_count = 0
    try:
        with _connection() as conn:
            cur = conn.cursor()

            # Enforce per-statement timeout (QUERY_TIMEOUT env var, default 30 s)
            timeout_ms = get_query_timeout() * 1000
            cur.execute(f"SET statement_timeout = {timeout_ms}")

            cur.execute(query)

            if cur.description:
                columns   = [d[0] for d in cur.description]
                rows      = cur.fetchall()
                row_count = len(rows)
                is_capped = row_count >= max_rows

                out = "# Query Results\n\n"
                out += f"**Rows returned:** {row_count}"
                if is_capped:
                    out += f" (limited to {max_rows}; more rows may exist)"
                out += "\n\n"

                if row_count == 0:
                    out += "*No results found.*\n"
                else:
                    out += "| " + " | ".join(columns) + " |\n"
                    out += "|" + "|".join(["---"] * len(columns)) + "|\n"
                    for row in rows:
                        cells = []
                        for v in row:
                            if v is None:
                                cells.append("NULL")
                            else:
                                s = str(v)
                                cells.append(s[:97] + "..." if len(s) > 100 else s)
                        out += "| " + " | ".join(cells) + " |\n"
            else:
                # SHOW / EXPLAIN / DESCRIBE with no result set
                out = "Query executed successfully (no result set returned)"

            cur.close()

        elapsed = time.perf_counter() - t0
        log.info(
            "[run_read_only_query] success  rows=%d  %.3fs",
            row_count, elapsed,
        )
        return out

    except Exception as exc:
        elapsed = time.perf_counter() - t0
        err = str(exc)
        log.error("[run_read_only_query] error  %.3fs  %s", elapsed, err)

        if "timeout" in err.lower() or "statement timeout" in err.lower():
            return (
                f"Error: Query timed out after {get_query_timeout()} seconds.  "
                "Try adding more specific filters or reducing the result set."
            )
        if "does not exist" in err:
            return (
                f"Error: {err}\n\n"
                "The referenced table or column does not exist.  "
                "Use list_tables or describe_table to see what is available."
            )
        if "permission denied" in err.lower():
            return (
                "Error: Permission denied.  This DB account is read-only.  "
                "Ensure your query does not attempt to modify data."
            )
        return f"Error executing query: {err}"


# ─────────────────────────────────────────────────────────────────────────────
# Tool 5 — get_documentation  (expanded — CHANGE 1 + CHANGE 3)
#
# Now supports four source types:
#
#   A) "readme" / "overview"
#        → reads README.md from the project root
#
#   B) "skills"
#        → reads ALL .md files under .claude/skills/ and returns them
#          concatenated with --- separators so Claude sees every skill
#          in one call
#
#   C) individual skill name  (e.g. "querying-los-data")
#        → reads all .md files inside that one skill sub-folder only
#
#   D) table documentation  (original behaviour, unchanged)
#        → "los001" / "los001_inquiry_report" / "los.los001_inquiry_report"
#          → documentations/los001_inquiry_report_documentation.md
#        → "los016" / "los016_disbursal_report" / "reports.los016_disbursal_report"
#          → documentations/los016_disbursal_report.md
#
# Logging (CHANGE 3): every call emits a prominent banner showing exactly
# which file(s) were read and how many characters were returned.
# ─────────────────────────────────────────────────────────────────────────────

# Explicit map: normalised key → filename inside DOCUMENTATION_PATH
_DOC_MAP: dict[str, str] = {
    # los schema — full names and schema-qualified names
    "los001_inquiry_report":           "los001_inquiry_report_documentation.md",
    "los.los001_inquiry_report":       "los001_inquiry_report_documentation.md",
    # reports schema
    "los016_disbursal_report":         "los016_disbursal_report.md",
    "reports.los016_disbursal_report": "los016_disbursal_report.md",
}

# Short-alias map: "los001" → canonical key in _DOC_MAP
_DOC_ALIAS_MAP: dict[str, str] = {
    "los001": "los001_inquiry_report",
    "los016": "los016_disbursal_report",
}

# Resolved path to .claude/skills/ relative to the project root
_SKILLS_ROOT = _PROJECT_ROOT / ".claude" / "skills"


@mcp.tool()
async def get_documentation(table_name: str) -> str:
    """
    Return full markdown documentation for a LOS table, the project README,
    or all skill guides — depending on the argument passed.

    ── Special keywords ──────────────────────────────────────────────────────
      "readme"   / "overview"
          Returns README.md (project overview, schema summary, quick-start).

      "skills"
          Returns ALL skill .md files under .claude/skills/ concatenated into
          one response.  Always call this before writing any SQL query — the
          skills contain mandatory column transformations and output rules.

      "<skill-name>"   e.g. "querying-los-data", "formatting-los-output"
          Returns all .md files for that specific skill folder only.

    ── Table documentation ───────────────────────────────────────────────────
      "los001"  /  "los001_inquiry_report"  /  "los.los001_inquiry_report"
          Full column registry, 14 quirk entries, lifecycle diagram, and
          NULL-column blocklist for the inquiry / funnel table.

      "los016"  /  "los016_disbursal_report"  /  "reports.los016_disbursal_report"
          Full column registry, stage-status map, and retention rules for
          the disbursal / underwriting pipeline table.

    Always call get_documentation("skills") and get_documentation("readme")
    before answering any question.

    Args:
        table_name: Keyword ("readme", "skills", a skill name) or table name
    """
    t0 = time.perf_counter()
    raw = (table_name or "").strip()
    key = raw.lower()

    # ── CHANGE 3: prominent entry banner ─────────────────────────────────
    log.info("[get_documentation] ══════════════════════════════════════")
    log.info("[get_documentation] CALLED  arg=%r", raw)

    # ════════════════════════════════════════════════════════════════════
    # Case A — README / overview
    # ════════════════════════════════════════════════════════════════════
    if key in ("readme", "overview"):
        readme_file = _PROJECT_ROOT / "README.md"
        if not readme_file.exists():
            elapsed = time.perf_counter() - t0
            log.warning(
                "[get_documentation] ✗ README.md not found at %s  %.3fs",
                readme_file, elapsed,
            )
            return f"README.md not found at: {readme_file}"

        content = readme_file.read_text(encoding="utf-8")
        elapsed = time.perf_counter() - t0
        log.info(
            "[get_documentation] ✓ FILE  README.md  |  %d chars  |  %.3fs",
            len(content), elapsed,
        )
        log.info("[get_documentation] ══════════════════════════════════════")
        return content

    # ════════════════════════════════════════════════════════════════════
    # Case B — ALL skills combined
    # ════════════════════════════════════════════════════════════════════
    if key == "skills":
        if not _SKILLS_ROOT.exists():
            elapsed = time.perf_counter() - t0
            log.warning(
                "[get_documentation] ✗ skills dir not found: %s  %.3fs",
                _SKILLS_ROOT, elapsed,
            )
            return f"Skills directory not found: {_SKILLS_ROOT}"

        parts: list[str] = []
        total_chars = 0
        for skill_dir in sorted(_SKILLS_ROOT.iterdir()):
            if not skill_dir.is_dir():
                continue
            for md_file in sorted(skill_dir.glob("*.md")):
                content = md_file.read_text(encoding="utf-8")
                rel = md_file.relative_to(_PROJECT_ROOT)
                parts.append(f"# Source: {rel}\n\n{content}")
                total_chars += len(content)
                log.info(
                    "[get_documentation]   ✓ FILE  %s  |  %d chars",
                    rel, len(content),
                )

        if not parts:
            elapsed = time.perf_counter() - t0
            log.warning(
                "[get_documentation] ✗ no .md files found under %s  %.3fs",
                _SKILLS_ROOT, elapsed,
            )
            return f"No skill .md files found under {_SKILLS_ROOT}"

        combined = "\n\n---\n\n".join(parts)
        elapsed = time.perf_counter() - t0
        log.info(
            "[get_documentation] ✓ SKILLS TOTAL  %d files  |  %d chars  |  %.3fs",
            len(parts), total_chars, elapsed,
        )
        log.info("[get_documentation] ══════════════════════════════════════")
        return combined

    # ════════════════════════════════════════════════════════════════════
    # Case C — individual skill folder match
    # ════════════════════════════════════════════════════════════════════
    if _SKILLS_ROOT.exists():
        for skill_dir in sorted(_SKILLS_ROOT.iterdir()):
            if not skill_dir.is_dir():
                continue
            # Match if the key appears anywhere in the folder name
            if key in skill_dir.name.lower():
                parts = []
                total_chars = 0
                for md_file in sorted(skill_dir.glob("*.md")):
                    content = md_file.read_text(encoding="utf-8")
                    rel = md_file.relative_to(_PROJECT_ROOT)
                    parts.append(f"# Source: {rel}\n\n{content}")
                    total_chars += len(content)
                    log.info(
                        "[get_documentation]   ✓ FILE  %s  |  %d chars",
                        rel, len(content),
                    )
                if parts:
                    combined = "\n\n---\n\n".join(parts)
                    elapsed = time.perf_counter() - t0
                    log.info(
                        "[get_documentation] ✓ SKILL '%s'  %d files  |  %d chars  |  %.3fs",
                        skill_dir.name, len(parts), total_chars, elapsed,
                    )
                    log.info("[get_documentation] ══════════════════════════════════════")
                    return combined

    # ════════════════════════════════════════════════════════════════════
    # Case D — table documentation (original behaviour, preserved exactly)
    # ════════════════════════════════════════════════════════════════════
    doc_root = Path(get_documentation_path())

    # Resolve short alias first: "los001" → "los001_inquiry_report"
    resolved_key = _DOC_ALIAS_MAP.get(key, key)

    # 1. Explicit map lookup
    filename = _DOC_MAP.get(resolved_key)

    # 2. Strip schema prefix and retry (e.g. "los.los001_inquiry_report" → bare)
    if filename is None:
        bare = resolved_key.split(".")[-1]
        filename = _DOC_MAP.get(bare)

    # 3. Fuzzy scan — any .md in doc_root whose stem contains the bare name
    if filename is None and doc_root.exists():
        bare_key = key.split(".")[-1]
        for f in sorted(doc_root.iterdir()):
            if f.suffix == ".md" and bare_key in f.stem.lower():
                filename = f.name
                log.info("[get_documentation] fuzzy matched → %s", filename)
                break

    # 4. Not found anywhere — return helpful error listing all sources
    if filename is None:
        available_docs = (
            [f.name for f in sorted(doc_root.iterdir()) if f.suffix == ".md"]
            if doc_root.exists() else []
        )
        available_skills = (
            [d.name for d in sorted(_SKILLS_ROOT.iterdir()) if d.is_dir()]
            if _SKILLS_ROOT.exists() else []
        )
        elapsed = time.perf_counter() - t0
        log.warning(
            "[get_documentation] ✗ no doc found for %r  %.3fs", raw, elapsed,
        )
        log.info("[get_documentation] ══════════════════════════════════════")
        return (
            f"No documentation found for: {raw!r}\n\n"
            f"**Available table docs:** "
            f"{', '.join(available_docs) if available_docs else 'none'}\n\n"
            f"**Available skill folders:** "
            f"{', '.join(available_skills) if available_skills else 'none'}\n\n"
            f"**Special keywords:** readme, overview, skills\n\n"
            "You can still inspect the live table schema with describe_table."
        )

    doc_file = doc_root / filename
    if not doc_file.exists():
        log.error("[get_documentation] ✗ file missing on disk: %s", doc_file)
        log.info("[get_documentation] ══════════════════════════════════════")
        return f"Documentation file not found on disk: {doc_file}"

    content = doc_file.read_text(encoding="utf-8")
    elapsed = time.perf_counter() - t0
    log.info(
        "[get_documentation] ✓ FILE  %s  |  %d chars  |  %.3fs",
        filename, len(content), elapsed,
    )
    log.info("[get_documentation] ══════════════════════════════════════")
    return content


# ─────────────────────────────────────────────────────────────────────────────
# Health check — GET /health
# ─────────────────────────────────────────────────────────────────────────────
async def health_endpoint(request: Request) -> JSONResponse:
    """
    Returns server status and live database connectivity.

    Response codes:
      200 — server is up and DB ping succeeded
      503 — server is up but DB is unreachable (check credentials / VPN)
    """
    t0 = time.perf_counter()
    db_ok    = False
    db_error = None

    try:
        with _connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT 1")
            cur.close()
        db_ok = True
    except Exception as exc:
        db_error = str(exc)
        log.error("[health] DB ping failed: %s", exc)

    elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)

    payload: dict = {
        "status":        "ok" if db_ok else "degraded",
        "server":        "los-mcp",
        "timestamp":     datetime.now(timezone.utc).isoformat(),
        "db_connected":  db_ok,
        "db_latency_ms": elapsed_ms,
        "tools": [
            "discover_schema",
            "list_tables",
            "describe_table",
            "run_read_only_query",
            "get_documentation",
        ],
    }
    if db_error:
        payload["db_error"] = db_error

    status_code = 200 if db_ok else 503
    log.info(
        "[health] status=%s  db=%s  latency=%.1fms",
        payload["status"], "ok" if db_ok else "FAIL", elapsed_ms,
    )
    return JSONResponse(payload, status_code=status_code)


# ─────────────────────────────────────────────────────────────────────────────
# SSE transport — manually constructed so we can control two things that
# mcp.sse_app() does not expose:
#
# 1. endpoint="/sse"
#    The endpoint string is sent to the client as the SSE "endpoint" event:
#        event: endpoint
#        data:  /sse?session_id=<uuid>
#    Claude.ai then POSTs messages to that path.  The default in sse_app()
#    is "/messages/", so Claude.ai (which POSTs back to /sse) would hit a
#    404 or 405.  Setting endpoint="/sse" makes both verbs live on the same
#    path the client already knows about.
#
# 2. enable_dns_rebinding_protection=False
#    The SDK's TransportSecuritySettings defaults to protection=True with
#    allowed_hosts=['localhost:*', '127.0.0.1:*', '[::1]:*'].
#    Any ngrok Host header (e.g., abc123.ngrok.io) fails that allowlist and
#    the SDK returns 421 Misdirected Request before the SSE stream opens.
#    Disabling the check lets requests from any host through — safe because
#    ngrok already provides TLS and Claude.ai is the only caller.
# ─────────────────────────────────────────────────────────────────────────────
_sse_transport = SseServerTransport(
    "/sse",
    security_settings=TransportSecuritySettings(
        enable_dns_rebinding_protection=False,
    ),
)


class _AlreadySentResponse(Response):
    """
    No-op Response returned from the POST branch of _sse_endpoint.

    handle_post_message() sends its own 202 Accepted directly over the ASGI
    `send` callable before returning.  Starlette would then call
    response(scope, receive, send) on whatever the endpoint function returns,
    which would try to send a *second* set of HTTP response frames and cause
    uvicorn to raise AssertionError('Expected http.response.body …').

    Returning this sentinel instead makes Starlette's post-endpoint dispatch
    a harmless no-op.
    """
    async def __call__(self, scope, receive, send) -> None:  # type: ignore[override]
        pass


async def _sse_endpoint(request: Request) -> Response:
    """
    Single Starlette endpoint that handles both verbs at /sse:

    GET  /sse
        Opens the SSE stream.  The SDK immediately sends:
            event: endpoint
            data:  /sse?session_id=<uuid>
        so the client knows which URL to POST messages to.

    POST /sse?session_id=<uuid>
        Delivers a client-to-server JSON-RPC message into the session
        identified by session_id and returns 202 Accepted.
    """
    if request.method == "GET":
        async with _sse_transport.connect_sse(
            request.scope, request.receive, request._send  # type: ignore[attr-defined]
        ) as streams:
            await mcp._mcp_server.run(
                streams[0],
                streams[1],
                mcp._mcp_server.create_initialization_options(),
            )
        # Response() is a required return value — the SSE EventSourceResponse
        # already sent all bytes, so this is effectively a no-op sentinel.
        return Response()

    # POST branch
    await _sse_transport.handle_post_message(
        request.scope, request.receive, request._send  # type: ignore[attr-defined]
    )
    return _AlreadySentResponse()


_starlette_app = Starlette(
    routes=[
        Route("/health", health_endpoint,  methods=["GET"]),
        Route("/sse",    _sse_endpoint,    methods=["GET", "POST"]),
    ]
)

# ─────────────────────────────────────────────────────────────────────────────
# CORS
#
# Claude.ai is a web app — its MCP connector originates requests from
# https://claude.ai (and sometimes https://app.claude.ai).  Without
# Access-Control-Allow-Origin the browser silently blocks every request
# before it reaches our handler, even when the server is perfectly reachable.
#
# allow_credentials=False: MCP over SSE uses no cookies or HTTP auth tokens
#   on the transport channel itself.
# allow_headers="*": the SDK may add Content-Type, Accept, and custom
#   MCP headers; catching them all here is the safest default.
# ─────────────────────────────────────────────────────────────────────────────
app = CORSMiddleware(
    _starlette_app,
    allow_origins=["https://claude.ai", "https://app.claude.ai"],
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    allow_credentials=False,
)


# ─────────────────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    host = os.getenv("MCP_HOST", "0.0.0.0")
    port = int(os.getenv("MCP_PORT", "8000"))

    log.info("=" * 64)
    log.info("  LOS MCP Server  (SSE transport)")
    log.info("  Host        : %s", host)
    log.info("  Port        : %d", port)
    log.info("  SSE URL     : http://localhost:%d/sse   ← give ngrok URL of /sse to Claude.ai", port)
    log.info("  Health URL  : http://localhost:%d/health", port)
    log.info("  Tools       : discover_schema, list_tables, describe_table,")
    log.info("                run_read_only_query, get_documentation")
    log.info("  get_documentation sources:")
    log.info("    readme / overview → README.md")
    log.info("    skills            → ALL .claude/skills/**/*.md")
    log.info("    <skill-name>      → .claude/skills/<name>/*.md")
    log.info("    los001 / los016   → documentations/*.md  (table docs)")
    log.info("  Transport   : SSE — GET /sse opens stream, POST /sse delivers messages")
    log.info("=" * 64)

    # Fail fast — surface DB / credential errors at startup, not on the first
    # request where the user would see a confusing error message.
    try:
        _init_pool()
        log.info("Connection pool initialised — server is ready")
    except Exception as exc:
        log.critical("Cannot initialise connection pool: %s", exc)
        log.critical(
            "Check DB_HOST / DB_PORT / DB_USER / DB_PASSWORD in your .env file"
        )
        raise SystemExit(1) from exc

    uvicorn.run(app, host=host, port=port, log_level="info")
