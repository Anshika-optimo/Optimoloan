---
name: analyzing-los-requirements
description: Guide agent on understanding and clarifying LOS data requests
---

# Analyzing LOS Requirements

This skill helps you understand what the user is asking for before querying the database.

## When to Use

Before executing any query, ensure you understand:
1. **What data** is being requested?
2. **Which time period** (dates, quarters, years)?
3. **What filters** should apply (state, branch, product, status)?
4. **What aggregation** is needed (count, sum, average, group by)?
5. **What output format** (table, summary, insights)?

## Question Types

### Count Queries
"How many inquiries..."
"Count of applications..."
"Number of disbursed loans..."

**Clarify:** Time period, filters (state, branch, status)

### Funnel Analysis
"Show me conversion rates..."
"What's the funnel from inquiry to disbursal..."
"Stage-wise drop-offs..."

**Clarify:** Time period, grouping dimension (state, branch, product)

### Comparison Queries
"Compare X vs Y..."
"Top N branches..."
"Which state has..."

**Clarify:** Comparison dimension, metric to compare, time period

### Trend Analysis
"Monthly trends..."
"How has X changed over time..."
"Growth rate of..."

**Clarify:** Time granularity (daily, weekly, monthly), metric

### Customer/Application Lookup
"Show me application APP12345..."
"Find customers with..."
"List all loans from..."

**Clarify:** Specific identifiers, what details to return

## Implicit Assumptions

Unless stated otherwise, assume:
- **Active funnel only** (exclude rejected and disbursed)
- **Exclude copy applications** (is_copy_application = 'No')
- **Current period** if no date specified (current month/quarter)
- **Limit results** to 100 rows for listings

## Ambiguity Resolution

### "Recent"
Ask: "How recent? Last 7 days, 30 days, or current month?"

### "Pending" / "Active"
Ask: "Do you mean in-progress applications (not rejected or disbursed)?"

### "By branch"
Ask: "Do you want sourcing branch or booking branch?"

### "Conversion rate"
Ask: "Which stages? Inquiry to login, login to sanction, or inquiry to disbursal?"

## After Understanding

Once requirements are clear:
1. Confirm your understanding with the user (if ambiguous)
2. Use the querying-los-data skill to generate SQL
3. Execute and present results with context
