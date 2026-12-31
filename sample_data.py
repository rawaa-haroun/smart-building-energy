"""
sample_data.py
Fills the database with fictional demo data: 5 buildings, 15 meters, 60 days of
readings, including deliberate waste events (AC left on overnight, lights on
at weekends, whole-day spikes) so the anomaly detection has something to find.

Run this file ONCE (F5 in IDLE). Running it again resets the demo data.
"""
import os
import random
from datetime import date, timedelta

import auth
import data_manager as dm

# (name, location, floor area, start, end, [(zone, type, normal daily operating kWh), ...])
BUILDINGS = [
    ("Menara Cempaka", "Putrajaya", 12000, "08:00", "18:00",
     [("Floors 1-5", "Air-Con", 420), ("Floors 1-5", "Lighting", 140), ("Common Areas", "General", 90)]),
    ("Plaza Seri Murni", "Kuala Lumpur", 8500, "09:00", "19:00",
     [("Retail Podium", "Air-Con", 350), ("Retail Podium", "Lighting", 160), ("Car Park", "General", 70)]),
    ("Hospital Wing B", "Shah Alam", 15000, "07:00", "22:00",
     [("Wards", "Air-Con", 520), ("Wards", "Lighting", 190), ("Admin Block", "General", 110)]),
    ("Kompleks Sains Teknologi", "Cyberjaya", 9800, "08:30", "17:30",
     [("Labs", "Air-Con", 380), ("Labs", "Lighting", 120), ("Office Level", "General", 85)]),
    ("Pusat Konvensyen Harmoni", "Johor Bahru", 11000, "08:00", "20:00",
     [("Main Hall", "Air-Con", 450), ("Main Hall", "Lighting", 150), ("Lobby", "General", 75)]),
]
DAYS = 60
SEED = 42

# demo customer accounts: username -> (full name, organisation, email)
DEMO_PASSWORD = "Demo@1234"
CUSTOMERS = {
    "harmoni": ("Aisha Rahman", "Harmoni Corporation Sdn Bhd", "aisha@harmoni.example"),
    "medicare": ("Lim Wei Han", "MediCare Group", "lim@medicare.example"),
    "techpark": ("Farid Hassan", "TechPark Holdings", "farid@techpark.example"),
}
OWNER_OF = {                                   # building name -> customer username
    "Menara Cempaka": "harmoni", "Plaza Seri Murni": "harmoni",
    "Hospital Wing B": "medicare",
    "Kompleks Sains Teknologi": "techpark", "Pusat Konvensyen Harmoni": "techpark",
}


def build_rows(meter_ids_with_base):
    random.seed(SEED)
    today = date.today()
    start = today - timedelta(days=DAYS)
    # pick waste events in the last 30 days (never on General meters)
    events = {}
    candidates = [(m, b, t) for m, b, t in meter_ids_with_base if t != "General"]
    for _ in range(14):
        meter_id, _, _ = random.choice(candidates)
        offset = random.randint(DAYS - 30, DAYS - 1)
        events[(meter_id, offset)] = random.choice(["overnight", "weekend", "spike"])

    rows = []
    for meter_id, base, mtype in meter_ids_with_base:
        for offset in range(DAYS):
            d = start + timedelta(days=offset)
            factor = 0.85 if d.weekday() >= 5 else 1.0          # slightly lower at weekends
            operating = base * factor * random.uniform(0.92, 1.08)
            after = base * 0.06 * random.uniform(0.8, 1.2)       # normal standby load
            event = events.get((meter_id, offset))
            if event == "overnight":                             # AC / equipment left on overnight
                after = base * random.uniform(0.45, 0.7)
            elif event == "weekend":                             # lights / AC left on
                after = base * random.uniform(0.35, 0.55)
                operating *= 1.15
            elif event == "spike":                               # abnormal whole-day consumption
                operating *= random.uniform(1.6, 2.0)
            rows.append((meter_id, d.isoformat(), round(operating, 2), round(after, 2)))
    return rows


def main():
    if os.path.exists(dm.DATA_FILE):
        os.remove(dm.DATA_FILE)
    dm.init_storage()
    auth.ensure_default_admin()
    customer_ids = {}
    for username, (full_name, organisation, email) in CUSTOMERS.items():
        user = auth.register_customer(full_name, organisation, email, username, DEMO_PASSWORD, DEMO_PASSWORD)
        customer_ids[username] = user["user_id"]
    meters = []
    for name, loc, area, start, end, meter_list in BUILDINGS:
        b_id = dm.add_building(name, loc, area, start, end, owner_id=customer_ids[OWNER_OF[name]])
        for zone, mtype, base in meter_list:
            m_id = dm.add_meter(b_id, zone, mtype)
            meters.append((m_id, base, mtype))
    count = dm.bulk_add_readings(build_rows(meters))
    print(f"Done: {len(BUILDINGS)} buildings, {len(meters)} meters, {count} readings.")
    print("Excel data file:", dm.DATA_FILE)
    print()
    print("LOGIN ACCOUNTS")
    print(f"  Company (sees everything): {auth.DEFAULT_ADMIN['username']}  /  {auth.DEFAULT_ADMIN['password']}")
    for username, (full_name, organisation, email) in CUSTOMERS.items():
        print(f"  Customer ({organisation}): {username}  /  {DEMO_PASSWORD}")


if __name__ == "__main__":
    main()
