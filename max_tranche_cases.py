#!/usr/bin/env python3
"""
Get details of the slowest multi-tranche case for each month
"""

import sys
sys.path.insert(0, '/home/murari/Desktop/experiments/claude-skills/los-query-agent')

from tools.db import get_connection

def get_max_tranche_cases():
    """Get details of cases with maximum tranche gap for each month"""
    conn = None
    cursor = None

    try:
        conn = get_connection()
        cursor = conn.cursor()

        # Query for slowest case per month
        query = """
        WITH tranche_analysis AS (
            SELECT
                application_number,
                COUNT(*) as tranche_count,
                MIN(disbursal_date) as first_tranche_date,
                MAX(disbursal_date) as last_tranche_date,
                MAX(disbursal_date) - MIN(disbursal_date) as days_between_tranches,
                DATE_TRUNC('month', MAX(disbursal_date)) as last_disbursal_month,
                SUM(disbursal_amount) as total_disbursed_amount,
                MAX(sanctioned_amount) as sanctioned_amount
            FROM reports.los016_disbursal_report
            WHERE disbursal_date IS NOT NULL
            GROUP BY application_number
            HAVING COUNT(*) > 1
              AND MAX(disbursal_date) IS NOT NULL
              AND MIN(disbursal_date) IS NOT NULL
              AND MAX(disbursal_date) > MIN(disbursal_date)
        ),
        ranked_cases AS (
            SELECT
                *,
                ROW_NUMBER() OVER (PARTITION BY last_disbursal_month ORDER BY days_between_tranches DESC) as rn
            FROM tranche_analysis
        )
        SELECT
            last_disbursal_month,
            application_number,
            tranche_count,
            first_tranche_date,
            last_tranche_date,
            days_between_tranches,
            total_disbursed_amount,
            sanctioned_amount
        FROM ranked_cases
        WHERE rn = 1
        ORDER BY last_disbursal_month
        """

        cursor.execute(query)
        results = cursor.fetchall()

        # For each case, get detailed tranche information
        detailed_cases = []
        for row in results:
            month, app_no, tranche_count, first_date, last_date, days_gap, total_amt, sanction_amt = row

            # Get tranche-level details
            cursor.execute("""
                SELECT
                    disbursal_number,
                    disbursal_date,
                    disbursal_amount,
                    disbursal_status,
                    undisbursed_amount,
                    scheme_name,
                    product_name,
                    state,
                    branch_name,
                    sanctioned_amount,
                    current_stage,
                    current_status,
                    inquiry_created_date,
                    login_date
                FROM reports.los016_disbursal_report
                WHERE application_number = %s
                ORDER BY disbursal_number
            """, (app_no,))

            tranche_details = cursor.fetchall()

            detailed_cases.append({
                'month': month,
                'app_no': app_no,
                'summary': row,
                'tranches': tranche_details
            })

        return detailed_cases

    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        return None
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

def print_case_details(cases):
    """Print detailed case information"""

    if not cases or len(cases) == 0:
        print("No data available")
        return

    print("\n" + "="*120)
    print("SLOWEST MULTI-TRANCHE CASE FOR EACH MONTH (MAX TIME BETWEEN TRANCHES)")
    print("="*120)

    for idx, case in enumerate(cases, 1):
        month = case['month']
        app_no = case['app_no']
        summary = case['summary']
        tranches = case['tranches']

        month_str = month.strftime('%B %Y')
        tranche_count, first_date, last_date, days_gap, total_amt, sanction_amt = summary[2:]

        print(f"\n{'#'*120}")
        print(f"CASE #{idx}: {month_str}")
        print(f"{'#'*120}")
        print(f"\n{'='*120}")
        print(f"APPLICATION: {app_no}")
        print(f"{'='*120}")

        # Summary section
        print(f"\n📊 SUMMARY:")
        print(f"  Time Between 1st & Last Tranche: {days_gap} days ({days_gap/30:.2f} months)")
        print(f"  First Tranche Date:              {first_date}")
        print(f"  Last Tranche Date:               {last_date}")
        print(f"  Number of Tranches:              {tranche_count}")
        print(f"  Sanctioned Amount:               ₹{sanction_amt:,.2f}")
        print(f"  Total Disbursed:                 ₹{total_amt:,.2f}")

        # Basic info from first tranche
        if tranches and len(tranches) > 0:
            first_tranche = tranches[0]
            inquiry_date = first_tranche[12] if first_tranche[12] else "N/A"
            login_date = first_tranche[13] if first_tranche[13] else "N/A"
            product = first_tranche[6]
            scheme = first_tranche[5]
            state = first_tranche[7]
            branch = first_tranche[8]
            current_stage = first_tranche[10]
            current_status = first_tranche[11]

            print(f"\n📋 CASE DETAILS:")
            print(f"  Product:                         {product}")
            print(f"  Scheme:                          {scheme}")
            print(f"  State:                           {state}")
            print(f"  Branch:                          {branch}")
            print(f"  Inquiry Created:                 {inquiry_date}")
            print(f"  Login Date:                      {login_date}")
            print(f"  Current Stage:                   {current_stage}")
            print(f"  Current Status:                  {current_status}")

        # Tranche breakdown
        print(f"\n💰 TRANCHE BREAKDOWN:")
        print(f"{'-'*120}")
        print(f"{'Tranche':<10} {'Date':<15} {'Amount':<18} {'Status':<22} {'Undisbursed':<18} {'Days from 1st':<15}")
        print(f"{'-'*120}")

        for t in tranches:
            t_num = t[0]
            t_date = t[1] if t[1] else "Not Disbursed"
            t_amount = f"₹{t[2]:,.2f}" if t[2] else "N/A"
            t_status = t[3]
            t_undisbursed = f"₹{t[4]:,.2f}" if t[4] else "₹0.00"

            # Calculate days from first tranche
            if t[1] and first_date:
                days_from_first = (t[1] - first_date).days
            else:
                days_from_first = "N/A"

            print(f"{t_num:<10} {str(t_date):<15} {t_amount:<18} {t_status:<22} {t_undisbursed:<18} {str(days_from_first):<15}")

        print(f"{'-'*120}")

        # Timeline visualization
        if first_date and last_date:
            print(f"\n📅 TIMELINE:")
            print(f"  Inquiry → 1st Tranche:           {(first_date - inquiry_date).days if inquiry_date != 'N/A' else 'N/A'} days")
            print(f"  1st Tranche → Last Tranche:      {days_gap} days ⚠️ (SLOWEST FOR {month_str})")
            if inquiry_date != 'N/A':
                print(f"  Total (Inquiry → Last Tranche):  {(last_date - inquiry_date).days} days")

    print(f"\n{'='*120}")
    print(f"ANALYSIS COMPLETE - {len(cases)} CASES REVIEWED")
    print(f"{'='*120}\n")

if __name__ == "__main__":
    print("Fetching slowest multi-tranche case for each month...")

    cases = get_max_tranche_cases()

    if cases:
        print(f"Retrieved {len(cases)} cases (one per month)\n")
        print_case_details(cases)
    else:
        print("Failed to retrieve data")
