#!/usr/bin/env python3
"""
Create state-wise inquiry breakdown with visualizations
"""

import sys
sys.path.insert(0, '/home/murari/Desktop/experiments/claude-skills/los-query-agent')

from tools.db import get_connection
import matplotlib
matplotlib.use('Agg')  # Use non-interactive backend
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from datetime import datetime

def get_state_summary():
    """Get overall state-wise inquiry summary"""
    conn = None
    cursor = None

    try:
        conn = get_connection()
        cursor = conn.cursor()

        # Query for state-wise summary
        query = """
        SELECT
            state,
            COUNT(*) as total_inquiries,
            COUNT(CASE WHEN application_number != 'Not_generated' THEN 1 END) as logged_in,
            COUNT(CASE WHEN is_sanction_done = 'Yes' THEN 1 END) as sanctioned,
            COUNT(CASE WHEN is_disbursal_done = 'Yes' THEN 1 END) as disbursed,
            ROUND(100.0 * COUNT(CASE WHEN application_number != 'Not_generated' THEN 1 END) / NULLIF(COUNT(*), 0), 2) as login_rate,
            ROUND(100.0 * COUNT(CASE WHEN is_disbursal_done = 'Yes' THEN 1 END) / NULLIF(COUNT(*), 0), 2) as disbursal_rate
        FROM reports.los001_inquiry_report
        WHERE is_copy_application = 'No'
        GROUP BY state
        ORDER BY total_inquiries DESC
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

def get_monthly_state_data():
    """Get monthly inquiry counts by state"""
    conn = None
    cursor = None

    try:
        conn = get_connection()
        cursor = conn.cursor()

        # Query for monthly state-wise data
        query = """
        SELECT
            DATE_TRUNC('month', inquiry_created_date) as month,
            state,
            COUNT(*) as inquiry_count
        FROM reports.los001_inquiry_report
        WHERE is_copy_application = 'No'
        GROUP BY DATE_TRUNC('month', inquiry_created_date), state
        ORDER BY month, state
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

def print_summary(data):
    """Print state-wise summary table"""

    if not data or len(data) == 0:
        print("No data available")
        return

    print("\n" + "="*120)
    print("STATE-WISE INQUIRY BREAKDOWN")
    print("="*120)

    # Header
    print(f"{'State':<25} {'Total':<12} {'Logged In':<12} {'Sanctioned':<12} {'Disbursed':<12} {'Login %':<10} {'Disbursal %':<10}")
    print("-"*120)

    # Data rows
    total_inquiries = 0
    total_logged_in = 0
    total_sanctioned = 0
    total_disbursed = 0

    for row in data:
        state, inquiries, logged_in, sanctioned, disbursed, login_rate, disbursal_rate = row
        print(f"{state:<25} {inquiries:>10,}  {logged_in:>10,}  {sanctioned:>10,}  {disbursed:>10,}  {login_rate:>8.2f}%  {disbursal_rate:>8.2f}%")
        total_inquiries += inquiries
        total_logged_in += logged_in
        total_sanctioned += sanctioned
        total_disbursed += disbursed

    print("-"*120)
    overall_login_rate = 100.0 * total_logged_in / total_inquiries if total_inquiries > 0 else 0
    overall_disbursal_rate = 100.0 * total_disbursed / total_inquiries if total_inquiries > 0 else 0
    print(f"{'TOTAL':<25} {total_inquiries:>10,}  {total_logged_in:>10,}  {total_sanctioned:>10,}  {total_disbursed:>10,}  {overall_login_rate:>8.2f}%  {overall_disbursal_rate:>8.2f}%")
    print("="*120 + "\n")

def create_state_charts(summary_data, monthly_data):
    """Create state-wise visualizations"""

    if not summary_data or len(summary_data) == 0:
        print("No data available to chart")
        return

    # Create a figure with multiple subplots
    fig = plt.figure(figsize=(16, 10))

    # 1. Total Inquiries by State (Bar Chart)
    ax1 = plt.subplot(2, 2, 1)
    states = [row[0] for row in summary_data]
    inquiries = [row[1] for row in summary_data]

    bars = ax1.barh(states, inquiries, color='#2E86AB', alpha=0.8, edgecolor='#1a4d6d', linewidth=1.5)

    # Add value labels
    for i, bar in enumerate(bars):
        width = bar.get_width()
        ax1.text(width, bar.get_y() + bar.get_height()/2., f'{int(width):,}',
                ha='left', va='center', fontsize=10, fontweight='bold', color='#1a4d6d')

    ax1.set_xlabel('Number of Inquiries', fontsize=11, fontweight='bold')
    ax1.set_title('Total Inquiries by State', fontsize=12, fontweight='bold', pad=15)
    ax1.xaxis.grid(True, linestyle='--', alpha=0.3)
    ax1.set_axisbelow(True)
    ax1.xaxis.set_major_formatter(plt.FuncFormatter(lambda x, p: f'{int(x):,}'))

    # 2. Conversion Rates by State (Horizontal Bar Chart)
    ax2 = plt.subplot(2, 2, 2)
    login_rates = [row[5] for row in summary_data]
    disbursal_rates = [row[6] for row in summary_data]

    y_pos = range(len(states))
    width = 0.35

    bars1 = ax2.barh([p - width/2 for p in y_pos], login_rates, width,
                     label='Login Rate', color='#A23B72', alpha=0.8, edgecolor='#721e4b', linewidth=1.5)
    bars2 = ax2.barh([p + width/2 for p in y_pos], disbursal_rates, width,
                     label='Disbursal Rate', color='#F18F01', alpha=0.8, edgecolor='#a66100', linewidth=1.5)

    ax2.set_yticks(y_pos)
    ax2.set_yticklabels(states)
    ax2.set_xlabel('Conversion Rate (%)', fontsize=11, fontweight='bold')
    ax2.set_title('Conversion Rates by State', fontsize=12, fontweight='bold', pad=15)
    ax2.legend(loc='lower right')
    ax2.xaxis.grid(True, linestyle='--', alpha=0.3)
    ax2.set_axisbelow(True)

    # 3. State Share (Pie Chart)
    ax3 = plt.subplot(2, 2, 3)
    colors = ['#2E86AB', '#A23B72', '#F18F01', '#C73E1D', '#6A994E', '#BC4B51', '#8B5A3C']
    explode = [0.05 if i == 0 else 0 for i in range(len(states))]  # Explode largest slice

    wedges, texts, autotexts = ax3.pie(inquiries, labels=states, autopct='%1.1f%%',
                                         colors=colors[:len(states)], explode=explode,
                                         startangle=90, textprops={'fontsize': 10, 'fontweight': 'bold'})

    ax3.set_title('State-wise Market Share', fontsize=12, fontweight='bold', pad=15)

    # 4. Monthly Trends by State (Line Chart)
    if monthly_data and len(monthly_data) > 0:
        ax4 = plt.subplot(2, 2, 4)

        # Organize data by state
        state_monthly_data = {}
        for month, state, count in monthly_data:
            if state not in state_monthly_data:
                state_monthly_data[state] = {'months': [], 'counts': []}
            state_monthly_data[state]['months'].append(month)
            state_monthly_data[state]['counts'].append(count)

        # Plot lines for each state
        for i, (state, data) in enumerate(sorted(state_monthly_data.items(),
                                                  key=lambda x: sum(x[1]['counts']),
                                                  reverse=True)):
            ax4.plot(data['months'], data['counts'], marker='o', linewidth=2.5,
                    label=state, color=colors[i % len(colors)], alpha=0.8, markersize=6)

        ax4.set_xlabel('Month', fontsize=11, fontweight='bold')
        ax4.set_ylabel('Number of Inquiries', fontsize=11, fontweight='bold')
        ax4.set_title('Monthly Inquiry Trends by State', fontsize=12, fontweight='bold', pad=15)
        ax4.legend(loc='upper left', fontsize=9)
        ax4.xaxis.set_major_formatter(mdates.DateFormatter('%b\n%Y'))
        ax4.yaxis.grid(True, linestyle='--', alpha=0.3)
        ax4.set_axisbelow(True)
        ax4.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, p: f'{int(x):,}'))
        plt.setp(ax4.xaxis.get_majorticklabels(), rotation=0, ha='center')

    # Adjust layout
    plt.tight_layout()

    # Save the chart
    output_file = '/home/murari/Desktop/experiments/claude-skills/los-query-agent/state_breakdown_chart.png'
    plt.savefig(output_file, dpi=300, bbox_inches='tight')
    print(f"Chart saved to: {output_file}")
    plt.close()

    return output_file

if __name__ == "__main__":
    print("Fetching state-wise inquiry data...")

    summary_data = get_state_summary()
    monthly_data = get_monthly_state_data()

    if summary_data:
        print(f"Retrieved data for {len(summary_data)} states\n")
        print_summary(summary_data)
        create_state_charts(summary_data, monthly_data)
    else:
        print("Failed to retrieve data")
