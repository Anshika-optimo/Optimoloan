#!/usr/bin/env python3
"""
Test if multi-tranche cases exist
"""

import sys
sys.path.insert(0, '/home/murari/Desktop/experiments/claude-skills/los-query-agent')

from tools.db import get_connection

def test_multi_tranche():
    """Check if multi-tranche cases exist"""
    conn = None
    cursor = None

    try:
        conn = get_connection()
        cursor = conn.cursor()

        # Check total records
        cursor.execute("""
            SELECT COUNT(*) as total_records
            FROM reports.los016_disbursal_report
        """)
        total = cursor.fetchone()[0]
        print(f"Total records in los016_disbursal_report: {total:,}\n")

        # Check unique applications
        cursor.execute("""
            SELECT COUNT(DISTINCT application_number) as unique_apps
            FROM reports.los016_disbursal_report
        """)
        unique_apps = cursor.fetchone()[0]
        print(f"Unique applications: {unique_apps:,}\n")

        # Check for multi-tranche cases (any status)
        cursor.execute("""
            SELECT
                application_number,
                COUNT(*) as tranche_count,
                STRING_AGG(CAST(disbursal_number AS TEXT) || ': ' || disbursal_status || ' on ' ||
                          COALESCE(TO_CHAR(disbursal_date, 'YYYY-MM-DD'), 'NULL'), ', ' ORDER BY disbursal_number) as disbursal_info
            FROM reports.los016_disbursal_report
            GROUP BY application_number
            HAVING COUNT(*) > 1
            LIMIT 10
        """)

        multi_tranche = cursor.fetchall()

        if multi_tranche:
            print(f"Found {len(multi_tranche)} multi-tranche cases (showing first 10):\n")
            for app_no, count, info in multi_tranche:
                print(f"  {app_no}: {count} tranches")
                print(f"    {info}\n")
        else:
            print("No multi-tranche cases found.")

        # Check disbursal statuses
        cursor.execute("""
            SELECT disbursal_status, COUNT(*)
            FROM reports.los016_disbursal_report
            GROUP BY disbursal_status
            ORDER BY COUNT(*) DESC
        """)

        statuses = cursor.fetchall()
        print("\nDisbursal statuses:")
        for status, count in statuses:
            print(f"  {status}: {count:,}")

    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

if __name__ == "__main__":
    test_multi_tranche()
