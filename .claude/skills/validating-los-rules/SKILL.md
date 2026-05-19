---
name: validating-los-rules
description: Validate queries against LOS business rules and data quality constraints
---

# Validating LOS Rules

This skill ensures your queries follow LOS business logic and handle data quirks correctly.

## Pre-Query Validation

Before executing any query, check:

### 1. Sentinel Values
- **application_number = 'Not_generated'** means pre-application (lead)
- Never treat as NULL or numeric
- Always use string comparison: `application_number != 'Not_generated'`

### 2. Exclusion Filters
For most inquiries queries, include:
```sql
WHERE is_copy_application = 'No'
```

### 3. Active Funnel Filter
For active pipeline analysis:
```sql
WHERE current_status NOT LIKE '%Rejected%'
  AND current_status != 'Disbursed-File sent to LMS'
  AND is_copy_application = 'No'
```

### 4. Date Columns
- **Funnel entry:** Use `inquiry_created_date` (NOT `last_action_date`)
- **Sanction:** Use `first_sanction_date` or `latest_sanction_date` (NOT `sanctioned_date`)

### 5. Schema Qualification
Always prefix tables with schema:
- `los.los001_inquiry_report`
- `reports.los016_disbursal_report`

### 6. Branch Aggregation
Use `branch_code` + `branch_name`, never just `branch_city` (Bidar has 2 branches)

## Quirk Fixes

Apply these transformations automatically:

### TRIM Whitespace
```sql
TRIM(inquiry_channel_type)  -- Has trailing spaces
```

### Cast Distance
```sql
CAST(REPLACE(distance_from_branch, ' km', '') AS FLOAT)
```

### Normalize Case
```sql
LOWER(current_assigned_user_department)  -- 'Sales' vs 'operations'
```

## NULL Column Check

These columns are entirely NULL - don't query them:
- voter_id, driving_license_no, religion
- first_send_for_pd_date, last_pd_done_date
- sanctioned_date, zone
- psl_remarks, is_psl_applicable
- weaker_category, weaker_subcategory, weaker_remarks, is_weaker_section_applicable
- risk_score, risk_category, program, loan_type, engine_type
- tentative_ltv, spoke_branch

If a query uses any of these, warn the user and suggest alternatives.

## Security Validation

Ensure all queries are read-only:
- **Allowed:** SELECT, SHOW, DESCRIBE, EXPLAIN, WITH
- **Forbidden:** INSERT, UPDATE, DELETE, DROP, ALTER, TRUNCATE, CREATE, etc.

## Post-Query Validation

After getting results:
- **Empty results?** Check filters, date ranges, sentinel handling
- **Unexpected counts?** Verify copy applications are excluded
- **Missing data?** Check if querying NULL columns

## Error Recovery

If validation fails:
1. Explain what rule was violated
2. Suggest the corrected query
3. Re-execute with fix applied
