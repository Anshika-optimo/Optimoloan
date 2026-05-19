# LOS Query Agent

An intelligent natural language interface for querying and analyzing Loan Origination System (LOS) data from Synoriq's PostgreSQL database.

Built with the Claude Agent SDK, this tool enables you to ask questions about LOS data in plain English and get SQL-powered answers with built-in business logic, data quality fixes, and analytics insights.

## Features

- 🗣️ **Natural language to SQL** - Ask questions in plain English
- 🤖 **Intelligent agent** - Built on Claude Agent SDK with custom MCP tools
- 📊 **LOS domain expertise** - Understands loan origination business logic
- 🛡️ **Read-only & safe** - Multiple security layers prevent data modification
- 🔍 **Schema discovery** - Automatically explores and understands your database
- 📚 **Documentation-aware** - Loads LOS table docs with quirks and business rules
- 💬 **Two modes** - Single-question CLI or interactive chat
- 🎯 **PII handling** - Respects internal authorization for PII access

## Architecture

```
┌──────────────────────────────────────────┐
│ User Question (CLI or Interactive)       │
└──────────────────────────────────────────┘
                   ↓
┌──────────────────────────────────────────┐
│ Claude Agent (agent.py / chat.py)       │
│ - System prompt with LOS expertise      │
│ - Skills for guided behavior            │
└──────────────────────────────────────────┘
                   ↓
┌──────────────────────────────────────────┐
│ Custom MCP Tools (tools/)               │
│ - discover_schema                        │
│ - list_tables                            │
│ - describe_table                         │
│ - run_read_only_query                    │
└──────────────────────────────────────────┘
                   ↓
┌──────────────────────────────────────────┐
│ PostgreSQL Database                      │
│ - Read-only credentials                  │
│ - Schemas: los, reports, master, data... │
└──────────────────────────────────────────┘
                   ↓
┌──────────────────────────────────────────┐
│ Results: Formatted tables + Insights     │
└──────────────────────────────────────────┘
```

## Quick Start

### Prerequisites

- Python 3.8+
- PostgreSQL database access
- Claude API key (for Claude Agent SDK)

### Installation

**1. Clone or navigate to this directory:**
```bash
cd /path/to/los-query-agent
```

**2. Install Python dependencies:**
```bash
pip install -r requirements.txt
```

**3. Configure environment:**
```bash
cp .env.example .env
# Edit .env with your database credentials
```

The `.env` file should contain:
```env
DB_HOST=your-database-host.com
DB_PORT=5432
DB_NAME=postgres
DB_USER=synoriq_data_read_only
DB_PASSWORD=your_password
DB_SCHEMAS=los,reports,master,dataplatform
QUERY_TIMEOUT=30
MAX_RESULT_ROWS=100
```

**4. Set Claude API key:**
```bash
export ANTHROPIC_API_KEY=your_api_key_here
```

## Usage

### Single-Question Mode

Ask a single question and get an answer:

```bash
python agent.py "How many inquiries were created in March 2026?"
```

```bash
python agent.py "Show me conversion rates from inquiry to disbursal by state"
```

```bash
python agent.py "What's the total disbursed amount this quarter?"
```

### Interactive Chat Mode

Start a conversation with persistent context:

```bash
python chat.py
```

The agent will:
1. Automatically discover the database schema
2. Summarize available tables
3. Wait for your questions

```
LOS Query Agent - Interactive Chat Mode
================================================================================

Initializing... discovering database schema...
[Discovering schema...]

Schema discovered! You can now ask questions about the LOS database.
Type 'exit', 'quit', or 'q' to end the session.
================================================================================

You: How many inquiries are in the database?
Assistant: Let me query that for you...
[Using tool: mcp__los_db__run_read_only_query]

There are 100 inquiries in the database...

You: Show me the count by state
Assistant: Here's the breakdown by state...
```

## Project Structure

```
los-query-agent/
├── .claude/                    # Claude Code Skills (optional)
│   └── skills/
│       ├── analyzing-los-requirements/
│       ├── querying-los-data/
│       ├── validating-los-rules/
│       └── formatting-los-output/
├── tools/                      # MCP Tools (Python)
│   ├── __init__.py
│   ├── db.py                   # PostgreSQL connection
│   ├── schema_tools.py         # Schema discovery tools
│   └── query_tools.py          # Query execution tool
├── documentations/             # LOS table documentation
│   ├── los001_inquiry_report_documentation.md
│   └── los016_disbursal_report.md
├── agent.py                    # Single-question CLI
├── chat.py                     # Interactive chat mode
├── agent_config.py             # Agent configuration & system prompt
├── config.py                   # Environment variable management
├── requirements.txt            # Python dependencies
├── .env.example                # Configuration template
├── .env                        # Your configuration (gitignored)
├── .gitignore
└── README.md                   # This file
```

## How It Works

### 1. Agent Configuration (`agent_config.py`)

Defines:
- **System prompt** - Instructs the agent on LOS domain knowledge and behavior
- **MCP tools** - Registers custom PostgreSQL tools
- **Security rules** - Enforces read-only queries and validation

### 2. MCP Tools (`tools/`)

Four custom tools:

**discover_schema** - Full schema introspection
- Lists all tables across configured schemas
- Shows columns, types, primary keys, foreign keys
- One-time discovery at session start

**list_tables** - Lightweight table listing
- Quick overview of available tables
- Grouped by schema

**describe_table** - Detailed table info
- Column definitions and constraints
- Useful for focused exploration

**run_read_only_query** - Safe query execution
- Security validation (only SELECT/SHOW/DESCRIBE/EXPLAIN/WITH)
- Forbidden pattern blocking (no INSERT/UPDATE/DELETE/DROP/ALTER)
- Query timeout enforcement
- Result limiting

### 3. Database Connection (`tools/db.py`)

- Uses `psycopg2` for PostgreSQL
- Reads credentials from `.env` via `config.py`
- Connection pooling for performance
- Error handling with helpful messages

### 4. Configuration (`config.py`)

Centralized environment variable management:
- Database credentials
- Query timeout and result limits
- Documentation paths

### 5. Entry Points

**agent.py** - Single-shot execution
- Takes question as CLI argument
- Runs agent loop once
- Streams response in real-time

**chat.py** - Multi-turn conversation
- Interactive input loop
- Persistent context across questions
- Schema discovery on startup

## Database Schema

### Available Tables

#### los001_inquiry_report (schema: los)
**Purpose:** Master funnel table from inquiry to disbursal
**Grain:** One row per inquiry
**Key Columns:** 92 columns including inquiry details, customer KYC, sanction, disbursal

#### los016_disbursal_report (schema: reports)
**Purpose:** Disbursal tranche tracking
**Grain:** One row per tranche per application
**Key Columns:** Application details, sanction terms, disbursal status

### Documentation

Full table documentation in `documentations/`:
- Business purpose and use cases
- Mutation patterns and refresh frequency
- Column registry with descriptions
- Known quirks and data quality issues
- PII handling guidelines

The agent automatically references these docs when generating queries.

## LOS Business Logic

The agent understands key LOS concepts:

### Inquiry Lifecycle
```
Lead → In Principle Approval → Application → Credit Recommendation →
Underwriting Approval → Sales Negotiation → Post Sanction →
Booking Pending → Disbursed
```

### Key Filters

**Active funnel:**
```sql
current_status NOT LIKE '%Rejected%'
AND current_status != 'Disbursed-File sent to LMS'
AND is_copy_application = 'No'
```

**Pre-application (leads):**
```sql
application_number = 'Not_generated'
```

**Disbursed:**
```sql
is_disbursal_done = 'Yes'
AND current_stage = 'Disbursed'
```

### Data Quirks (Auto-Fixed)

The agent automatically handles:
- TRIM whitespace from `inquiry_channel_type`
- Cast `distance_from_branch` (stored as text with " km" suffix)
- Use correct sanction dates (`first_sanction_date` not `sanctioned_date`)
- Handle 20+ NULL columns gracefully
- Use `branch_code` not `branch_city` for aggregation

## Security

### Read-Only Enforcement

**Layer 1:** Database user has SELECT-only privileges
**Layer 2:** Regex validation allows only SELECT/SHOW/DESCRIBE/EXPLAIN/WITH
**Layer 3:** Forbidden pattern blocking prevents INSERT/UPDATE/DELETE/DROP/ALTER
**Layer 4:** Query timeout prevents runaway queries
**Layer 5:** Result limiting prevents memory issues

### PII Handling

**Internal use** - PII allowed in results:
- customer_name, address, date_of_birth
- pan_no, aadhar_no (already masked), mobile_no
- lat/lng coordinates

**Regulatory sensitive** - Agent warns before exposing:
- religion
- weaker_category, weaker_subcategory

## Example Queries

### Simple Counts

```
"How many inquiries were created in March 2026?"
"How many applications are currently active?"
"Count disbursed loans by product type"
```

### Funnel Analysis

```
"Show me the inquiry to disbursal conversion funnel"
"What's the conversion rate from inquiry to sanction by state?"
"How many applications are stuck in each stage?"
```

### Branch Performance

```
"Top 10 branches by disbursal volume"
"Compare Karnataka vs Tamil Nadu branch performance"
"Which sourcing officers have the highest conversion rates?"
```

### Trend Analysis

```
"Show monthly inquiry trends for 2026"
"What's the average time from inquiry to disbursal?"
"Compare Q1 vs Q2 disbursal volumes"
```

## Troubleshooting

### Installation Issues

**psycopg2 installation fails:**
```bash
# Use binary version instead
pip install psycopg2-binary
```

**Claude SDK not found:**
```bash
pip install --upgrade claude-agent-sdk
```

### Database Connection Issues

**Connection refused:**
- Verify you're on company VPN (if required)
- Check `.env` credentials are correct
- Test connection: `psql postgresql://user:pass@host:5432/dbname`

**Permission denied:**
- Ensure database user has SELECT privileges
- Check schema access: `GRANT USAGE ON SCHEMA los TO synoriq_data_read_only;`

### Query Issues

**No results returned:**
- Verify date ranges and filters
- Check if querying NULL columns (see documentation)
- Use `list_tables` to confirm table names

**Query timeout:**
- Simplify query or add more specific filters
- Increase `QUERY_TIMEOUT` in `.env`

**Table not found:**
- Schema-qualify table names: `los.los001_inquiry_report`
- Use `list_tables` to see available tables

## Development

### Adding New Tools

1. Create tool function in `tools/` with `@tool` decorator
2. Register in `tools/__init__.py`
3. Add to `agent_config.py` MCP server and ALLOWED_TOOLS
4. Update system prompt with usage guidance

### Modifying System Prompt

Edit `agent_config.py`:
- Update `SYSTEM_PROMPT` with new behavior or business rules
- Restart agent to pick up changes

### Adding Documentation

Place new `.md` files in `documentations/`:
- Follow existing format (YAML frontmatter + markdown)
- Reference in system prompt
- Agent can read files dynamically if needed

## Team Rollout

To share with your team:

1. **Share repository** - Clone or copy this directory
2. **Configure credentials** - Each user creates their own `.env`
3. **Install dependencies** - `pip install -r requirements.txt`
4. **Set API key** - Each user sets `ANTHROPIC_API_KEY`
5. **Test connection** - Run `python agent.py "How many tables are there?"`

## Roadmap

Future enhancements:
- [ ] Excel export functionality
- [ ] Visualization generation (charts, graphs)
- [ ] Pre-built query templates
- [ ] Scheduled reports
- [ ] Web UI interface
- [ ] More tables (customer master, collections, etc.)
- [ ] Custom metric definitions
- [ ] Alert rules for anomalies

## Support

**For issues:**
- Check this README and troubleshooting section
- Review documentation in `documentations/`
- Verify `.env` configuration
- Test database connection directly

**For questions:**
- Ask the agent to explain its reasoning
- Check LOS table documentation
- Review system prompt in `agent_config.py`

## License

Internal use only - Synoriq NBFC

---

**Version:** 2.0.0 (Agent SDK Architecture)
**Last Updated:** 2026-05-12
**Maintained by:** Data Science Pod
