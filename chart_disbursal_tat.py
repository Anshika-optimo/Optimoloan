#!/usr/bin/env python3
"""
Analyze time-to-disbursal (TAT) for cases disbursed each month
"""

import sys
sys.path.insert(0, '/home/murari/Desktop/experiments/claude-skills/los-query-agent')

from tools.db import get_connection
import matplotlib
matplotlib.use('Agg')  # Use non-interactive backend
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from datetime import datetime

def get_disbursal_tat():
    """Get TAT (days) for cases disbursed in each month"""
    conn = None
    cursor = None

    try:
        conn = get_connection()
        cursor = conn.cursor()

        # Query for TAT analysis grouped by disbursal month
        query = """
        SELECT
            DATE_TRUNC('month', disbursed_date) as disbursal_month,
            COUNT(*) as cases_disbursed,
            ROUND(AVG(disbursed_date - inquiry_created_date), 2) as avg_days_to_disbursal,
            ROUND(AVG((disbursed_date - inquiry_created_date) / 30.0), 2) as avg_months_to_disbursal,
            MIN(disbursed_date - inquiry_created_date) as min_days,
            MAX(disbursed_date - inquiry_created_date) as max_days,
            PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY disbursed_date - inquiry_created_date) as median_days
        FROM reports.los001_inquiry_report
        WHERE is_disbursal_done = 'Yes'
          AND is_copy_application = 'No'
          AND disbursed_date IS NOT NULL
          AND inquiry_created_date IS NOT NULL
        GROUP BY DATE_TRUNC('month', disbursed_date)
        ORDER BY disbursal_month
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

def get_overall_tat_distribution():
    """Get distribution of TAT across all disbursed cases"""
    conn = None
    cursor = None

    try:
        conn = get_connection()
        cursor = conn.cursor()

        # Query for overall TAT statistics
        query = """
        SELECT
            COUNT(*) as total_cases,
            ROUND(AVG(disbursed_date - inquiry_created_date), 2) as avg_days,
            ROUND(AVG((disbursed_date - inquiry_created_date) / 30.0), 2) as avg_months,
            MIN(disbursed_date - inquiry_created_date) as min_days,
            MAX(disbursed_date - inquiry_created_date) as max_days,
            PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY disbursed_date - inquiry_created_date) as p25_days,
            PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY disbursed_date - inquiry_created_date) as median_days,
            PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY disbursed_date - inquiry_created_date) as p75_days,
            PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY disbursed_date - inquiry_created_date) as p90_days
        FROM reports.los001_inquiry_report
        WHERE is_disbursal_done = 'Yes'
          AND is_copy_application = 'No'
          AND disbursed_date IS NOT NULL
          AND inquiry_created_date IS NOT NULL
        """

        cursor.execute(query)
        result = cursor.fetchone()

        return result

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

def print_summary(monthly_data, overall_data):
    """Print TAT summary tables"""

    if not monthly_data or len(monthly_data) == 0:
        print("No disbursal data available")
        return

    print("\n" + "="*120)
    print("TIME-TO-DISBURSAL (TAT) ANALYSIS - BY DISBURSAL MONTH")
    print("="*120)

    # Overall statistics first
    if overall_data:
        total_cases, avg_days, avg_months, min_days, max_days, p25, median, p75, p90 = overall_data
        print(f"\nOVERALL STATISTICS (All {total_cases:,} Disbursed Cases):")
        print("-"*120)
        print(f"  Average TAT:    {avg_days:.1f} days  ({avg_months:.1f} months)")
        print(f"  Median TAT:     {median:.1f} days  ({median/30:.1f} months)")
        print(f"  Fastest:        {min_days} days  ({min_days/30:.1f} months)")
        print(f"  Slowest:        {max_days} days  ({max_days/30:.1f} months)")
        print(f"  25th Percentile: {p25:.1f} days")
        print(f"  75th Percentile: {p75:.1f} days")
        print(f"  90th Percentile: {p90:.1f} days")
        print()

    print("="*120)
    print("MONTHLY BREAKDOWN:")
    print("-"*120)

    # Header
    print(f"{'Disbursal Month':<20} {'Cases':<10} {'Avg Days':<12} {'Avg Months':<12} {'Median Days':<12} {'Min Days':<10} {'Max Days':<10}")
    print("-"*120)

    # Data rows
    total_cases = 0
    weighted_sum_days = 0

    for row in monthly_data:
        month, cases, avg_days, avg_months, min_days, max_days, median_days = row
        month_str = month.strftime('%B %Y')
        print(f"{month_str:<20} {cases:>8,}  {avg_days:>10.1f}  {avg_months:>10.2f}  {median_days:>10.1f}  {min_days:>8}  {max_days:>8}")
        total_cases += cases
        weighted_sum_days += avg_days * cases

    print("-"*120)
    overall_avg_days = float(weighted_sum_days) / total_cases if total_cases > 0 else 0
    overall_avg_months = float(overall_avg_days) / 30.0
    print(f"{'WEIGHTED AVERAGE':<20} {total_cases:>8,}  {overall_avg_days:>10.1f}  {overall_avg_months:>10.2f}")
    print("="*120 + "\n")

def create_tat_chart(monthly_data, overall_data):
    """Create TAT visualization"""

    if not monthly_data or len(monthly_data) == 0:
        print("No data available to chart")
        return

    # Create figure with subplots
    fig = plt.figure(figsize=(16, 10))

    # Extract data
    months = [row[0] for row in monthly_data]
    cases = [row[1] for row in monthly_data]
    avg_months_tat = [row[3] for row in monthly_data]
    median_days = [row[6] / 30.0 for row in monthly_data]  # Convert to months

    # 1. Average TAT by Disbursal Month (Line + Bar)
    ax1 = plt.subplot(2, 2, 1)
    ax1_twin = ax1.twinx()

    # Bar chart for number of cases
    bars = ax1.bar(months, cases, width=20, color='#C5D3E8', alpha=0.6,
                   label='Cases Disbursed', edgecolor='#7895B2', linewidth=1.5)

    # Line chart for average TAT
    line = ax1_twin.plot(months, avg_months_tat, marker='o', linewidth=3,
                         color='#2E86AB', label='Avg TAT (Months)', markersize=8)

    # Add value labels on line
    for i, (month, tat) in enumerate(zip(months, avg_months_tat)):
        ax1_twin.text(month, tat, f'{tat:.1f}', ha='center', va='bottom',
                     fontsize=9, fontweight='bold', color='#1a4d6d')

    ax1.set_xlabel('Disbursal Month', fontsize=11, fontweight='bold')
    ax1.set_ylabel('Number of Cases', fontsize=11, fontweight='bold', color='#7895B2')
    ax1_twin.set_ylabel('Average TAT (Months)', fontsize=11, fontweight='bold', color='#2E86AB')
    ax1.set_title('Time-to-Disbursal by Month', fontsize=12, fontweight='bold', pad=15)
    ax1.tick_params(axis='y', labelcolor='#7895B2')
    ax1_twin.tick_params(axis='y', labelcolor='#2E86AB')
    ax1.xaxis.set_major_formatter(mdates.DateFormatter('%b\n%Y'))
    ax1.yaxis.grid(True, linestyle='--', alpha=0.3)
    ax1.set_axisbelow(True)

    # Combined legend
    lines1, labels1 = ax1.get_legend_handles_labels()
    lines2, labels2 = ax1_twin.get_legend_handles_labels()
    ax1.legend(lines1 + lines2, labels1 + labels2, loc='upper left')

    # 2. Average vs Median TAT (Comparison)
    ax2 = plt.subplot(2, 2, 2)

    x_pos = range(len(months))
    width = 0.35

    bars1 = ax2.bar([p - width/2 for p in x_pos], avg_months_tat, width,
                    label='Average TAT', color='#2E86AB', alpha=0.8,
                    edgecolor='#1a4d6d', linewidth=1.5)
    bars2 = ax2.bar([p + width/2 for p in x_pos], median_days, width,
                    label='Median TAT', color='#F18F01', alpha=0.8,
                    edgecolor='#a66100', linewidth=1.5)

    ax2.set_xticks(x_pos)
    ax2.set_xticklabels([m.strftime('%b\n%Y') for m in months])
    ax2.set_ylabel('TAT (Months)', fontsize=11, fontweight='bold')
    ax2.set_title('Average vs Median TAT', fontsize=12, fontweight='bold', pad=15)
    ax2.legend()
    ax2.yaxis.grid(True, linestyle='--', alpha=0.3)
    ax2.set_axisbelow(True)

    # 3. TAT Trend Over Time (Line Chart with Confidence Band)
    ax3 = plt.subplot(2, 2, 3)

    ax3.plot(months, avg_months_tat, marker='o', linewidth=3, markersize=8,
             color='#2E86AB', label='Average TAT', alpha=0.9)

    # Add overall average line
    if overall_data:
        overall_avg_months = overall_data[2]
        ax3.axhline(y=overall_avg_months, color='#C73E1D', linestyle='--',
                   linewidth=2, alpha=0.7, label=f'Overall Avg: {overall_avg_months:.1f} months')

    ax3.set_xlabel('Disbursal Month', fontsize=11, fontweight='bold')
    ax3.set_ylabel('Average TAT (Months)', fontsize=11, fontweight='bold')
    ax3.set_title('TAT Trend Analysis', fontsize=12, fontweight='bold', pad=15)
    ax3.legend(loc='upper left')
    ax3.xaxis.set_major_formatter(mdates.DateFormatter('%b\n%Y'))
    ax3.yaxis.grid(True, linestyle='--', alpha=0.3)
    ax3.set_axisbelow(True)

    # 4. Distribution Summary (Box-like visualization)
    ax4 = plt.subplot(2, 2, 4)

    if overall_data:
        total_cases, avg_days, avg_months, min_days, max_days, p25, median, p75, p90 = overall_data

        # Convert to months for display
        metrics = {
            'Fastest': min_days / 30,
            '25th %ile': p25 / 30,
            'Median': median / 30,
            'Average': avg_days / 30,
            '75th %ile': p75 / 30,
            '90th %ile': p90 / 30,
            'Slowest': max_days / 30
        }

        labels = list(metrics.keys())
        values = list(metrics.values())
        colors_list = ['#6A994E', '#8FBC8F', '#2E86AB', '#C73E1D', '#F18F01', '#FF6B6B', '#8B0000']

        bars = ax4.barh(labels, values, color=colors_list, alpha=0.8,
                       edgecolor='#333', linewidth=1.5)

        # Add value labels
        for bar, val in zip(bars, values):
            width = bar.get_width()
            ax4.text(width, bar.get_y() + bar.get_height()/2., f'{val:.1f}',
                    ha='left', va='center', fontsize=10, fontweight='bold',
                    color='#333', bbox=dict(boxstyle='round,pad=0.3',
                    facecolor='white', alpha=0.7, edgecolor='none'))

        ax4.set_xlabel('Time to Disbursal (Months)', fontsize=11, fontweight='bold')
        ax4.set_title(f'TAT Distribution ({total_cases:,} Cases)',
                     fontsize=12, fontweight='bold', pad=15)
        ax4.xaxis.grid(True, linestyle='--', alpha=0.3)
        ax4.set_axisbelow(True)

    # Adjust layout
    plt.tight_layout()

    # Save the chart
    output_file = '/home/murari/Desktop/experiments/claude-skills/los-query-agent/disbursal_tat_chart.png'
    plt.savefig(output_file, dpi=300, bbox_inches='tight')
    print(f"Chart saved to: {output_file}")
    plt.close()

    return output_file

if __name__ == "__main__":
    print("Fetching time-to-disbursal data...")

    monthly_data = get_disbursal_tat()
    overall_data = get_overall_tat_distribution()

    if monthly_data:
        print(f"Retrieved data for {len(monthly_data)} months\n")
        print_summary(monthly_data, overall_data)
        create_tat_chart(monthly_data, overall_data)
    else:
        print("Failed to retrieve data")
