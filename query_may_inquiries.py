#!/usr/bin/env python3
"""
Quick query script to count May 2026 inquiries
"""

import sys
sys.path.insert(0, '/home/murari/Desktop/experiments/claude-skills/los-query-agent')

from tools.db import get_connection

def query_may_inquiries():
    """Count inquiries created in May 2026"""
    conn = None
    cursor = None

    try:
        conn = get_connection()
        cursor = conn.cursor()

        # Query for May 2026 inquiries (corrected schema: reports, not los)
        query = """
        SELECT COUNT(*) as inquiry_count
        FROM reports.los001_inquiry_report
        WHERE inquiry_created_date >= '2026-05-01'
          AND inquiry_created_date < '2026-06-01'
          AND is_copy_application = 'No'
        """

        cursor.execute(query)
        result = cursor.fetchone()

        print(f"\n{'='*60}")
        print(f"Number of inquiries created in May 2026: {result[0]}")
        print(f"(Excluding copy applications)")
        print(f"{'='*60}\n")

        return result[0]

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

if __name__ == "__main__":
    query_may_inquiries()
