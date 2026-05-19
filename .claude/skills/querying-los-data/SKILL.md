---
name: querying-los-data
description: Guide agent on how to query LOS database tables with business logic and data quality fixes
---

# Querying LOS Data

This skill guides you on querying the Loan Origination System (LOS) PostgreSQL database.

## Available Tools

- **discover_schema** - Full schema discovery (use once at session start)
- **list_tables** - Quick table listing
- **describe_table** - Detailed table structure
- **run_read_only_query** - Execute SELECT queries

## Workflow

1. **Understand the question** - What data is being requested?
2. **Check schema** - Use describe_table if needed
3. **Reference documentation** - Check `schema-reference.md` and `patterns.md` for LOS-specific rules
4. **Generate SQL** - Apply business logic and quirk fixes
5. **Execute** - Use run_read_only_query
6. **Present results** - Format clearly with insights

## Key LOS Tables

### los.los001_inquiry_report
- **Grain:** One row per inquiry
- **Purpose:** Master funnel table
- **Key columns:** inquiry_id, lead_no, application_number, current_stage, current_status
- **Always filter:** `is_copy_application = 'No'`
- **Pre-application indicator:** `application_number = 'Not_generated'`

### reports.los016_disbursal_report
- **Grain:** One row per disbursal tranche per application
- **Purpose:** Tranche-level disbursal tracking
- **Key columns:** application_number, disbursal_number, disbursal_amount, disbursal_status

## SQL Generation Rules

### 1. Always Read-Only
Only these query types allowed:
- SELECT
- SHOW
- DESCRIBE / DESC
- EXPLAIN
- WITH (CTE)

Never: INSERT, UPDATE, DELETE, DROP, ALTER, TRUNCATE

### 2. Schema Qualification
Always prefix tables with schema:
```sql
SELECT * FROM los.los001_inquiry_report  -- Good
SELECT * FROM los001_inquiry_report      -- Bad
```

### 3. Add LIMIT
Always add LIMIT (default 100) unless aggregating:
```sql
SELECT * FROM los.los001_inquiry_report LIMIT 100;
```

### 4. Handle Sentinels
**application_number:**
- `'Not_generated'` (string) = still a lead, not an application
- **Never** treat this as NULL

```sql
-- To find leads (pre-application):
WHERE application_number = 'Not_generated'

-- To find applications (post-login):
WHERE application_number != 'Not_generated'
```

### 5. Apply Quirk Fixes

**TRIM whitespace:**
```sql
SELECT TRIM(inquiry_channel_type) as channel  -- Has trailing spaces
```

**Cast distance_from_branch:**
```sql
SELECT CAST(REPLACE(distance_from_branch, ' km', '') AS FLOAT) as distance
```

**Normalize case:**
```sql
SELECT LOWER(current_assigned_user_department) as department
```

### 6. Use Correct Date Columns

**Funnel entry date:**
- Use: `inquiry_created_date`
- Don't use: `last_action_date` (batch refresh timestamp)

**Sanction date:**
- Use: `first_sanction_date` or `latest_sanction_date`
- Don't use: `sanctioned_date` (unused column, all NULL)

### 7. Filter Out Copies
Always exclude copy applications:
```sql
WHERE is_copy_application = 'No'
```

### 8. Active Funnel Filter
For active pipeline analysis:
```sql
WHERE current_status NOT LIKE '%Rejected%'
  AND current_status != 'Disbursed-File sent to LMS'
  AND is_copy_application = 'No'
```

### 9. Branch Aggregation
Use `branch_code` not `branch_city`:
```sql
GROUP BY branch_code, branch_name  -- Good
GROUP BY branch_city               -- Bad (Bidar has 2 branches)
```

### 10. Comment Your SQL
Add comments explaining business logic:
```sql
SELECT
  COUNT(*) as total_inquiries,
  COUNT(CASE WHEN application_number != 'Not_generated' THEN 1 END) as logged_in,
  -- Exclude sentinels and copy applications
  ...
FROM los.los001_inquiry_report
WHERE is_copy_application = 'No'  -- Exclude duplicate inquiries
```

## Common Query Patterns

### Simple Count
```sql
SELECT COUNT(*) as inquiry_count
FROM los.los001_inquiry_report
WHERE inquiry_created_date BETWEEN '2026-03-01' AND '2026-03-31'
  AND is_copy_application = 'No';
```

### Funnel Analysis
```sql
SELECT
  state,
  COUNT(*) as total_inquiries,
  COUNT(CASE WHEN application_number != 'Not_generated' THEN 1 END) as logged_in,
  COUNT(CASE WHEN is_sanction_done = 'Yes' THEN 1 END) as sanctioned,
  COUNT(CASE WHEN is_disbursal_done = 'Yes' THEN 1 END) as disbursed,
  ROUND(100.0 * COUNT(CASE WHEN is_disbursal_done = 'Yes' THEN 1 END) / NULLIF(COUNT(*), 0), 2) as conversion_rate
FROM los.los001_inquiry_report
WHERE is_copy_application = 'No'
  AND current_status NOT LIKE '%Rejected%'
GROUP BY state
ORDER BY conversion_rate DESC;
```

### Stage Distribution
```sql
SELECT
  current_stage,
  current_status,
  COUNT(*) as count
FROM los.los001_inquiry_report
WHERE current_status NOT LIKE '%Rejected%'
  AND current_status != 'Disbursed-File sent to LMS'
  AND is_copy_application = 'No'
GROUP BY current_stage, current_status
ORDER BY count DESC;
```

### Branch Performance
```sql
SELECT
  branch_code,
  branch_name,
  state,
  COUNT(*) as disbursal_count,
  SUM(disbursed_amount) as total_disbursed,
  AVG(disbursed_amount) as avg_ticket_size
FROM los.los001_inquiry_report
WHERE is_disbursal_done = 'Yes'
  AND is_copy_application = 'No'
GROUP BY branch_code, branch_name, state
ORDER BY total_disbursed DESC
LIMIT 10;
```

### Multi-Table Join
```sql
SELECT
  i.lead_no,
  i.application_number,
  i.sanctioned_amount,
  d.disbursal_number,
  d.disbursal_amount,
  d.disbursal_date
FROM los.los001_inquiry_report i
JOIN reports.los016_disbursal_report d
  ON i.application_number = d.application_number
WHERE i.is_disbursal_done = 'Yes'
  AND i.inquiry_created_date >= '2026-01-01'
LIMIT 100;
```

## NULL Columns (Don't Query These)

20+ columns are entirely NULL in the database:
- voter_id
- driving_license_no
- religion
- first_send_for_pd_date
- last_pd_done_date
- sanctioned_date
- zone
- psl_remarks, is_psl_applicable
- weaker_category, weaker_subcategory, weaker_remarks, is_weaker_section_applicable
- risk_score, risk_category
- program, loan_type, engine_type
- tentative_ltv
- spoke_branch

**Don't waste queries on these** - they won't return data.

## PII Handling

**Internal use allowed** - Include these if needed:
- customer_name, address, date_of_birth
- pan_no, aadhar_no, mobile_no
- lead_created_at_lat, lead_created_at_lng

**Regulatory sensitive** - Warn before exposing:
- religion
- weaker_category, weaker_subcategory

## Error Handling

**Table not found:**
- Use list_tables to show available tables
- Verify schema qualification

**Column doesn't exist:**
- Use describe_table to show columns
- Check for typos or NULL columns

**Query timeout:**
- Add more specific filters (date ranges, etc.)
- Simplify joins or aggregations
- Reduce result set size

**No results:**
- Verify date ranges aren't too restrictive
- Check sentinel handling (application_number = 'Not_generated')
- Ensure filtering isn't excluding all rows

## Best Practices

1. **Start with schema discovery** if you haven't already
2. **Reference documentation** for business rules
3. **Apply quirk fixes** automatically
4. **Add comments** to explain logic
5. **Format results** for readability
6. **Provide insights** beyond raw numbers
7. **Suggest follow-ups** when appropriate

## See Also

- `schema-reference.md` - Full table documentation
- `patterns.md` - SQL pattern library
