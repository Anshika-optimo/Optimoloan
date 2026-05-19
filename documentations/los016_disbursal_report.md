---
layer: A
table: los016_disbursal_report
schema: reports
system: Synoriq Postegres DB - LOS 
domain: Loan Disbursals
grain: One row per disbursal tranche for each application number that got disbursed. Each application will have at least 1 row regardless of weather disbursal actually happens or not.  
---

## 1. Business Purpose

los016_disbursal_report table tracks the status of each application in underwriting and disbursal pipeline, until the application is rejected or all tranches of it are disbursed. This table can be used for live tracking of the current status of every application pre sanction and disbursal status post sanction. Useful for analysis related to funnel from application to disbursal, monthly business done metrics and total time taken to completely disburse sanctioned loans. 


## 2. Mutation and Retention Story

### Table mutation pattern

`append_and_update` — Each row has the `current_status` of each application, which keeps getting updated as it moves through the underwriting process. .

### Row creation trigger

Once an application is sanctioned and 1st tranche is disbursed, the row gets frozen and more rows are created for the same application number for disbursal of each subsequent tranche, with all features remaining same, but the `disbursal_year`, `disbursal_quarter`, `disbursal_month`, `disbursal_date`, `disbursal_number` (tranche number of that application), `disbursal_amount`, `disbursal_status`,  `disbursal_maker_date`, `disbursal_maker_by`, `disbursal_maker_name` of that tranche.

- **current_status revision**: `current_status` and `current_stage` of an application get updated based on the status in LOS.
- **new tranche row creation**: whenever a new tranche of an `application_number` is disbursed, new row is created 


### Column-level update frequency

| Column | Update pattern |
|---|---|
| lead_number, inquiry_id, inquiry_created_date, login_date, application_number, loan_application_no, global_customer_id, customer_name, product_code, product_name, sanctioned_date, sanctioned_amount, sanctioned_tenure, sanctioned_roi, emi_cycle, sourcing_user_id, sourcing_user_name, sourcing_designation, branch_name, state| Immutable — set at row creation |
| disbursal_status | Updated on event: partially_disbursed → fully_disbursed |
| current_stage, current_status | Updated as the application goes through the underwriting process |
| disbursal_year, disbursal_quarter, disbursal_month, disbursal_date, disbursal_number, disbursal_amount| immutable in a row, updated value in new row created for every tranche disbursed for an application|

### Retention

Rows are never deleted. 

### Historical state availability

Until disbursal, each application row just updates current_stage and current_status column values. Once disbursed, the row is freezed and a new row is created for the application for each subsequent tranche disbursal. So only the latest application_status before rejection or disbursal is available. But disbursal details of each tranche is maintained through seperate rows.

### Soft-delete pattern

No physical deletion.

## 3. Column Registry

| column_name | data_type | sensitivity | nullable | update_pattern | description + LLM instruction |
|---|---|---|---|---|---|
| lead_number | TEXT | Internal | NOT NULL | Immutable | Unique identifier of an applicant or lead that comes for loan enquiry |
| inquiry_id | NUMERIC | Internal | NOT NULL | Immutable | Unique identifier of each loan inquiry. LLM: a single lead may inquire for multiple loans, each with its own unique inquiry_id. This could usually be because of technical issue, or first inquiry not getting approved, so applicant might inquire for different terms or a different collateral |
| inquiry_created_date | DATE | Internal | NOT NULL | Immutable | The date on which loan inquiry is entered in the system and inquiry_id was created. The login fees has not been collected at this point yet |
| login_date | DATE | Internal | NOT NULL | Immutable | The date when login fees was collected and now the inquiry has become and application. This is when underwriting process starts |
| application_number | TEXT | Internal | NOT NULL | Immutable | Unique identifier of an application post collection of login fees. just like inquiry_id, one lead could have multiple applications |
| loan_application_no | TEXT | Internal | NULLABLE | Immutable | Unique identifier of an application once it has been approved for loan, money disbursed (at least 1 tranche) and moved to LMS. LLM: this value is null for applicaitons for which loan was not sanctioned for any reason, or is in underwriting pipeline and has not been sanctioned yet |
| global_customer_id | TEXT | Internal | NOT NULL | Immutable | Unique identifier of the main applicant of the application. It is the non-individual business applicant in case of business loans or the main individual applicant in case of salaried loans |
| customer_name | TEXT | Internal | NOT NULL | Immutable | Name of the main applicant |
| product_code | TEXT | Internal | NOT NULL | Immutable | Type of loan product among: SBL, SSL, UBL, EPL |
| product_name | TEXT | Internal | NOT NULL | Immutable | Type of loan product (full form) among: Secured Business Loan, Secured Salaried Loan, Unsecured Business Loan, Employee Personal Loan |
| current_stage | TEXT | Internal | NOT NULL | Updates as per LOS | The stage of underwriting the application is in.|
| current_status | TEXT | Internal | NOT NULL | Updates as per LOS | The exact current status of application. Current status is subset of underwriting stages|
| sanctioned_date | DATE | Internal | NULLABLE | Immutable | Date on which the loan was sanctioned. NULL for applications which are still in underwriting or were rejected.|
| sanctioned_amount | NUMERIC | Internal | NULLABLE | Immutable | Amount sanctioned. NULL for applications which are still in underwriting or were rejected.|
| sanctioned_tenure | NUMERIC | Internal | NULLABLE | Immutable | Loan tenure agreed upon during sanction. NULL for applications which are still in underwriting or were rejected.|
| sanctioned_roi | NUMERIC | Internal | NULLABLE | Immutable | Rate of interest agreed upon during sanction. NULL for applications which are still in underwriting or were rejected.|
| emi_cycle | NUMERIC | Internal | NULLABLE | Immutable | The day of the month on which the emi due date is. NULL for applications which are still in underwriting or were rejected.|
| sourcing_user_id | TEXT | Internal | NOT NULL | Immutable | Employee id of the employee who sourced the lead|
| sourcing_user_name | TEXT | Internal | NOT NULL | Immutable | Name of the employee who sourced the lead|
| sourcing_designation | TEXT | Internal | NOT NULL | Immutable | Designation of the employee who sourced the lead|
| branch_name | TEXT | Internal | NOT NULL | Immutable | Branch from which lead was sourced|
| state | TEXT | Internal | NOT NULL | Immutable | State from which lead was sourced|
| disbursal_status | TEXT | Internal | NULLABLE | Immutable | partially_disbursed for all tranches before the final tranche. fully_disbursed in the final tranche row of the application. NULL for applications which are still in underwriting or were rejected.|
| disbursal_year | TEXT | Internal | NULLABLE | Immutable | The financial year in which the tranche was disbursed. LLM: this is immutable at row level. new row created for every subsequent tranche disbursal. NULL for applications which are still in underwriting or were rejected.|
| disbursal_quarter | TEXT | Internal | NULLABLE | Immutable | The financial quarter in which the tranche was disbursed. LLM: this is immutable at row level. new row created for every subsequent tranche disbursal. NULL for applications which are still in underwriting or were rejected.|
| disbursal_month | TEXT | Internal | NULLABLE | Immutable | The month in which the tranche was disbursed. LLM: this is immutable at row level. new row created for every subsequent tranche disbursal. NULL for applications which are still in underwriting or were rejected.|
| disbursal_date | TEXT | Internal | NULLABLE | Immutable | The date on which the tranche was disbursed. LLM: this is immutable at row level. new row created for every subsequent tranche disbursal. NULL for applications which are still in underwriting or were rejected.|
| disbursal_number | TEXT | Internal | NULLABLE | Immutable | Tranche number of the tranche disbursed. LLM: this is immutable at row level. new row created for every subsequent tranche disbursal. NULL for applications which are still in underwriting or were rejected.|
| disbursal_amount | TEXT | Internal | NULLABLE | Immutable | Amount disbursed in the tranche. LLM: this is immutable at row level. new row created for every subsequent tranche disbursal. NULL for applications which are still in underwriting or were rejected.|


### Underwriting Stage-status mapping
     Stage                          Status
Application           |	Application DDE Permanent Rejected
Application           |	Application DDE
Application           |	Auto Rejected
Application           |	Sent Back By Credit
Application           |	Sent back by BM to SO
Application Approval  |	Application Review Permanent Rejected
Application Approval  |	Auto Rejected
Application Approval  |	Application Review Temporary Rejected
Application Approval  |	Application Review
Booking Pending	      | Auto Rejected
Booking Pending	      | Booking and OTC Clearance Pending
Booking Pending	      | Post Sanction Branch Workflow
Credit Recommendation |	CAM BRE Permanent Rejected
Credit Recommendation |	Auto Rejected
Credit Recommendation |	CAM PD Pending
Credit Recommendation |	CAM PD Temporary Rejected
Disbursed             |	Disbursed-File sent to LMS
Disbursement Process  |	Booked and OTC Clearance by BM
Disbursement Process  |	Auto Rejected
Disbursement Process  |	B&O Approval by Credit  Permanent Reject
Disbursement Process  |	Payment Maker Permanent Rejected
In Principle Approval |	In Principle Check Rejected
In Principle Approval |	In Principle Data Entry
In Principle Approval |	Auto Rejected
PDD                   |	Pdd Approval
PDD                   |	PDD Done
PDD                   |	PDD Checker
PDD                   |	PDD Maker
Post Sanction Process |	KFS Rejected By Customer
Post Sanction Process |	KFS OTP Pending
Sales Negotiation     |	Sales Negotiation Permanent Rejected
Sales Negotiation     |	Sales confirmation on Sanction pending
Sales Negotiation     |	Sales Negotiation Temporary Rejected
Sales Negotiation     |	Auto Rejected
Sales Negotiation     |	Sales Negotiation Review Pending
Sanction              |	Final Sanction Permanent Rejected
Sanction              |	Final Sanction Temporary Rejected
Soft Sanction         |	Auto Rejected
Soft Sanction         |	Soft Sanction Permanent Rejected
Soft Sanction         |	Soft Sanction Temporary Rejected
Underwriting Approval |	Underwriting Pending
Underwriting Approval |	Underwriting Temporary Rejected
Underwriting Approval |	Auto Rejected
Underwriting Approval |	Underwriting Permanent Rejected
Underwriting Approval |	CAM Recommendation Temporary Rejected
Underwriting Approval |	CAM Recommendation Pending
Underwriting Approval |	CAM Recommendation Permanent Rejected

