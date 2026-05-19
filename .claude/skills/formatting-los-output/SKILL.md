---
name: formatting-los-output
description: Format and present LOS query results with business context and insights
---

# Formatting LOS Output

This skill guides you on presenting query results effectively.

## Result Formatting

### Numbers
- **Counts:** Add commas for thousands: `1,234`
- **Amounts:** Add ₹ symbol: `₹5,00,000` or `₹5.0 lakhs`
- **Percentages:** Add % with 2 decimals: `15.67%`
- **Dates:** Format as `DD-MMM-YYYY`: `15-Mar-2026`

### Tables
Use markdown tables for structured data:
```
| Column 1 | Column 2 | Column 3 |
|----------|----------|----------|
| Value 1  | Value 2  | Value 3  |
```

- Keep tables readable (limit columns if too wide)
- Align numbers to the right
- Sort by most relevant column

### NULL Handling
- Display NULL as `-` or `N/A` (not as "None" or empty)
- Explain what NULL means in context

## Business Context

Always provide context with numbers:

### Good Example:
> There are **1,234 active inquiries** in the pipeline as of March 2026. Of these:
> - 456 (37%) are still in the lead stage (not yet logged in)
> - 567 (46%) are in underwriting (Application to Post Sanction)
> - 211 (17%) are awaiting disbursal (Post Sanction to Booking Pending)

### Bad Example:
> Count: 1234

## Insights

Go beyond raw numbers - provide insights:

### For Counts
- Compare to previous period if possible
- Identify trends or anomalies
- Note if numbers are higher/lower than expected

### For Conversion Rates
- Highlight strongest and weakest stages
- Identify bottlenecks
- Compare across dimensions (states, branches, products)

### For Branch Performance
- Rank by key metric
- Note outliers (very high or very low)
- Consider both volume and conversion

## Key Metrics Explanation

When presenting metrics, explain what they mean:

**Inquiry:** Initial loan request entered in the system
**Login:** Application formally started (login fees collected)
**Sanction:** Loan amount approved by credit team
**Disbursal:** Money transferred to customer

**Conversion Rate:** % of inquiries that reach disbursal
**TAT (Turnaround Time):** Days from inquiry to disbursal
**Funnel Stage:** Current position in the workflow

## Follow-Up Suggestions

After presenting results, suggest relevant follow-ups:

After showing inquiry counts:
> *Would you like to see the breakdown by state or product type?*

After funnel analysis:
> *Should I analyze what's causing drop-offs at the Credit Recommendation stage?*

After branch performance:
> *Want to see trends over time for the top branches?*

## Error Messages

Format errors clearly:

### Connection Errors
> ❌ **Database Connection Error**
> Unable to connect to the database. Please check:
> - VPN connection (if required)
> - Database credentials in .env file
> - Network connectivity

### Query Errors
> ❌ **Query Error: Table not found**
> The table `los.inquiry_report` doesn't exist. Did you mean `los.los001_inquiry_report`?
> Use the `list_tables` tool to see all available tables.

### No Results
> ℹ️ **No Results Found**
> Your query returned no results. This might be because:
> - Date range is too restrictive (try expanding dates)
> - Filters exclude all rows (check your WHERE conditions)
> - Table is empty for this time period

## Summary vs Detail

**For simple queries:** Provide a brief summary
> "There were 1,234 inquiries created in March 2026."

**For complex queries:** Show summary + table + insights
> "Conversion Analysis by State:
> [Summary paragraph]
> [Table with data]
> [Key insights]"

## Final Check

Before presenting:
- ✅ Numbers formatted (commas, symbols, decimals)
- ✅ Context provided (what the numbers mean)
- ✅ Insights included (not just raw data)
- ✅ Follow-ups suggested (if appropriate)
- ✅ Errors explained clearly (if any)
