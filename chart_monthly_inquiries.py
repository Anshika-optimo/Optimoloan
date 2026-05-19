#!/usr/bin/env python3
"""
Create a chart of monthly inquiries from business inception
"""

import sys
sys.path.insert(0, '/home/murari/Desktop/experiments/claude-skills/los-query-agent')

from tools.db import get_connection
import matplotlib
matplotlib.use('Agg')  # Use non-interactive backend
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from datetime import datetime

def get_monthly_inquiries():
    """Get monthly inquiry counts from inception"""
    conn = None
    cursor = None

    try:
        conn = get_connection()
        cursor = conn.cursor()

        # Query for monthly inquiry counts
        query = """
        SELECT
            DATE_TRUNC('month', inquiry_created_date) as month,
            COUNT(*) as inquiry_count
        FROM reports.los001_inquiry_report
        WHERE is_copy_application = 'No'
        GROUP BY DATE_TRUNC('month', inquiry_created_date)
        ORDER BY month
        """

        cursor.execute(query)
        results = cursor.fetchall()

        return results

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

def create_chart(data):
    """Create a chart from monthly inquiry data"""

    if not data or len(data) == 0:
        print("No data available to chart")
        return

    # Extract months and counts
    months = [row[0] for row in data]
    counts = [row[1] for row in data]

    # Print summary statistics
    print("\n" + "="*80)
    print("MONTHLY INQUIRY SUMMARY")
    print("="*80)
    print(f"Business Started: {months[0].strftime('%B %Y')}")
    print(f"Latest Data: {months[-1].strftime('%B %Y')}")
    print(f"Total Months: {len(months)}")
    print(f"Total Inquiries: {sum(counts):,}")
    print(f"Average per Month: {sum(counts)/len(counts):.1f}")
    print(f"Highest Month: {months[counts.index(max(counts))].strftime('%B %Y')} ({max(counts):,} inquiries)")
    print(f"Lowest Month: {months[counts.index(min(counts))].strftime('%B %Y')} ({min(counts):,} inquiries)")
    print("="*80)
    print("\nMONTH-BY-MONTH BREAKDOWN:")
    print("-"*80)
    for month, count in zip(months, counts):
        print(f"{month.strftime('%B %Y'):20} : {count:5,} inquiries")
    print("="*80 + "\n")

    # Create figure with larger size
    fig, ax = plt.subplots(figsize=(14, 7))

    # Create bar chart
    bars = ax.bar(months, counts, width=20, color='#2E86AB', alpha=0.8, edgecolor='#1a4d6d', linewidth=1.5)

    # Add value labels on top of bars
    for bar in bars:
        height = bar.get_height()
        ax.text(bar.get_x() + bar.get_width()/2., height,
                f'{int(height):,}',
                ha='center', va='bottom', fontsize=9, fontweight='bold')

    # Formatting
    ax.set_xlabel('Month', fontsize=12, fontweight='bold')
    ax.set_ylabel('Number of Inquiries', fontsize=12, fontweight='bold')
    ax.set_title('Monthly Inquiry Volume - Since Business Inception',
                 fontsize=14, fontweight='bold', pad=20)

    # Format x-axis dates
    ax.xaxis.set_major_formatter(mdates.DateFormatter('%b\n%Y'))
    ax.xaxis.set_major_locator(mdates.MonthLocator(interval=1))

    # Rotate x-axis labels if needed
    plt.xticks(rotation=0, ha='center')

    # Add grid for better readability
    ax.yaxis.grid(True, linestyle='--', alpha=0.3, zorder=0)
    ax.set_axisbelow(True)

    # Format y-axis with comma thousands separator
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, p: f'{int(x):,}'))

    # Add trend line
    if len(months) > 1:
        from numpy import polyfit, poly1d
        # Convert dates to numbers for trend calculation
        x_numeric = mdates.date2num(months)
        z = polyfit(x_numeric, counts, 1)
        p = poly1d(z)
        trend_line = p(x_numeric)
        ax.plot(months, trend_line, "r--", alpha=0.5, linewidth=2, label='Trend')
        ax.legend(loc='upper left')

    # Adjust layout to prevent label cutoff
    plt.tight_layout()

    # Save the chart
    output_file = '/home/murari/Desktop/experiments/claude-skills/los-query-agent/monthly_inquiries_chart.png'
    plt.savefig(output_file, dpi=300, bbox_inches='tight')
    print(f"Chart saved to: {output_file}")

    # Note: plt.show() removed for non-interactive mode
    plt.close()

    return output_file

if __name__ == "__main__":
    print("Fetching monthly inquiry data...")
    data = get_monthly_inquiries()

    if data:
        print(f"Retrieved {len(data)} months of data\n")
        create_chart(data)
    else:
        print("Failed to retrieve data")
