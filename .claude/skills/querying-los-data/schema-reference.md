# LOS Schema Reference

This document provides quick reference to LOS database tables. Full documentation is available in `documentations/`.

## Available Schemas

- **los** - Core loan origination tables
- **reports** - Reporting and analytics tables
- **master** - Master data tables
- **dataplatform** - Data platform tables

## Key Tables

### los.los001_inquiry_report

**Purpose:** Master funnel table tracking loan lifecycle from inquiry to disbursal

**Grain:** One row per inquiry

**Primary Key:** inquiry_id

**Business Key:** lead_no

**Row Count:** ~hundreds per day (production)

**Key Columns:**
- **Identification:** inquiry_id, lead_no, application_number
- **Dates:** inquiry_created_date, login_date, first_sanction_date, latest_sanction_date, disbursed_date
- **Customer:** customer_name, mobile_no, pan_no, address (PII)
- **Product:** product_code, product_name, scheme_code, scheme_name
- **Amounts:** requested_loan_amount, sanctioned_amount, disbursed_amount
- **Workflow:** current_stage, current_status, last_action_date
- **Branch:** branch_code, branch_name, branch_city, state, sourcing_branch
- **Status Flags:** is_sanction_done, is_disbursal_done, is_copy_application

**Critical Filters:**
```sql
-- Active funnel
WHERE current_status NOT LIKE '%Rejected%'
  AND current_status != 'Disbursed-File sent to LMS'
  AND is_copy_application = 'No'

-- Pre-application (leads)
WHERE application_number = 'Not_generated'

-- Applications (post-login)
WHERE application_number != 'Not_generated'

-- Disbursed
WHERE is_disbursal_done = 'Yes'
  AND current_stage = 'Disbursed'
```

**Important Quirks:**
- `application_number = 'Not_generated'` is a sentinel string (not NULL)
- `sanctioned_date` column is unused; use `first_sanction_date`/`latest_sanction_date`
- TRIM `inquiry_channel_type` (has trailing whitespace)
- Cast `distance_from_branch` after removing ' km' suffix
- Use `branch_code` not `branch_city` (Bidar has 2 branches)
- Data is batch-refreshed (not real-time)

**Full Documentation:** `documentations/los001_inquiry_report_documentation.md`

---

### reports.los016_disbursal_report

**Purpose:** Track disbursal status and tranche-level details

**Grain:** One row per disbursal tranche per application

**Business Key:** application_number + disbursal_number

**Key Columns:**
- **Identification:** lead_number, inquiry_id, application_number, loan_application_no
- **Dates:** inquiry_created_date, login_date, sanctioned_date, disbursal_date
- **Customer:** global_customer_id, customer_name (PII)
- **Product:** product_code, product_name
- **Sanction:** sanctioned_amount, sanctioned_tenure, sanctioned_roi, emi_cycle
- **Disbursal:** disbursal_number, disbursal_amount, disbursal_status, disbursal_year/quarter/month
- **Workflow:** current_stage, current_status
- **Branch:** branch_name, state, sourcing_user_id, sourcing_user_name

**Multi-Tranche Pattern:**
- Each application can have multiple rows (one per tranche)
- `disbursal_status`: 'partially_disbursed' → 'fully_disbursed'
- Last tranche row has `disbursal_status = 'fully_disbursed'`

**Stage-Status Mapping:**
- Application → Application DDE, Application Review, etc.
- Credit Recommendation → CAM PD Pending, CAM BRE Pending, etc.
- Underwriting Approval → Underwriting Pending, CAM Recommendation Pending, etc.
- Disbursed → Disbursed-File sent to LMS

**Full Documentation:** `documentations/los016_disbursal_report.md`

---

## Workflow Stages

### Inquiry Lifecycle
```
Lead
  ↓
In Principle Approval
  ↓
Application
  ↓
Application Approval
  ↓
Credit Recommendation
  ↓
Underwriting Approval
  ↓
Sales Negotiation
  ↓
Post Sanction Process
  ↓
Booking Pending
  ↓
Disbursed
```

### Rejection Points
Rejections can happen at any stage:
- **Temporary Rejected** - Recoverable
- **Permanent Rejected** - Terminal

---

## Common Joins

### Inquiry to Disbursal
```sql
SELECT
  i.lead_no,
  i.application_number,
  i.sanctioned_amount,
  d.disbursal_number,
  d.disbursal_amount,
  d.disbursal_status
FROM los.los001_inquiry_report i
JOIN reports.los016_disbursal_report d
  ON i.application_number = d.application_number
WHERE i.is_disbursal_done = 'Yes';
```

---

## Data Quality Notes

### NULL Columns (Don't Query)
These columns are schema-defined but entirely NULL:
- voter_id, driving_license_no
- religion
- first_send_for_pd_date, last_pd_done_date
- sanctioned_date (use first_sanction_date instead)
- zone
- psl_remarks, is_psl_applicable
- weaker_category, weaker_subcategory, weaker_remarks, is_weaker_section_applicable
- risk_score, risk_category
- program, loan_type, engine_type
- tentative_ltv
- spoke_branch

### Batch Refresh
- Data is updated via scheduled batch job
- `last_action_date` reflects batch run time, not real-time events
- Changes between batch runs are collapsed

### PII Columns
**Internal use allowed:**
- customer_name, address, date_of_birth
- pan_no, aadhar_no (masked), mobile_no
- sourcing_mobile_no
- lead_created_at_lat, lead_created_at_lng

**Regulatory sensitive (warn before exposing):**
- religion
- weaker_category, weaker_subcategory

---

## Quick Reference

### Active Pipeline Count
```sql
SELECT COUNT(*)
FROM los.los001_inquiry_report
WHERE current_status NOT LIKE '%Rejected%'
  AND current_status != 'Disbursed-File sent to LMS'
  AND is_copy_application = 'No';
```

### Funnel Conversion
```sql
SELECT
  COUNT(*) as inquiries,
  COUNT(CASE WHEN application_number != 'Not_generated' THEN 1 END) as applications,
  COUNT(CASE WHEN is_sanction_done = 'Yes' THEN 1 END) as sanctioned,
  COUNT(CASE WHEN is_disbursal_done = 'Yes' THEN 1 END) as disbursed
FROM los.los001_inquiry_report
WHERE is_copy_application = 'No';
```

### Top Branches
```sql
SELECT
  branch_code,
  branch_name,
  COUNT(*) as count
FROM los.los001_inquiry_report
WHERE is_disbursal_done = 'Yes'
  AND is_copy_application = 'No'
GROUP BY branch_code, branch_name
ORDER BY count DESC
LIMIT 10;
```

---

For full details, business rules, and quirk explanations, see:
- `documentations/los001_inquiry_report_documentation.md`
- `documentations/los016_disbursal_report.md`
