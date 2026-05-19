#!/usr/bin/env python3
"""
Analyze time between first and last tranche for multi-tranche cases
"""

import sys
sys.path.insert(0, '/home/murari/Desktop/experiments/claude-skills/los-query-agent')

from tools.db import get_connection
import matplotlib
matplotlib.use('Agg')  # Use non-interactive backend
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from datetime import datetime

def get_multi_tranche_tat():
    """Get time between first and last tranche for multi-tranche cases"""
    conn = None
    cursor = None

    try:
        conn = get_connection()
        cursor = conn.cursor()

        # First, let's check if the disbursal table exists and what columns it has
        check_query = """
        SELECT column_name, data_type
        FROM information_schema.columns
        WHERE table_schema = 'reports'
          AND table_name = 'los016_disbursal_report'
        ORDER BY ordinal_position
        """

        cursor.execute(check_query)
        columns = cursor.fetchall()

        print("Available columns in los016_disbursal_report:")
        for col_name, col_type in columns:
            print(f"  - {col_name}: {col_type}")
        print()

        # Query for multi-tranche analysis
        query = """
        WITH tranche_analysis AS (
            SELECT
                application_number,
                COUNT(*) as tranche_count,
                MIN(disbursal_date) as first_tranche_date,
                MAX(disbursal_date) as last_tranche_date,
                MAX(disbursal_date) - MIN(disbursal_date) as days_between_tranches,
                DATE_TRUNC('month', MAX(disbursal_date)) as last_disbursal_month
            FROM reports.los016_disbursal_report
            WHERE disbursal_date IS NOT NULL
            GROUP BY application_number
            HAVING COUNT(*) > 1  -- Only multi-tranche cases
              AND MAX(disbursal_date) IS NOT NULL  -- Final tranche must be disbursed
              AND MIN(disbursal_date) IS NOT NULL  -- First tranche must be disbursed
              AND MAX(disbursal_date) > MIN(disbursal_date)  -- Must have time between tranches
        )
        SELECT
            last_disbursal_month,
            COUNT(*) as multi_tranche_cases,
            ROUND(AVG(days_between_tranches), 2) as avg_days_between_tranches,
            ROUND(AVG(days_between_tranches / 30.0), 2) as avg_months_between_tranches,
            MIN(days_between_tranches) as min_days,
            MAX(days_between_tranches) as max_days,
            PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY days_between_tranches) as median_days,
            ROUND(AVG(tranche_count), 2) as avg_tranche_count
        FROM tranche_analysis
        GROUP BY last_disbursal_month
        ORDER BY last_disbursal_month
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

def get_overall_multi_tranche_stats():
    """Get overall statistics for multi-tranche cases"""
    conn = None
    cursor = None

    try:
        conn = get_connection()
        cursor = conn.cursor()

        # Query for overall statistics
        query = """
        WITH tranche_analysis AS (
            SELECT
                application_number,
                COUNT(*) as tranche_count,
                MIN(disbursal_date) as first_tranche_date,
                MAX(disbursal_date) as last_tranche_date,
                MAX(disbursal_date) - MIN(disbursal_date) as days_between_tranches
            FROM reports.los016_disbursal_report
            WHERE disbursal_date IS NOT NULL
            GROUP BY application_number
            HAVING COUNT(*) > 1  -- Only multi-tranche cases
              AND MAX(disbursal_date) IS NOT NULL  -- Final tranche must be disbursed
              AND MIN(disbursal_date) IS NOT NULL  -- First tranche must be disbursed
              AND MAX(disbursal_date) > MIN(disbursal_date)  -- Must have time between tranches
        )
        SELECT
            COUNT(*) as total_multi_tranche_cases,
            ROUND(AVG(tranche_count), 2) as avg_tranches_per_case,
            ROUND(AVG(days_between_tranches), 2) as avg_days,
            ROUND(AVG(days_between_tranches / 30.0), 2) as avg_months,
            MIN(days_between_tranches) as min_days,
            MAX(days_between_tranches) as max_days,
            PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY days_between_tranches) as p25_days,
            PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY days_between_tranches) as median_days,
            PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY days_between_tranches) as p75_days,
            PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY days_between_tranches) as p90_days
        FROM tranche_analysis
        """

        cursor.execute(query)
        result = cursor.fetchone()

        # Also get total cases for comparison (cases with at least one disbursed tranche)
        cursor.execute("""
            SELECT COUNT(DISTINCT application_number) as total_cases
            FROM reports.los016_disbursal_report
            WHERE disbursal_date IS NOT NULL
              AND disbursal_status IN ('fully_disbursed', 'partially_disbursed')
        """)
        total_cases = cursor.fetchone()[0]

        return result, total_cases

    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        return None, None
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

def print_summary(monthly_data, overall_data, total_cases):
    """Print multi-tranche TAT summary"""

    if not monthly_data or len(monthly_data) == 0:
        print("No multi-tranche data available")
        return

    print("\n" + "="*130)
    print("MULTI-TRANCHE DISBURSAL ANALYSIS - TIME BETWEEN FIRST & LAST TRANCHE")
    print("="*130)

    # Overall statistics first
    if overall_data:
        (total_multi, avg_tranches, avg_days, avg_months, min_days, max_days,
         p25, median, p75, p90) = overall_data

        multi_tranche_pct = (total_multi / total_cases * 100) if total_cases > 0 else 0

        print(f"\nOVERALL STATISTICS:")
        print("-"*130)
        print(f"  Total Disbursed Cases:           {total_cases:,}")
        print(f"  Multi-Tranche Cases:             {total_multi:,} ({multi_tranche_pct:.1f}% of all cases)")
        print(f"  Single-Tranche Cases:            {total_cases - total_multi:,} ({100 - multi_tranche_pct:.1f}%)")
        print(f"  Average Tranches per Case:       {avg_tranches:.2f}")
        print()
        print(f"  Average Time Between Tranches:   {avg_days:.1f} days  ({avg_months:.2f} months)")
        print(f"  Median Time:                     {median:.1f} days  ({median/30:.2f} months)")
        print(f"  Fastest (same-day 2nd tranche):  {min_days} days")
        print(f"  Slowest:                         {max_days} days  ({max_days/30:.1f} months)")
        print(f"  25th Percentile:                 {p25:.1f} days  ({p25/30:.2f} months)")
        print(f"  75th Percentile:                 {p75:.1f} days  ({p75/30:.2f} months)")
        print(f"  90th Percentile:                 {p90:.1f} days  ({p90/30:.2f} months)")
        print()

    print("="*130)
    print("MONTHLY BREAKDOWN (by Final Disbursal Month):")
    print("-"*130)

    # Header
    print(f"{'Final Disbursal Month':<25} {'Cases':<10} {'Avg Days':<12} {'Avg Months':<12} "
          f"{'Median Days':<12} {'Min Days':<10} {'Max Days':<10} {'Avg Tranches':<12}")
    print("-"*130)

    # Data rows
    total_cases_monthly = 0
    weighted_sum_days = 0

    for row in monthly_data:
        month, cases, avg_days, avg_months, min_days, max_days, median_days, avg_tranches = row
        month_str = month.strftime('%B %Y')
        print(f"{month_str:<25} {cases:>8,}  {avg_days:>10.1f}  {avg_months:>10.2f}  "
              f"{median_days:>10.1f}  {min_days:>8}  {max_days:>8}  {avg_tranches:>10.2f}")
        total_cases_monthly += cases
        weighted_sum_days += float(avg_days) * cases

    print("-"*130)
    overall_avg_days = float(weighted_sum_days) / total_cases_monthly if total_cases_monthly > 0 else 0
    overall_avg_months = float(overall_avg_days) / 30.0
    print(f"{'WEIGHTED AVERAGE':<25} {total_cases_monthly:>8,}  {overall_avg_days:>10.1f}  {overall_avg_months:>10.2f}")
    print("="*130 + "\n")

def create_multi_tranche_chart(monthly_data, overall_data, total_cases):
    """Create multi-tranche TAT visualizations"""

    if not monthly_data or len(monthly_data) == 0:
        print("No data available to chart")
        return

    # Create figure with subplots
    fig = plt.figure(figsize=(16, 10))

    # Extract data
    months = [row[0] for row in monthly_data]
    cases = [row[1] for row in monthly_data]
    avg_days = [row[2] for row in monthly_data]
    avg_months = [row[3] for row in monthly_data]
    median_days = [row[6] / 30.0 for row in monthly_data]  # Convert to months
    avg_tranches = [row[7] for row in monthly_data]

    # 1. Multi-Tranche Cases Volume & Time (Dual Axis)
    ax1 = plt.subplot(2, 2, 1)
    ax1_twin = ax1.twinx()

    # Bar chart for number of cases
    bars = ax1.bar(months, cases, width=20, color='#C5D3E8', alpha=0.6,
                   label='Multi-Tranche Cases', edgecolor='#7895B2', linewidth=1.5)

    # Line chart for average time between tranches
    line = ax1_twin.plot(months, avg_months, marker='o', linewidth=3,
                         color='#C73E1D', label='Avg Months Between Tranches', markersize=8)

    # Add value labels on line
    for i, (month, tat) in enumerate(zip(months, avg_months)):
        ax1_twin.text(month, tat, f'{tat:.2f}', ha='center', va='bottom',
                     fontsize=9, fontweight='bold', color='#8B0000')

    ax1.set_xlabel('Final Disbursal Month', fontsize=11, fontweight='bold')
    ax1.set_ylabel('Number of Cases', fontsize=11, fontweight='bold', color='#7895B2')
    ax1_twin.set_ylabel('Months Between Tranches', fontsize=11, fontweight='bold', color='#C73E1D')
    ax1.set_title('Multi-Tranche Cases: Volume & Time Between Tranches', fontsize=12, fontweight='bold', pad=15)
    ax1.tick_params(axis='y', labelcolor='#7895B2')
    ax1_twin.tick_params(axis='y', labelcolor='#C73E1D')
    ax1.xaxis.set_major_formatter(mdates.DateFormatter('%b\n%Y'))
    ax1.yaxis.grid(True, linestyle='--', alpha=0.3)
    ax1.set_axisbelow(True)

    # Combined legend
    lines1, labels1 = ax1.get_legend_handles_labels()
    lines2, labels2 = ax1_twin.get_legend_handles_labels()
    ax1.legend(lines1 + lines2, labels1 + labels2, loc='upper left')

    # 2. Average vs Median Time Between Tranches
    ax2 = plt.subplot(2, 2, 2)

    x_pos = range(len(months))
    width = 0.35

    bars1 = ax2.bar([p - width/2 for p in x_pos], avg_months, width,
                    label='Average', color='#C73E1D', alpha=0.8,
                    edgecolor='#8B0000', linewidth=1.5)
    bars2 = ax2.bar([p + width/2 for p in x_pos], median_days, width,
                    label='Median', color='#F18F01', alpha=0.8,
                    edgecolor='#a66100', linewidth=1.5)

    ax2.set_xticks(x_pos)
    ax2.set_xticklabels([m.strftime('%b\n%Y') for m in months])
    ax2.set_ylabel('Months Between Tranches', fontsize=11, fontweight='bold')
    ax2.set_title('Average vs Median Time Between Tranches', fontsize=12, fontweight='bold', pad=15)
    ax2.legend()
    ax2.yaxis.grid(True, linestyle='--', alpha=0.3)
    ax2.set_axisbelow(True)

    # 3. Trend Over Time
    ax3 = plt.subplot(2, 2, 3)

    ax3.plot(months, avg_months, marker='o', linewidth=3, markersize=8,
             color='#C73E1D', label='Avg Time Between Tranches', alpha=0.9)

    # Add overall average line
    if overall_data:
        overall_avg_months = overall_data[3]
        ax3.axhline(y=overall_avg_months, color='#2E86AB', linestyle='--',
                   linewidth=2, alpha=0.7, label=f'Overall Avg: {overall_avg_months:.2f} months')

    ax3.set_xlabel('Final Disbursal Month', fontsize=11, fontweight='bold')
    ax3.set_ylabel('Months Between Tranches', fontsize=11, fontweight='bold')
    ax3.set_title('Multi-Tranche TAT Trend', fontsize=12, fontweight='bold', pad=15)
    ax3.legend(loc='upper left')
    ax3.xaxis.set_major_formatter(mdates.DateFormatter('%b\n%Y'))
    ax3.yaxis.grid(True, linestyle='--', alpha=0.3)
    ax3.set_axisbelow(True)

    # 4. Multi-Tranche Distribution & Stats
    ax4 = plt.subplot(2, 2, 4)

    if overall_data and total_cases:
        total_multi, avg_tranches_overall, avg_days_overall, avg_months_overall, min_days, max_days, p25, median, p75, p90 = overall_data

        # Create a summary box
        summary_text = [
            f"Total Cases: {total_cases:,}",
            f"Multi-Tranche: {total_multi:,} ({total_multi/total_cases*100:.1f}%)",
            f"Single-Tranche: {total_cases - total_multi:,} ({(total_cases-total_multi)/total_cases*100:.1f}%)",
            "",
            f"Avg Tranches: {avg_tranches_overall:.2f}",
            "",
            "Time Between Tranches:",
            f"  Average: {avg_months_overall:.2f} months",
            f"  Median: {median/30:.2f} months",
            f"  25th %ile: {p25/30:.2f} months",
            f"  75th %ile: {p75/30:.2f} months",
            f"  90th %ile: {p90/30:.2f} months",
            f"  Range: {min_days}-{max_days} days"
        ]

        # Remove axes
        ax4.axis('off')

        # Create text box
        props = dict(boxstyle='round', facecolor='#E8F4F8', alpha=0.8, edgecolor='#2E86AB', linewidth=2)
        ax4.text(0.5, 0.5, '\n'.join(summary_text), transform=ax4.transAxes,
                fontsize=12, verticalalignment='center', horizontalalignment='center',
                bbox=props, family='monospace', fontweight='bold')

        ax4.set_title('Multi-Tranche Summary Statistics', fontsize=12, fontweight='bold', pad=15)

    # Adjust layout
    plt.tight_layout()

    # Save the chart
    output_file = '/home/murari/Desktop/experiments/claude-skills/los-query-agent/multi_tranche_tat_chart.png'
    plt.savefig(output_file, dpi=300, bbox_inches='tight')
    print(f"Chart saved to: {output_file}")
    plt.close()

    return output_file

if __name__ == "__main__":
    print("Fetching multi-tranche disbursal data...")

    monthly_data = get_multi_tranche_tat()
    overall_data, total_cases = get_overall_multi_tranche_stats()

    if monthly_data and overall_data:
        print(f"Retrieved data for {len(monthly_data)} months\n")
        print_summary(monthly_data, overall_data, total_cases)
        create_multi_tranche_chart(monthly_data, overall_data, total_cases)
    else:
        print("Failed to retrieve data")
