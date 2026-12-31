"""
reports.py
Builds the energy performance report as text. The same text is
  (1) shown on screen in the Reports tab, and
  (2) saved to a .txt file inside the 'reports' folder for record-keeping.
The records can also be exported to a formatted Excel workbook (.xlsx).
"""
import os
from datetime import datetime

import pandas as pd

import analytics
import data_manager as dm

REPORT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "reports")
WIDTH = 100


def _line(char="-"):
    return char * WIDTH


def _cut(text, length):
    text = str(text)
    return text if len(text) <= length else text[:length - 1] + "~"


def build_report(start, end, building_id=None, owner_id=None, prepared_for=None):
    """Returns the full report as one string. owner_id limits it to one customer; prepared_for = the name on the report."""
    settings = dm.get_settings()
    rows = analytics.scored_readings(building_id, start, end, owner_id=owner_id)
    overall = analytics.summarise(rows)
    scope = f"All buildings of {prepared_for}" if owner_id is not None and prepared_for else "All active buildings"
    if building_id:
        scope = f"{building_id} - {dm.get_building(building_id)['name']}"

    out = []
    out.append(_line("="))
    out.append("ENERGY PERFORMANCE REPORT".center(WIDTH))
    out.append("Smart Building Energy Waste Detection & Optimization System".center(WIDTH))
    out.append(f"Prepared for: {prepared_for or 'UEM Edgenta Facilities Management Team'}".center(WIDTH))
    out.append(_line("="))
    out.append(f"Generated : {datetime.now():%Y-%m-%d %H:%M}")
    out.append(f"Period    : {start} to {end}")
    out.append(f"Scope     : {scope}")
    out.append(f"Tariff    : RM {settings['tariff_rate']:.4f} per kWh")
    out.append("")

    # 1. summary
    out.append("1. OVERALL SUMMARY")
    out.append(_line())
    out.append(f"  Total consumption       : {overall['total_kwh']:>12,.1f} kWh")
    out.append(f"  After-hours consumption : {overall['after_kwh']:>12,.1f} kWh")
    out.append(f"  Electricity cost        : RM {overall['cost']:>12,.2f}")
    out.append(f"  Energy wasted           : {overall['wasted_kwh']:>12,.1f} kWh  ({overall['waste_pct']}% of total)")
    out.append(f"  Cost of waste           : RM {overall['wasted_cost']:>12,.2f}")
    out.append(f"  Average waste score     : {overall['avg_score']:>12.1f} / 100")
    out.append(f"  High-waste days         : {overall['high']:>12}")
    out.append(f"  Watch days              : {overall['watch']:>12}")
    out.append("")

    # 2. buildings
    out.append("2. BUILDING PERFORMANCE (worst waste first)")
    out.append(_line())
    out.append(f"{'Building':<28}{'kWh':>11}{'Cost RM':>12}{'Waste kWh':>12}{'Waste RM':>11}{'Waste%':>8}{'Score':>7}{'kWh/sqm':>9}")
    buildings = analytics.building_summaries(start, end, owner_id)
    if building_id:
        buildings = [b for b in buildings if b["building_id"] == building_id]
    for b in buildings:
        out.append(f"{_cut(b['name'], 27):<28}{b['total_kwh']:>11,.0f}{b['cost']:>12,.2f}{b['wasted_kwh']:>12,.0f}"
                   f"{b['wasted_cost']:>11,.2f}{b['waste_pct']:>8.1f}{b['avg_score']:>7.1f}{b['kwh_per_sqm']:>9.2f}")
    out.append("")

    # 3. alerts
    alerts = [r for r in rows if r["status"] == "High waste"]
    out.append(f"3. HIGH-WASTE ALERTS ({len(alerts)} found, top 15 shown)")
    out.append(_line())
    if alerts:
        out.append(f"{'Date':<12}{'Building':<26}{'Zone':<16}{'Type':<10}{'kWh':>9}{'Base':>9}{'After%':>8}{'Score':>7}{'Waste RM':>10}")
        for r in sorted(alerts, key=lambda x: x["score"], reverse=True)[:15]:
            out.append(f"{r['reading_date']:<12}{_cut(r['building_name'], 25):<26}{_cut(r['zone_name'], 15):<16}"
                       f"{r['meter_type']:<10}{r['total_kwh']:>9,.1f}{r['baseline']:>9,.1f}"
                       f"{r['after_ratio'] * 100:>7.0f}%{r['score']:>7.1f}{r['wasted_cost']:>10,.2f}")
    else:
        out.append("  No high-waste days in this period.")
    out.append("")

    # 4. recommendations
    recs = analytics.recommendations(start, end, building_id, owner_id)
    totals = analytics.total_savings(recs)
    out.append("4. RECOMMENDED ENERGY-SAVING SCHEDULES")
    out.append(_line())
    for i, r in enumerate(recs[:10], 1):
        out.append(f"{i:>2}. [{r['priority']}] {r['building_name']} / {r['zone_name']} ({r['meter_type']}, {r['meter_id']})")
        out.append(f"      Finding  : {r['finding']}")
        out.append(f"      Schedule : {r['schedule']}")
        out.append(f"      Action   : {r['action']}")
        out.append(f"      Saving   : about {r['saving_kwh']:,.0f} kWh = RM {r['saving_rm']:,.2f} per month")
    out.append(_line())
    out.append(f"  ESTIMATED TOTAL SAVING (all meters): {totals['kwh']:,.0f} kWh = RM {totals['rm']:,.2f} per month")
    out.append("")

    # 5. monthly trend
    out.append("5. MONTHLY TREND (first and last month may be partial)")
    out.append(_line())
    out.append(f"{'Month':<10}{'Days':>6}{'kWh':>13}{'Cost RM':>13}{'Waste kWh':>12}{'Waste RM':>12}{'High days':>11}")
    for m in analytics.monthly_trend(building_id, owner_id):
        out.append(f"{m['month']:<10}{m['days']:>6}{m['total_kwh']:>13,.0f}{m['cost']:>13,.2f}"
                   f"{m['wasted_kwh']:>12,.0f}{m['wasted_cost']:>12,.2f}{m['high']:>11}")
    out.append("")
    out.append("Method: waste score (0-100) = spike score (0-50) + after-hours score (0-50).")
    out.append("Status: Normal < 25 | Watch 25-49 | High waste 50 and above.")
    out.append(_line("="))
    return "\n".join(out)


def save_report(text):
    """Saves the report text to reports/energy_report_<timestamp>.txt and returns the path."""
    os.makedirs(REPORT_DIR, exist_ok=True)
    path = os.path.join(REPORT_DIR, f"energy_report_{datetime.now():%Y%m%d_%H%M%S}.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def export_excel(start, end, building_id=None, owner_id=None):
    """
    Exports a formatted Excel workbook (.xlsx) with the summary, building performance, alerts,
    recommendations, monthly trend and every record of the period. pandas writes the sheets.
    """
    rows = analytics.scored_readings(building_id, start, end, owner_id=owner_id)
    overall = analytics.summarise(rows)
    summary = pd.DataFrame({
        "Item": ["Period", "Total consumption (kWh)", "After-hours consumption (kWh)", "Electricity cost (RM)",
                 "Energy wasted (kWh)", "Cost of waste (RM)", "Waste share (%)", "Average waste score",
                 "High-waste days", "Watch days", "Tariff (RM/kWh)"],
        "Value": [f"{start} to {end}", overall["total_kwh"], overall["after_kwh"], overall["cost"],
                  overall["wasted_kwh"], overall["wasted_cost"], overall["waste_pct"], overall["avg_score"],
                  overall["high"], overall["watch"], dm.get_settings()["tariff_rate"]]})
    buildings = pd.DataFrame(analytics.building_summaries(start, end, owner_id))
    if building_id and not buildings.empty:
        buildings = buildings[buildings["building_id"] == building_id]
    recs = pd.DataFrame(analytics.recommendations(start, end, building_id, owner_id))
    trend = pd.DataFrame(analytics.monthly_trend(building_id, owner_id))
    records = pd.DataFrame(rows)
    alerts = records[records["status"] == "High waste"] if not records.empty else records
    sheets = {"Summary": summary, "Buildings": buildings, "Alerts": alerts, "Recommendations": recs,
              "Monthly trend": trend, "Records": records}

    os.makedirs(REPORT_DIR, exist_ok=True)
    path = os.path.join(REPORT_DIR, f"energy_report_{datetime.now():%Y%m%d_%H%M%S}.xlsx")
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for name, frame in sheets.items():
            frame.to_excel(writer, sheet_name=name, index=False)
            dm.style_sheet(writer.sheets[name], frame)
    return path, len(rows)
