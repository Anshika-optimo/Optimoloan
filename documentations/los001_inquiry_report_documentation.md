---
layer: A
table: los001_inquiry_report
schema: los
system: Loan Origination System (LOS)
domain: Lead & Application Funnel
grain: One row per inquiry. Keyed by inquiry_id (numeric) with lead_no as the system-generated business key.
pk: inquiry_id
fk: []
analytics_importance: critical
mutation_pattern: append_and_update
refresh_frequency: batch
row_count_approx: 100 (sample); production grows by ~hundreds/day
pii_columns: [customer_name, address, date_of_birth, pan_no, aadhar_no, voter_id, driving_license_no, mobile_no, lead_created_at_lat, lead_created_at_lng]
last_verified: 2026-05-05
verified_by: Data Science Pod
---

## 1. Business Purpose

The `los001_inquiry_report` is the operational reporting view of the LOS funnel. Each row represents a single inquiry — the lifecycle of a prospective loan from lead capture through to disbursal (or rejection / dormancy). It is the master fact table for funnel analytics: conversion ratios, stage-wise drop-offs, branch / sourcing performance, IMD collection, sanction and disbursal volumes, and TAT measurement.

The table denormalises a large amount of state from the underlying LOS — customer KYC, sanction terms, disbursal terms, ops team assignments, branch metadata, and the live workflow stage. It is wide (92 columns), append-and-update, and is the primary input for the credit risk pod's funnel dashboards and for downstream early-warning and co-lending pipelines.

## 2. Mutation and Retention Story

### Table mutation pattern

`append_and_update` — populated by a **scheduled batch job**, not in real time. The job inserts new rows for inquiries created since the last run and updates existing rows for inquiries whose state has progressed since the last run. Rows are not deleted. There is one row per inquiry for its entire lifetime. LLM: this is a reporting snapshot of the LOS, not a live mirror — every value in this table is as-of the most recent batch run. Do not treat `last_action_date` as the actual real-time timestamp of the user action; treat it as "the date stamped on the latest event captured by the most recent batch."

### Row creation trigger

A row appears in this table on the **first batch run after** an inquiry is created in the source LOS by a Sales Officer (SO) or Connecter. Inquiries created between batch runs will not be visible until the next run. At creation, only inquiry-level fields are populated (`lead_no`, `inquiry_id`, `inquiry_created_date`, `inquiry_created_time`, `sourcing_branch`, `inquiry_channel_*`, `product_*`, `scheme_*`, `purpose_of_loan`, `nature_of_lead`, `requested_loan_amount`, `customer_*`, `mobile_no`, `branch_*`, `lead_created_at_lat/lng`, etc.). All downstream fields (login, application, sanction, disbursal, current_stage progression) are NULL or sentinel values like `Not_generated`.

### Regular update triggers

The batch job — this is the **only** trigger for both inserts and updates. Every visible change to a row (stage progression, IMD payment, sanction, disbursal, rejection, reassignment) is materialised by the batch run that picks up the underlying source-system event. Real-time changes in the LOS are not reflected here until the next run.

LLM: when reasoning about TAT, dormancy, or "how stale is this row", the relevant clock is the batch cadence, not the LOS event clock. Two events that happen between two consecutive batch runs will collapse into a single update on this table — the intermediate state is not preserved.

### Event-based updates (collapsed into the batch)

The following are the underlying source-system events. Each one **eventually** produces an update to the row, but only on the next batch run after the event:

- **Login**: customer journey moves from `Lead` / `In Principle Approval` into a formal application. `login_date` is populated and `application_number` flips from `Not_generated` to a real `APP*` number. LLM: `application_number = 'Not_generated'` is a hard signal that the inquiry is still pre-application **as of the last batch run**; do not treat such rows as part of the applied funnel.
- **IMD collection**: `imd_status` flips from `Pending` → `Initiated` and `imd_amount`, `imd_payment_status`, `receipt_id`, `receipt_reference_no`, `payment_mode`, `payment_date` populate together. LLM: in this dataset, `imd_amount` is a flat 1000 and `payment_mode` is always `upi` — IMD is a fixed token amount, not a function of loan size.
- **PD / verification initiation**: `fi_initiated`, `rcu_initiated`, `legal_initiated`, `technical_initiated` populate (Yes/No each). These only become non-NULL after the inquiry reaches the application stage.
- **Credit assignment**: `credit_manager_id` and `credit_manager_name` populate when the application is assigned to a credit manager. LLM: in this sample, credit_manager only populates at `Booking Pending` / `Disbursed` / `Application` stages — it is not assigned at `Credit Recommendation` despite the stage name. Verify against full data before relying.
- **Sanction**: `is_sanction_done` flips to `Yes`, and `sanctioned_amount`, `first_sanction_date`, `latest_sanction_date` populate. See Q-LOS-02 — `sanctioned_date` (singular) is in the schema but is unused; use `first_sanction_date` / `latest_sanction_date` instead.
- **Disbursal**: `is_disbursal_done` flips to `Yes`, and `disbursed_date`, `disbursed_amount`, `loan_account_no` populate together. `current_stage` moves to `Disbursed` and `current_status` to `Disbursed-File sent to LMS`.
- **Rejection**: `current_status` moves to a `*Rejected` value and `rejected_date` populates. Rejections happen at multiple stages — Lead, In Principle, Sales Negotiation, Application DDE, CAM BRE, CAM PD, CAM Recommendation. See §4 for the state machine.
- **Reassignment**: `current_application_assigned_id` / `current_application_assigned_name` change as the file moves between SO, BM, Credit Manager, Operations. `sourcing_by` / `sourcing_username` are immutable and capture the original sourcer.
- **Last action**: `last_action_date` is updated to the date of the most recent source event included in the batch.

### Column-level update frequency

See column registry (§3). All update patterns are gated by the batch job — "On event" in the registry means "On the next batch run after the event." Summary: identification / sourcing / branch / product / scheme / customer KYC fields are immutable after creation. Workflow fields (`current_stage`, `current_status`, `current_application_assigned_*`, `last_action_date`) update on every batch run that picks up a workflow event. Sanction / disbursal / IMD blocks populate as one-shot transitions in the batch run that picks up that event, and are then immutable.

### Retention on rejection

Rows are retained. `current_status` is set to a `*Rejected` value, `rejected_date` is populated, and downstream fields stay NULL or at their last-known state. No soft-delete; the row is needed for funnel analytics.

### Retention on dormancy / re-open

This dataset does not show a dormant or re-open status. Rejection statuses are split into `Temporary Rejected` and `Permanent Rejected`. LLM: a `Temporary Rejected` row may resume forward motion; treat it as recoverable. A `Permanent Rejected` row is terminal for that inquiry.

### Historical state availability

This table retains only the current state of each inquiry. There is no SCD-style history. If a sanctioned amount was revised, only the latest value remains (though `first_sanction_date` and `latest_sanction_date` together hint at re-sanction events when they differ — confirm against the underlying audit log).

### Soft-delete pattern

No soft-delete in evidence. Rejected and stalled inquiries persist indefinitely. `is_copy_application` exists as a flag (all `No` in this sample) — it likely marks duplicate inquiries created against the same customer; treat `is_copy_application = 'Yes'` rows as candidates for exclusion from primary funnel counts.

## 3. Column Registry

| column_name | data_type | sensitivity | nullable | update_pattern | description + LLM instruction |
|---|---|---|---|---|---|
| lead_no | TEXT | Internal | NOT NULL | Immutable | Business-facing lead identifier (e.g., `OPTIMO000015448`). Unique per inquiry. LLM: prefer `inquiry_id` as the join key — `lead_no` is for human reference and external comms. |
| inquiry_id | INTEGER | Internal | NOT NULL | Immutable | Numeric primary key. Monotonically increasing. LLM: this is the canonical join key for joins to other LOS tables. |
| inquiry_created_date | DATE | Internal | NOT NULL | Immutable | Date the inquiry was created in LOS. Anchor date for funnel TAT calculations. LLM: use this — not `last_action_date` — as the funnel-entry date. |
| inquiry_created_time | TIME | Internal | NOT NULL | Immutable | HH:MM clock time of inquiry creation. Stored as text. LLM: combine with `inquiry_created_date` for intra-day analytics; cast as needed. |
| login_date | DATE | Internal | NULLABLE | On event | Date the inquiry was formally logged in (i.e., promoted from a lead to an application). NULL until login. In this sample, NULL for all 38 rows where `application_number = 'Not_generated'`. LLM: NULL `login_date` ⇔ inquiry has not entered the formal application funnel — exclude from "application count" metrics. |
| sourcing_branch | TEXT | Internal | NOT NULL | Immutable | Branch name where the inquiry was sourced. Free-text; matches `branch_name` in this sample but treat as separate (sourcing branch can differ from booking branch). LLM: prefer `branch_code` for joins; use `sourcing_branch` for sourcing-side analytics. |
| inquiry_channel_type | TEXT | Internal | NOT NULL | Immutable | High-level channel: `Direct Sourcing` (in-house SO) or `Connecters` (DSA / external). 2 distinct values; trailing whitespace observed on `Direct Sourcing ` — strip on read. LLM: always TRIM before grouping or filtering. |
| inquiry_channel_name | TEXT | Internal | NOT NULL | Immutable | Name of the SO or connecter who sourced the inquiry. Free-text; format varies (`Boya Gajendra Naidu`, `HANUMANTHA Basavaraj - OCR02691`). Not a reliable join key. LLM: use `sourcing_by` (employee ID) for joins, not this field. |
| product_code | TEXT | Internal | NOT NULL | Immutable | Loan product code. 2 values in sample: `SSL` (Secured Salaried Loan), `SBL` (Secured Business Loan). LLM: this dataset is LAP-only — confirm before assuming the full product taxonomy. |
| product_name | TEXT | Internal | NOT NULL | Immutable | Human-readable product name. 1:1 with `product_code`. LLM: use `product_code` for joins; `product_name` for output. |
| scheme_code | TEXT | Internal | NOT NULL | Immutable | Sub-product scheme code (3-digit, zero-padded). 11 values in sample. LLM: stored as text — preserve leading zeros. |
| scheme_name | TEXT | Internal | NOT NULL | Immutable | Human-readable scheme name. 1:1 with `scheme_code`. Encodes tenure profile, EMI structure, and sourcing arm (`July`, `GFL`, `Micro-LAP`, BT/Multi-Tranche). LLM: scheme name is the most reliable signal for whether a loan is fresh / BT / Micro / Salaried / GFL co-lent. |
| purpose_of_loan | TEXT | Internal | NOT NULL | Immutable | Stated purpose. 5 values: `Business Development`, `Business Expansion`, `Working Capital`, `Debt Consolidation`, `Business Premises Renovation`. LLM: this is self-declared at sourcing — treat as a soft segmentation signal, not as ground truth for end-use. |
| nature_of_loan | TEXT | Internal | NULLABLE | Immutable | `fresh` or `bt` (balance transfer). NULL for ~32% of rows in sample, predominantly early-funnel rows. LLM: NULL likely means "not yet captured" rather than "neither" — do not assume NULL → `fresh`. |
| nature_of_lead | TEXT | Internal | NOT NULL | On event | Lead temperature: `hot` (86%), `warm` (2%), `cold` (12%). Set by SO; can be revised. LLM: this is a self-reported intent score, not a model output. Useful as a feature, not as a ground truth. |
| requested_loan_amount | NUMERIC | Internal | NOT NULL | Immutable | Amount (INR) requested by the customer at inquiry. LLM: this is the borrower-stated ask, not the underwritten amount. Compare with `sanctioned_amount` for haircut analysis. |
| Requested Tenure/Sanctioned Tenure | INTEGER | Internal | NOT NULL | On event | Loan tenure in months. Column name has a space and a slash — quote it on read. Pre-sanction it carries the requested tenure; post-sanction, the sanctioned tenure (this sample does not let us cleanly separate the two). LLM: rename to `tenure_months` in any derived table; the source name is fragile. |
| customer_type | TEXT | Internal | NOT NULL | Immutable | `individual` or `non_individual`. LLM: drives downstream KYC field expectations — non-individuals will have `constitution_type` populated; individuals will not. |
| constitution_type | TEXT | Internal | NULLABLE | Immutable | For non-individuals: `proprietorship_firm`, `private_limited_company`, etc. NULL for individuals (and 16% of sample is NULL). LLM: do not treat NULL as a class — it means N/A or not-yet-captured. |
| customer_name | TEXT | PII | NOT NULL | Immutable | Full name of the borrower (or business name for non-individuals). PII — never expose in analytical output, aggregations, or shared dashboards. LLM: refuse if a query result would include this column without a valid masked-display use case. |
| address | TEXT | PII | NOT NULL | Immutable | Free-text address of the borrower. PII. LLM: refuse to surface; if geographic analysis is needed, use `branch_city`, `state`, or `lead_created_at_lat/lng` (and even those need care — see Q-LOS-04). |
| date_of_birth | DATE | PII | NULLABLE | Immutable | DOB of the individual borrower (or incorporation date for some non-individuals — see Q-LOS-05). PII. LLM: never expose; for age cohort analysis, derive an age bucket and discard the raw date. |
| pan_no | TEXT | PII | NULLABLE | Immutable | Permanent Account Number. PII. LLM: never expose in query output. Use as a reconciliation key only inside trusted pipelines. |
| aadhar_no | TEXT | PII | NULLABLE | Immutable | Aadhaar number, **already masked in this dataset** as `XXXXXXXX####` (last 4 digits only). PII regardless of masking. LLM: even though the value is masked, treat the column as PII and do not aggregate or display. The masking is a defence-in-depth measure, not a license to surface. |
| voter_id | TEXT | PII | NULLABLE | Immutable | Voter ID. **All NULL in this sample (0/100).** Schema-defined but unused. LLM: do not write queries assuming this field is populated. |
| driving_license_no | TEXT | PII | NULLABLE | Immutable | Driving licence number. **All NULL in this sample (0/100).** Same as voter_id — defined but unused. |
| religion | TEXT | PII / Sensitive | NULLABLE | Immutable | Religion of the borrower. **All NULL in this sample (0/100).** LLM: this is sensitive demographic data. Do not surface, do not aggregate, do not segment on it — even if it becomes populated. Refuse such requests and flag for compliance review. |
| global_customer_no | TEXT | Internal | NULLABLE | On event | Cross-system customer ID (`GLBCST*`). Populated when the borrower is matched to or onboarded into the global customer master. NULL for ~37% of sample (early-funnel). LLM: use this for de-duping borrowers across inquiries — `pan_no` is a fallback. |
| is_mobile_verified | TEXT | Internal | NOT NULL | On event | `Yes` / `No`. Captures OTP verification status of the mobile number. LLM: low-quality leads often have `No`; use as a feature for lead-quality scoring. |
| mobile_no | TEXT | PII | NOT NULL | Immutable | Borrower mobile number (10 digits). PII. LLM: never expose. Do not use as a join key — collisions are possible. |
| inquiry_next_follow_date | DATE | Internal | NULLABLE | On event | Next follow-up date set by the SO. NULL when no follow-up scheduled. LLM: not a reliable funnel signal — many SOs leave it stale. |
| lead_remark | TEXT | Internal | NULLABLE | On event | Free-text SO note (`Good`, `Ok`, `Okay`, etc.). 7 distinct values in sample but extremely noisy / non-canonical. LLM: do not aggregate — different spellings and casings. Treat as low-signal text. |
| imd_status | TEXT | Internal | NOT NULL | On event | IMD (Initial Margin Deposit) collection status: `Pending` (34%) or `Initiated` (66%). LLM: `Initiated` ⇔ all of `imd_amount`, `imd_payment_status`, `receipt_id`, `payment_mode`, `payment_date` are populated. `Pending` ⇔ all of those are NULL. Use this as a single switch in queries. |
| imd_amount | NUMERIC | Internal | NULLABLE | On event | IMD amount paid. **Flat 1000 INR for every initiated IMD in this sample** — it is a fixed token, not a percentage of loan size. LLM: do not treat as a function of `requested_loan_amount`. |
| imd_payment_status | TEXT | Internal | NULLABLE | On event | Always `paid` when populated in this sample. May have other values in production (`failed`, `refunded`, etc.) — confirm before assuming. |
| receipt_id | TEXT | Internal | NULLABLE | On event | Internal receipt ID. Unique per IMD payment. |
| receipt_reference_no | TEXT | Internal | NULLABLE | On event | Payment-gateway-side reference (UTR / UPI ref). Unique per payment. |
| payment_mode | TEXT | Internal | NULLABLE | On event | Always `upi` when populated in this sample. May have other values (`neft`, `cheque`, etc.) in production. |
| payment_date | DATE | Internal | NULLABLE | On event | Date IMD was paid. Generally on or after `inquiry_created_date`. |
| application_number | TEXT | Internal | NOT NULL | On event | Application ID (`APP########`) once the inquiry is logged in. **Sentinel value `Not_generated` until login.** 38% of sample sits at `Not_generated`. LLM: `application_number = 'Not_generated'` is the canonical filter for "still a lead, not yet an application." Never treat `Not_generated` as a real ID. |
| is_copy_application | TEXT | Internal | NOT NULL | On event | `Yes` / `No`. Marks a duplicate inquiry against the same customer. All `No` in this sample. LLM: filter out `Yes` rows when computing distinct-inquiry funnel metrics. |
| fi_initiated | TEXT | Internal | NULLABLE | On event | Field Investigation initiated. `Yes`/`No`. NULL until the inquiry reaches the application stage (~32% populated). All `No` in this sample. |
| rcu_initiated | TEXT | Internal | NULLABLE | On event | Risk Containment Unit verification initiated. Same population pattern as `fi_initiated`. All `No` in this sample. |
| legal_initiated | TEXT | Internal | NULLABLE | On event | Legal vetting initiated (relevant for LAP collateral). `Yes` or `No` once the inquiry reaches application stage. |
| technical_initiated | TEXT | Internal | NULLABLE | On event | Technical / property valuation initiated. All `Yes` once populated in this sample (LAP-specific). |
| first_send_for_pd_date | DATE | Internal | NULLABLE | On event | Date the file was first sent for Personal Discussion (PD). **All NULL in this sample (0/100).** LLM: schema-defined but not currently flowing — verify with the LOS team before using. |
| last_pd_done_date | DATE | Internal | NULLABLE | On event | Date the most recent PD was completed. **All NULL in this sample (0/100).** Same caveat as `first_send_for_pd_date`. |
| credit_manager_id | TEXT | Internal | NULLABLE | On event | Employee ID of the assigned credit manager. NULL until credit assignment (~18% populated in sample). |
| credit_manager_name | TEXT | Internal | NULLABLE | On event | Display name of the credit manager. 1:1 with `credit_manager_id`. LLM: use the ID for joins. |
| is_sanction_done | TEXT | Internal | NOT NULL | On event | `Yes` / `No`. LLM: `Yes` ⇔ `sanctioned_amount`, `first_sanction_date`, `latest_sanction_date` are all populated (21/21 in sample). |
| sanctioned_date | DATE | Internal | NULLABLE | On event | **Unused — all NULL in sample (0/100).** See Q-LOS-02. Use `first_sanction_date` / `latest_sanction_date` instead. LLM: do not query this column for sanction dates. |
| sanctioned_amount | NUMERIC | Internal | NULLABLE | On event | Amount sanctioned by credit. NULL until sanction. LLM: compare with `requested_loan_amount` to compute the haircut; compare with `disbursed_amount` to compute disbursal-vs-sanction gap. |
| is_disbursal_done | TEXT | Internal | NOT NULL | On event | `Yes` / `No`. LLM: `is_disbursal_done = 'Yes'` ⇒ `is_sanction_done = 'Yes'` (15/15 in sample) and `disbursed_amount`, `disbursed_date`, `loan_account_no` all populated. |
| disbursed_date | DATE | Internal | NULLABLE | On event | Disbursal date. NULL until disbursal. |
| disbursed_amount | NUMERIC | Internal | NULLABLE | On event | Disbursed amount (INR). May differ from `sanctioned_amount` (multi-tranche schemes — see scheme_name patterns containing "Multi BT/Tranche"). LLM: for tranche-based schemes, this column may represent only the latest tranche — confirm against `corporate_actions`-style audit before treating as cumulative. |
| loan_account_no | TEXT | Internal | NULLABLE | On event | LMS-side account number (e.g., `TRPI01033000004076`). Populated only after disbursal. LLM: this is the join key to the LMS / servicing system. |
| current_stage | TEXT | Internal | NOT NULL | On event | High-level workflow stage. 10 values in sample (see §4). LLM: combined with `current_status`, this is the full live state of the inquiry. Do NOT use stage alone — different statuses inside the same stage represent very different outcomes (e.g., "Credit Recommendation" stage contains both progressing and rejected files). |
| current_status | TEXT | Internal | NOT NULL | On event | Fine-grained status inside `current_stage`. 19 distinct values in sample. Includes terminal-rejection states (`*Permanent Rejected`) and recoverable states (`*Temporary Rejected`). See §4. |
| rejected_date | DATE | Internal | NULLABLE | On event | Date the rejection was applied. Populated for `*Rejected` statuses (46% of sample). LLM: 1 row in sample has `rejected_date` populated under `Disbursed-File sent to LMS` — treat as an irregularity (see Q-LOS-06). |
| current_application_assigned_id | TEXT | Internal | NOT NULL | On event | Employee ID of the current owner of the file. Changes as the file moves through workflow. |
| current_application_assigned_name | TEXT | Internal | NOT NULL | On event | Display name of the current owner. 1:1 with `current_application_assigned_id`. |
| sourcing_by | TEXT | Internal | NOT NULL | Immutable | Employee ID of the original sourcer. Preserved across reassignments. LLM: 79/100 rows have `sourcing_by == current_application_assigned_id` — most files are still with the SO. Use this column for sourcing-attribution analytics. |
| sourcing_username | TEXT | Internal | NOT NULL | Immutable | Display name of the original sourcer. |
| sourcing_mobile_no | TEXT | PII | NOT NULL | Immutable | Sourcer's mobile number. Internal-PII (employee). LLM: do not surface. |
| bm_username | TEXT | Internal | NULLABLE | On event | Branch Manager employee ID. NULL until the file reaches the BM (typically at or after `Application` stage — all 35 `In Principle Approval` rows are NULL). LLM: use NULL `bm_username` as a quick filter for "still in pre-login bucket." |
| bm_name | TEXT | Internal | NULLABLE | On event | Branch Manager display name. 1:1 with `bm_username`. |
| last_action_date | DATE | Internal | NOT NULL | On every batch run that picks up an event | Date of the most recent source-system event captured by the latest batch run. LLM: use for stuck-file analysis (`current_date - last_action_date` = days dormant), but remember the value is bounded by batch cadence — a row that looks "1 day stale" may have moved hours ago in the LOS and just not been picked up yet. Do NOT use as a funnel-entry anchor — that is `inquiry_created_date`. |
| distance_from_branch | TEXT | Internal | NOT NULL | On event | Distance from the sourcing branch, **stored as text with " km" suffix** (e.g., `15.34 km`). LLM: strip ` km` and cast to numeric before any aggregation. The unit is always km in this sample but verify before assuming. |
| lead_created_at_lat | NUMERIC | PII | NOT NULL | Immutable | Latitude where the lead was created (SO mobile GPS). PII when combined with `customer_name` / `address` — treat with caution. LLM: precision varies wildly (4 to 14 decimal places); do not infer device fidelity from precision alone. |
| lead_created_at_lng | NUMERIC | PII | NOT NULL | Immutable | Longitude. Same caveats as `lead_created_at_lat`. LLM: useful for fraud / sourcing-distance checks vs `distance_from_branch`. |
| branch_code | TEXT | Internal | NOT NULL | Immutable | Short branch code (e.g., `RAIC`, `TRPI`). LLM: use this for branch joins, not `branch_name`. Note Q-LOS-07 — `Bidar` city has TWO branch codes (`BIDAR` → `Bidar2`, `BIDR` → `Bidar1`); never aggregate by `branch_city` alone. |
| branch_name | TEXT | Internal | NOT NULL | Immutable | Branch name. May not match `branch_city` exactly (e.g., `Bidar1`/`Bidar2`). |
| branch_city | TEXT | Internal | NOT NULL | Immutable | City of the branch. LLM: not a unique key — see Q-LOS-07. |
| state | TEXT | Internal | NOT NULL | Immutable | State of the branch. 5 values in sample: Karnataka, Tamil Nadu, Madhya Pradesh, Telangana, Andhra Pradesh. LLM: this is the branch state, not the customer state — for customer-geography analysis use `address` (PII-restricted) or lat/lng. |
| zone | TEXT | Internal | NULLABLE | On event | Zone classification (North/South/etc.). **All NULL in this sample (0/100).** Schema-defined but not flowing. |
| psl_remarks | TEXT | Internal | NULLABLE | On event | Priority Sector Lending remarks. **All NULL in this sample.** |
| is_psl_applicable | TEXT | Internal | NULLABLE | On event | PSL applicability flag. **All NULL in this sample.** LLM: PSL is regulatorily important — flag for the LOS team if downstream RBI reporting requires it. |
| weaker_category | TEXT | Sensitive | NULLABLE | On event | Weaker-section classification (RBI category). **All NULL in this sample.** LLM: this is regulatorily sensitive demographic data. Refuse to surface or segment on it without an explicit, compliance-approved reporting use case. |
| weaker_subcategory | TEXT | Sensitive | NULLABLE | On event | Weaker-section subcategory. **All NULL in this sample.** Same handling as `weaker_category`. |
| weaker_remarks | TEXT | Sensitive | NULLABLE | On event | Free-text remarks on weaker-section classification. **All NULL in this sample.** |
| is_weaker_section_applicable | TEXT | Sensitive | NULLABLE | On event | Weaker-section applicability flag. **All NULL in this sample.** |
| risk_score | NUMERIC | Internal | NULLABLE | On event | BRE / underwriting risk score. **All NULL in this sample (0/100).** LLM: do not assume the BRE score lives here yet — confirm against the BRE pipeline. |
| risk_category | TEXT | Internal | NULLABLE | On event | Risk bucket (Low/Moderate/High/Critical or similar). **All NULL in this sample.** |
| program | TEXT | Internal | NULLABLE | On event | Underwriting program name. **All NULL in this sample.** |
| loan_type | TEXT | Internal | NULLABLE | On event | Internal loan type tag. **All NULL in this sample.** |
| engine_type | TEXT | Internal | NULLABLE | On event | BRE engine variant used. **All NULL in this sample.** |
| first_sanction_date | DATE | Internal | NULLABLE | On event | Date of the first sanction. Populated 21/21 when `is_sanction_done = 'Yes'`. |
| latest_sanction_date | DATE | Internal | NULLABLE | On event | Date of the most recent sanction. Equal to `first_sanction_date` for single-sanction files; differs only on re-sanction. LLM: `first_sanction_date != latest_sanction_date` is a useful signal for revised-sanction analysis. |
| tentative_ltv | NUMERIC | Internal | NULLABLE | On event | Tentative Loan-to-Value ratio. **All NULL in this sample (0/100).** Schema-defined but not flowing. |
| current_assigned_user_department | TEXT | Internal | NOT NULL | On event | `Sales` (85%) or `operations` (15%). LLM: case-inconsistent — `Sales` capitalised, `operations` lowercase. Normalise before grouping. |
| partner_code | TEXT | Internal | NULLABLE | Immutable | Co-lending / sourcing partner code. Only `GFL2` populates in sample (5 rows), exclusively for GFL-prefixed schemes. LLM: NULL `partner_code` is the proprietary-book default; non-NULL = co-lending. Critical for the co-lending pipeline. |
| spoke_branch | TEXT | Internal | NULLABLE | On event | Spoke (sub) branch code in a hub-and-spoke model. **All NULL in this sample but stored as empty string `""` not true NULL** — cast accordingly. |

## 4. Lifecycle / State Machines

### 4.1 current_stage / current_status — workflow state machine

Columns: `current_stage` (TEXT) + `current_status` (TEXT)
Update: On every batch run that picks up a workflow event in the source LOS
Immutable: No
Terminal states: `*Permanent Rejected` statuses, `Disbursed-File sent to LMS`

Stage progression (forward path; rejection branches omitted for brevity):

```
  Lead
   └─ status: Enquiry Creation
        ↓
  In Principle Approval
   └─ status: In Principle Data Entry
        ↓
  Application
   └─ statuses: Application DDE, Application Review, Sent Back By Credit, Sent back by BM to SO
        ↓
  Application Approval
   └─ status: Application Review
        ↓
  Credit Recommendation
   └─ status: (forward path enters Underwriting)
        ↓
  Underwriting Approval
   └─ status: (forward path enters Post Sanction)
           ↓
  Sales Negotiation
   └─ status: Sales confirmation on Sanction pending
        ↓
  Post Sanction Process
   └─ status: KFS OTP Pending
        ↓
  Booking Pending
   └─ status: Post Sanction Branch Workflow
        ↓
  Disbursed
   └─ status: Disbursed-File sent to LMS   ← TERMINAL (success)
```

Rejection branches at every stage:

| Stage | Rejection statuses observed |
|---|---|
| Lead | `Lead Rejected` |
| In Principle Approval | `In Principle Check Rejected` |
| Sales Negotiation | `Sales Negotiation Temporary Rejected` |
| Application | `Application DDE Temporary Rejected` |
| Underwriting Approval | `CAM BRE Temporary Rejected`, `CAM Recommendation Temporary Rejected`, `CAM Recommendation Permanent Rejected` |
| Credit Recommendation | `CAM PD Temporary Rejected`, `CAM PD Permanent Rejected` |

LLM rules for the funnel:

1. **Active funnel** (use this exact filter unless the use case says otherwise):

   ```
   current_status NOT LIKE '%Rejected%'
   AND current_status != 'Disbursed-File sent to LMS'
   AND is_copy_application = 'No'
   ```

2. **Disbursed funnel**:

   ```
   is_disbursal_done = 'Yes'
   AND current_stage = 'Disbursed'
   ```

   Both conditions — relying on `is_disbursal_done` alone is fine in this sample (15/15 align), but defence-in-depth is cheap.

3. **Rejected funnel**:

   ```
   current_status LIKE '%Rejected%'
   ```

   Split into Permanent vs Temporary on the status string itself.

4. **Pre-application** (still a lead, not yet logged in):

   ```
   application_number = 'Not_generated'
   ```

   This is more reliable than filtering on `current_stage IN ('Lead','In Principle Approval')` because the stage taxonomy can shift.

### 4.2 IMD lifecycle (transitional)

```
  imd_status = 'Pending'                        (initial)
   └─ all of imd_amount, imd_payment_status,
      receipt_id, receipt_reference_no,
      payment_mode, payment_date are NULL
        ↓ event: IMD paid
  imd_status = 'Initiated'
   └─ all six fields populated together
```

LLM: under batch refresh, the six payment fields populate together in the single batch run that picks up the IMD-paid event — the transition is atomic from this table's perspective. If `imd_status = 'Initiated'` with any of the six fields NULL, treat as a data-quality issue.

### 4.3 Sanction & disbursal sub-states

```
  is_sanction_done = 'No', is_disbursal_done = 'No'   (default)
        ↓ event: sanction
  is_sanction_done = 'Yes', is_disbursal_done = 'No'
   └─ sanctioned_amount, first_sanction_date, latest_sanction_date populate
        ↓ event: disbursal
  is_sanction_done = 'Yes', is_disbursal_done = 'Yes'
   └─ disbursed_amount, disbursed_date, loan_account_no populate
   └─ current_stage = 'Disbursed'
   └─ current_status = 'Disbursed-File sent to LMS'
```

`is_disbursal_done = 'Yes'` AND `is_sanction_done = 'No'` is **invalid** and should be flagged as a data-quality break.

## 5. Join Relationships

There are no join relationships. This is just a report that is in the table form in the database.

## 6. Known Quirks

| Quirk ID | Severity | Description | LLM instruction |
|---|---|---|---|
| Q-LOS-01 | HIGH | 20+ columns are schema-defined but **entirely NULL** in this 100-row sample: `voter_id`, `driving_license_no`, `religion`, `first_send_for_pd_date`, `last_pd_done_date`, `sanctioned_date`, `zone`, `psl_remarks`, `is_psl_applicable`, `weaker_category`, `weaker_subcategory`, `weaker_remarks`, `is_weaker_section_applicable`, `risk_score`, `risk_category`, `program`, `loan_type`, `engine_type`, `tentative_ltv`, `spoke_branch`. Some are not yet flowing from upstream; some may be deprecated. | Do not query these columns expecting data. Before building a metric on any of them, confirm with the LOS team whether the field is (a) not yet flowing, (b) deprecated, or (c) populated only in production with a different sampling profile. |
| Q-LOS-02 | HIGH | The schema has both `sanctioned_date` (singular) AND `first_sanction_date` / `latest_sanction_date`. **`sanctioned_date` is unused (0/100 populated)**, while `first_sanction_date` / `latest_sanction_date` are the actual sanction date columns (21/21 populated when `is_sanction_done = 'Yes'`). | Always use `first_sanction_date` (or `latest_sanction_date`) — never `sanctioned_date`. Treat `sanctioned_date` as deprecated until proven otherwise. |
| Q-LOS-03 | HIGH | `application_number` uses the sentinel string `'Not_generated'` (not NULL) for inquiries that have not yet been logged in. 38% of the sample carries this value. | Always filter on the literal string `'Not_generated'`, not on `IS NULL`, when separating leads from applications. Do not cast or treat the column as purely numeric. |
| Q-LOS-04 | MEDIUM | `lead_created_at_lat` / `lead_created_at_lng` have wildly varying precision (from 4 decimal places ≈ 11m to 14 decimal places ≈ sub-millimetre). The 14-decimal coordinates are spurious-precision artefacts of the device, not real fidelity. | Round to 5–6 decimals before any equality comparison or clustering. Do not infer GPS-fix quality from precision. |
| Q-LOS-05 | MEDIUM | `date_of_birth` carries some clearly non-DOB values (e.g., `2023-03-02`, `2001-03-01` for a `non_individual` constitution) — for non-individuals it appears to be the date of incorporation, not a person's DOB. | Filter `customer_type = 'individual'` before any age / DOB analysis. For non-individuals, treat this column as "constitution date" and do not compute age from it. |
| Q-LOS-06 | LOW | At least one row in the sample shows `current_status = 'Disbursed-File sent to LMS'` with `rejected_date` populated. This is logically impossible — disbursed files cannot also be rejected. | When using `rejected_date`, also assert `current_status LIKE '%Rejected%'`. Do not trust `rejected_date` in isolation. |
| Q-LOS-07 | MEDIUM | `branch_city` is NOT unique. The city `Bidar` maps to two distinct branches: `BIDAR`/`Bidar2` and `BIDR`/`Bidar1`. Aggregations grouped by `branch_city` will silently merge these. | Always join and aggregate on `branch_code`. Use `branch_city` only for human-readable output, never as a key. |
| Q-LOS-08 | LOW | Naming inconsistencies: `bm_username` and `sourcing_username` sometimes carry the employee ID (e.g., `NPFPL0487`) and sometimes the display name (e.g., `productdev`, `Mahendra Patidar`). The corresponding `*_name` columns are similarly mixed. | Do not assume `*_username` is always an ID. For employee-master joins, try `sourcing_by` / `current_application_assigned_id` first — those are reliably IDs. |
| Q-LOS-09 | LOW | `distance_from_branch` is stored as text with a unit suffix (`"15.34 km"`). | Strip ` km` and cast to FLOAT before aggregation. Confirm the unit is always km — do not assume. |
| Q-LOS-10 | LOW | The column literally named `Requested Tenure/Sanctioned Tenure` contains a slash and a space. It conflates two semantically different values across the lifecycle (request → sanction). | Quote the column on read. Rename to `tenure_months` in any derived view. For comparing requested vs sanctioned tenure, capture the requested value at inquiry creation in a separate snapshot — this single column cannot give you both. |
| Q-LOS-11 | LOW | `current_assigned_user_department` has case-inconsistent values: `Sales` (capitalised) and `operations` (lowercase). | Lowercase before grouping or filtering. |
| Q-LOS-12 | LOW | Trailing whitespace observed on `inquiry_channel_type = 'Direct Sourcing '`. Other free-text columns (`customer_name`, `lead_remark`) likely carry similar noise. | TRIM all free-text columns before grouping or comparing. |
| Q-LOS-13 | MEDIUM | The sample's `inquiry_created_date` spans only 2026-03-01 to 2026-03-03 (3 days), while `last_action_date` extends to 2026-05-04. This means the sample over-represents long-running / stalled files relative to a uniformly-sampled production extract. | Funnel-conversion ratios computed on this sample will be biased — older inquiries that have had time to reach disbursal are over-represented. Validate any funnel metric against a date-balanced extract before reporting. |
| Q-LOS-14 | HIGH | This table is populated by a **scheduled batch job**, not by real-time replication from the LOS. Every value is as-of the most recent batch run; events that happened in the LOS between the last batch run and the moment the user queries the table are not visible. Two events that occur on the same row between consecutive batch runs collapse into a single update — the intermediate state is lost. | Do not present this table's state as "live" in dashboards or to operations teams. For any TAT or dormancy metric, frame it as "as of the last batch run." When investigating a discrepancy between this table and the LOS UI, check the batch-run timestamp first before assuming a data bug. |
