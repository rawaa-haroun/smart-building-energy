"""
analytics.py
The "brain" of the system. It uses pandas to turn the Excel records into:
  - cost of electricity
  - a normal (baseline) usage for each meter
  - a waste score from 0 to 100 for every daily record
  - alerts, building summaries, monthly trend, chart data
  - energy-saving schedule recommendations with estimated RM savings
"""
from datetime import date, timedelta
from statistics import median

import numpy as np
import pandas as pd

import data_manager as dm
import validators as v

# ---- Rules used by the waste score (explain these in the report) ----
MIN_HISTORY = 5          # need at least 5 earlier days before we can judge a record
WATCH_MIN = 25           # score 25-49  -> Watch
HIGH_MIN = 50            # score 50+    -> High waste
NO_DATA = "Not enough data"

# ---- Assumptions used by the savings estimate ----
AC_EARLY_OFF_MINUTES = 30    # switch the aircond off this long before closing time
AC_EARLY_OFF_EFFECT = 0.5    # the building stays cool for a while, so only half the saving is real
SAVING_REALISM = 0.8         # we assume 80% of the detected waste can really be avoided

SUMMARY_KEYS = ["readings", "total_kwh", "after_kwh", "cost", "wasted_kwh", "wasted_cost",
                "waste_pct", "avg_score", "high", "watch"]


def _clamp(value, low, high):
    return max(low, min(high, value))


def _to_minutes(hhmm):
    hours, minutes = hhmm.split(":")
    return int(hours) * 60 + int(minutes)


def _shift_time(hhmm, minutes):
    """Add or subtract minutes from a HH:MM time, e.g. ('18:00', -30) -> '17:30'."""
    total = _clamp(_to_minutes(hhmm) + minutes, 0, 23 * 60 + 59)
    return f"{total // 60:02d}:{total % 60:02d}"


def default_period(days=30):
    """Returns (start, end) as text dates covering the last `days` days up to today."""
    end = date.today()
    start = end - timedelta(days=days - 1)
    return start.isoformat(), end.isoformat()


# =====================================================================
# 1. Waste score for ONE record
# =====================================================================
def judge(reading, baseline, settings):
    """
    Input : one record, the meter's baseline (normal kWh, or None), the settings
    Process:
        spike score  (0-50) = how far today's total is above baseline
        after-hours score (0-50) = how far the after-hours share is above the allowed share
        waste score = spike score + after-hours score
    Output: dict with baseline, score, status and the kWh that was wasted
    """
    after = reading["kwh_after_hours"]
    total = reading["kwh_operating"] + after
    allowed = settings["allowed_after_hours_ratio"]
    ratio = after / total if total > 0 else 0

    result = {
        "total_kwh": round(total, 2), "baseline": None, "spike_pct": 0.0,
        "after_ratio": round(ratio, 3), "spike_score": 0.0, "after_score": 0.0,
        "score": 0.0, "status": NO_DATA, "wasted_kwh": 0.0,
    }
    if baseline is None:
        return result

    spike_pct = (total - baseline) / baseline * 100 if baseline > 0 else 0
    spike_score = _clamp(spike_pct / settings["spike_threshold_pct"], 0, 1) * 50
    span = max(0.5 - allowed, 0.05)          # a 50% after-hours share earns the full 50 points
    after_score = _clamp((ratio - allowed) / span, 0, 1) * 50
    score = round(spike_score + after_score, 1)

    if score >= HIGH_MIN:
        status = "High waste"
    elif score >= WATCH_MIN:
        status = "Watch"
    else:
        status = "Normal"

    # Wasted energy: the after-hours kWh above the allowed share is always waste.
    # On flagged days the extra kWh above baseline counts too (we take the bigger
    # of the two so nothing is counted twice).
    after_excess = max(0.0, after - allowed * total)
    spike_excess = max(0.0, total - baseline) if status != "Normal" else 0.0

    result.update({
        "baseline": round(baseline, 2), "spike_pct": round(spike_pct, 1),
        "spike_score": round(spike_score, 1), "after_score": round(after_score, 1),
        "score": score, "status": status,
        "wasted_kwh": round(max(after_excess, spike_excess), 2),
    })
    return result


def score_one(earlier_readings, reading, settings):
    """Baseline = median total kWh of the last N earlier days (N = baseline_days), then judge()."""
    recent = earlier_readings[-settings["baseline_days"]:]
    baseline = None
    if len(recent) >= MIN_HISTORY:
        baseline = median(r["kwh_operating"] + r["kwh_after_hours"] for r in recent)
    return judge(reading, baseline, settings)


# =====================================================================
# 2. Score many records (pandas does the rolling baseline)
# =====================================================================
def scored_readings(building_id=None, start=None, end=None, meter_id=None, active_only=True, owner_id=None):
    """
    Scores every record of the chosen meters. Newest first.
    Each row has the record, the meter/building info, cost and the score fields.
    """
    settings = dm.get_settings()
    tariff = settings["tariff_rate"]
    meters = dm.search_meters(building_id=building_id, status="Active" if active_only else None, owner_id=owner_id)
    if meter_id:
        meters = [m for m in meters if m["meter_id"] == meter_id]

    rows = []
    for meter in meters:
        history = pd.DataFrame(dm.get_meter_history(meter["meter_id"]))
        if history.empty:
            continue
        history["total"] = history["kwh_operating"] + history["kwh_after_hours"]
        # normal usage = median of the previous N days (needs at least MIN_HISTORY days)
        history["baseline"] = (history["total"].shift(1)
                               .rolling(settings["baseline_days"], min_periods=MIN_HISTORY).median())
        for rec in history.to_dict("records"):
            day = rec["reading_date"]
            if (start and day < start) or (end and day > end):
                continue
            baseline = None if pd.isna(rec["baseline"]) else float(rec["baseline"])
            row = {k: rec[k] for k in ("reading_id", "meter_id", "reading_date", "kwh_operating", "kwh_after_hours")}
            row.update(judge(rec, baseline, settings))
            row.update({
                "zone_name": meter["zone_name"], "meter_type": meter["meter_type"],
                "building_id": meter["building_id"], "building_name": meter["building_name"],
                "cost": round(row["total_kwh"] * tariff, 2),
                "wasted_cost": round(row["wasted_kwh"] * tariff, 2),
            })
            rows.append(row)
    rows.sort(key=lambda r: (r["reading_date"], r["score"]), reverse=True)
    return rows


def score_for_reading(reading_id):
    """Score of one saved record (used to give instant feedback after Insert)."""
    reading = dm.get_reading(reading_id)
    for row in scored_readings(meter_id=reading["meter_id"], active_only=False):
        if row["reading_id"] == reading_id:
            return row
    return None


def preview_score(meter_id, reading_date, kwh_operating, kwh_after_hours):
    """
    Works out the score for a record that has NOT been saved yet (live preview on the Energy Records screen).
    Raises ValidationError if the inputs are not valid yet.
    """
    meter = dm.get_meter(meter_id)
    day = v.validate_date(reading_date, "Date")
    operating = v.validate_kwh(kwh_operating, "Operating-hours kWh")
    after = v.validate_kwh(kwh_after_hours, "After-hours kWh")
    settings = dm.get_settings()
    earlier = [r for r in dm.get_meter_history(meter["meter_id"]) if r["reading_date"] < day]
    result = score_one(earlier, {"kwh_operating": operating, "kwh_after_hours": after}, settings)
    result["tariff"] = settings["tariff_rate"]
    result["cost"] = round(result["total_kwh"] * settings["tariff_rate"], 2)
    return result


# =====================================================================
# 3. Summaries (pandas groupby)
# =====================================================================
def summarise(rows):
    """Adds up a list of scored rows into totals (kWh, RM, waste, alerts)."""
    if not rows:
        return dict(zip(SUMMARY_KEYS, [0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0, 0]))
    df = pd.DataFrame(rows)
    judged = df[df["status"] != NO_DATA]
    total_kwh = float(df["total_kwh"].sum())
    wasted_kwh = float(df["wasted_kwh"].sum())
    return {
        "readings": len(df),
        "total_kwh": round(total_kwh, 1),
        "after_kwh": round(float(df["kwh_after_hours"].sum()), 1),
        "cost": round(float(df["cost"].sum()), 2),
        "wasted_kwh": round(wasted_kwh, 1),
        "wasted_cost": round(float(df["wasted_cost"].sum()), 2),
        "waste_pct": round(wasted_kwh / total_kwh * 100, 1) if total_kwh else 0.0,
        "avg_score": round(float(judged["score"].mean()), 1) if len(judged) else 0.0,
        "high": int((df["status"] == "High waste").sum()),
        "watch": int((df["status"] == "Watch").sum()),
    }


def building_summaries(start, end, owner_id=None):
    """One summary per active building, worst waste (RM) first. owner_id=None = all customers."""
    rows = scored_readings(start=start, end=end, owner_id=owner_id)
    grouped = {}
    if rows:
        for building_id, group in pd.DataFrame(rows).groupby("building_id"):
            grouped[building_id] = group.to_dict("records")
    result = []
    for b in dm.search_buildings(status="Active", owner_id=owner_id):
        info = summarise(grouped.get(b["building_id"], []))
        info.update({
            "building_id": b["building_id"], "name": b["name"], "floor_area": b["floor_area_sqm"],
            "kwh_per_sqm": round(info["total_kwh"] / b["floor_area_sqm"], 2),
        })
        result.append(info)
    result.sort(key=lambda s: s["wasted_cost"], reverse=True)
    return result


def daily_totals(rows):
    """Groups rows by date -> list of {date, operating, after, cost}, oldest first."""
    if not rows:
        return []
    df = pd.DataFrame(rows)
    daily = df.groupby("reading_date")[["kwh_operating", "kwh_after_hours", "cost"]].sum().reset_index()
    daily.columns = ["date", "operating", "after", "cost"]
    return daily.to_dict("records")


def monthly_trend(building_id=None, owner_id=None):
    """Totals per month (YYYY-MM). The first/last month may be partial."""
    rows = scored_readings(building_id=building_id, owner_id=owner_id)
    if not rows:
        return []
    df = pd.DataFrame(rows)
    df["month"] = df["reading_date"].str[:7]
    trend = []
    for month, group in df.groupby("month"):
        info = summarise(group.to_dict("records"))
        info["month"] = month
        info["days"] = int(group["reading_date"].nunique())
        trend.append(info)
    return trend


def usage_by_type(rows):
    """Total kWh per meter type (for the donut chart)."""
    if not rows:
        return {}
    return {k: float(x) for k, x in pd.DataFrame(rows).groupby("meter_type")["total_kwh"].sum().items()}


def status_counts(rows):
    """Number of records that are Normal / Watch / High waste (for the donut chart)."""
    counts = {"Normal": 0, "Watch": 0, "High waste": 0}
    if rows:
        for status, number in pd.DataFrame(rows)["status"].value_counts().items():
            if status in counts:
                counts[status] = int(number)
    return counts


def score_histogram(rows):
    """Counts of records in the score ranges 0-9, 10-19, ... 90-100 (for the histogram)."""
    if not rows:
        return [0] * 10
    df = pd.DataFrame(rows)
    scores = df.loc[df["status"] != NO_DATA, "score"]
    bins = np.clip((scores // 10).astype(int), 0, 9)
    return [int(n) for n in np.bincount(bins, minlength=10)]


def attention_text(row):
    """One plain sentence describing a high-waste day."""
    day = date.fromisoformat(row["reading_date"])
    return (f"{row['building_name']}, {row['meter_type']} ({row['zone_name']}) - "
            f"{row['after_ratio'] * 100:.0f}% of usage after hours on {day.day} {day.strftime('%b')}. "
            f"Score {row['score']:.0f}, RM {row['wasted_cost']:,.2f} lost.")


def expected_vs_actual(rows):
    """Per building: actual kWh vs expected kWh (the sum of each day's baseline). Days without a baseline count as expected."""
    if not rows:
        return []
    df = pd.DataFrame(rows)
    df["expected"] = pd.to_numeric(df["baseline"], errors="coerce").fillna(df["total_kwh"])
    grouped = df.groupby("building_name")[["total_kwh", "expected"]].sum().sort_values("total_kwh", ascending=False)
    return [{"name": name, "actual": round(float(r["total_kwh"]), 1), "expected": round(float(r["expected"]), 1)}
            for name, r in grouped.iterrows()]


def get_alerts(start=None, end=None, building_id=None, limit=None, include_watch=False, owner_id=None):
    """Records flagged High waste (and optionally Watch), newest first."""
    wanted = ("High waste", "Watch") if include_watch else ("High waste",)
    rows = [r for r in scored_readings(building_id, start, end, owner_id=owner_id) if r["status"] in wanted]
    return rows[:limit] if limit else rows


# =====================================================================
# 4. Recommendations and estimated savings
# =====================================================================
def recommendations(start, end, building_id=None, owner_id=None):
    """
    For every active meter, look at the period and suggest an energy-saving
    schedule and action, with an estimated saving per month.
    Estimate = (detected waste x 80%) + (aircond early shut-off saving), scaled to 30 days.
    """
    settings = dm.get_settings()
    tariff = settings["tariff_rate"]
    rows = scored_readings(building_id, start, end, owner_id=owner_id)
    period_days = (date.fromisoformat(end) - date.fromisoformat(start)).days + 1
    buildings = {b["building_id"]: b for b in dm.search_buildings()}
    if not rows:
        return []

    results = []
    for meter_id, group in pd.DataFrame(rows).groupby("meter_id"):
        first = group.iloc[0]
        building = buildings[first["building_id"]]
        start_t, end_t = building["operating_start"], building["operating_end"]
        open_minutes = _to_minutes(end_t) - _to_minutes(start_t)

        wasted_kwh = float(group["wasted_kwh"].sum())
        flagged = int(group["status"].isin(["Watch", "High waste"]).sum())
        avg_operating = float(group["kwh_operating"].mean())
        avg_after_share = float(group["kwh_after_hours"].sum()) / max(float(group["total_kwh"].sum()), 1)

        mtype = first["meter_type"]
        early_off_month = 0.0
        if mtype == "Air-Con":
            action = (f"Set the BMS/timer to switch the aircond off {AC_EARLY_OFF_MINUTES} min before closing "
                      f"and block start-up outside operating hours.")
            schedule = f"ON {start_t}  |  OFF {_shift_time(end_t, -AC_EARLY_OFF_MINUTES)}"
            early_off_month = avg_operating * (AC_EARLY_OFF_MINUTES / open_minutes) * AC_EARLY_OFF_EFFECT * 30
        elif mtype == "Lighting":
            action = "Fit auto-off timers or motion sensors so lights go off shortly after closing."
            schedule = f"ON {start_t}  |  OFF {_shift_time(end_t, 15)}"
        else:
            action = "Put non-essential equipment (PCs, pumps, vending machines) on timed power-off after hours."
            schedule = f"Standby mode from {_shift_time(end_t, 30)}"

        saving_kwh = wasted_kwh / period_days * 30 * SAVING_REALISM + early_off_month
        if flagged:
            finding = (f"{flagged} abnormal day(s), {wasted_kwh:,.0f} kWh wasted in {period_days} days "
                       f"(after-hours share {avg_after_share:.0%})")
        else:
            finding = f"No abnormal days (after-hours share {avg_after_share:.0%}), routine optimisation only"

        results.append({
            "meter_id": meter_id, "building_name": first["building_name"], "zone_name": first["zone_name"],
            "meter_type": mtype, "priority": "High" if flagged >= 3 else ("Medium" if flagged >= 1 else "Low"),
            "finding": finding, "schedule": schedule, "action": action,
            "saving_kwh": round(saving_kwh, 1), "saving_rm": round(saving_kwh * tariff, 2),
        })

    results.sort(key=lambda x: x["saving_rm"], reverse=True)
    return results


def total_savings(recs):
    return {"kwh": round(sum(r["saving_kwh"] for r in recs), 1),
            "rm": round(sum(r["saving_rm"] for r in recs), 2)}


# =====================================================================
# 5. Everything the dashboard needs in one call
# =====================================================================
def dashboard_data(days=30, building_id=None, owner_id=None):
    start, end = default_period(days)
    rows = scored_readings(building_id, start, end, owner_id=owner_id)
    buildings = building_summaries(start, end, owner_id)
    if building_id:
        buildings = [b for b in buildings if b["building_id"] == building_id]
    recs = recommendations(start, end, building_id, owner_id)
    high = [r for r in rows if r["status"] == "High waste"]
    return {
        "start": start, "end": end,
        "kpis": summarise(rows),
        "daily": daily_totals(rows),
        "buildings": buildings,
        "alerts": high[:12],
        "attention": [attention_text(r) for r in sorted(high, key=lambda r: r["score"], reverse=True)[:3]],
        "high_dates": {r["reading_date"] for r in high},
        "by_type": usage_by_type(rows),
        "compare": expected_vs_actual(rows),
        "status": status_counts(rows),
        "histogram": score_histogram(rows),
        "savings": total_savings(recs),
    }
