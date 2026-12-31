"""
test_day1.py - checks that Day 1 code works. Run with F5 in IDLE.
Uses a temporary database, so your real energy.db is never touched.
"""
import os
import tempfile
from datetime import date, timedelta
import data_manager as dm
from validators import ValidationError

dm.DATA_FILE = os.path.join(tempfile.mkdtemp(), "test.xlsx")
dm.init_storage()
D1 = (date.today() - timedelta(days=7)).isoformat()
D2 = (date.today() - timedelta(days=6)).isoformat()
D3 = (date.today() - timedelta(days=5)).isoformat()
passed = 0


def ok(label):
    global passed
    passed += 1
    print("PASS:", label)


def must_fail(label, func, *args):
    try:
        func(*args)
    except ValidationError as e:
        ok(f"{label}  ->  \"{e}\"")
    else:
        raise AssertionError("Should have failed: " + label)


# ---- Insert ----
b = dm.add_building("Test Tower", "Putrajaya", 5000, "08:00", "18:00")
assert b == "B001"; ok("Insert building (auto ID B001)")
m = dm.add_meter(b, "Level 1", "Air-Con")
assert m == "M001"; ok("Insert meter (auto ID M001)")
rid = dm.add_reading(m, D1, 400, 25)
ok("Insert reading")

# ---- Validation ----
must_fail("Duplicate building name", dm.add_building, "test tower", "KL", 100, "08:00", "18:00")
must_fail("Bad building ID format", dm.add_building, "X", "KL", 100, "08:00", "18:00", "ABC")
must_fail("Negative floor area", dm.add_building, "Y", "KL", -5, "08:00", "18:00")
must_fail("End time before start", dm.add_building, "Z", "KL", 100, "18:00", "08:00")
must_fail("Invalid time text", dm.add_building, "Z", "KL", 100, "8am", "6pm")
must_fail("Empty location", dm.add_building, "Z", "", 100, "08:00", "18:00")
must_fail("Bad meter type", dm.add_meter, b, "Level 2", "Water")
must_fail("Duplicate zone + type", dm.add_meter, b, "level 1", "Air-Con")
must_fail("Meter for missing building", dm.add_meter, "B099", "Zone", "General")
must_fail("Negative kWh", dm.add_reading, m, D2, -1, 5)
must_fail("kWh is text", dm.add_reading, m, D2, "abc", 5)
must_fail("Unrealistic kWh", dm.add_reading, m, D2, 999999, 5)
must_fail("Future date", dm.add_reading, m, "2099-01-01", 10, 5)
must_fail("Impossible date", dm.add_reading, m, "2026-02-30", 10, 5)
must_fail("Duplicate reading date", dm.add_reading, m, D1, 10, 5)
try:
    dm.update_settings(tariff_rate=0)
except ValidationError as e:
    ok(f"Tariff of zero  ->  \"{e}\"")

# ---- Search ----
assert len(dm.search_buildings("tower")) == 1; ok("Search building by partial name")
assert len(dm.search_buildings("zzz")) == 0; ok("Search with no match returns empty list")
assert len(dm.search_meters(building_id=b)) == 1; ok("Search meters by building")
assert len(dm.search_readings(meter_id=m, start_date="2020-01-01", end_date="2099-12-31")) == 1
ok("Search readings by date range")

# ---- Update ----
dm.update_building(b, "Test Tower 2", "Cyberjaya", 6000, "07:30", "17:30")
assert dm.get_building(b)["name"] == "Test Tower 2"; ok("Update building")
dm.update_meter(m, "Level 1-3", "Air-Con")
assert dm.get_meter(m)["zone_name"] == "Level 1-3"; ok("Update meter")
dm.update_reading(rid, D1, 410, 30)
assert dm.get_reading(rid)["kwh_operating"] == 410; ok("Update reading")
dm.update_settings(tariff_rate=0.55)
assert dm.get_settings()["tariff_rate"] == 0.55; ok("Update tariff setting")

# ---- Delete (deactivate) ----
count = dm.deactivate_building(b)
assert count == 1 and dm.get_meter(m)["status"] == "Inactive"
ok("Deactivate building also deactivates its meters")
must_fail("Add meter to inactive building", dm.add_meter, b, "Level 9", "General")
must_fail("Add reading to inactive meter", dm.add_reading, m, D3, 10, 5)
assert len(dm.search_readings(meter_id=m)) == 1; ok("History kept after deactivation")
must_fail("Reactivate meter while building inactive", dm.reactivate_meter, m)
dm.reactivate_building(b)
dm.reactivate_meter(m)
ok("Reactivate building, then meter")

# ---- Archive / restore energy records ----
rid2 = dm.add_reading(m, D2, 300, 20)
dm.archive_reading(rid2)
assert dm.get_reading(rid2)["status"] == "Archived"; ok("Archive an energy record")
assert len(dm.get_meter_history(m)) == 1; ok("Archived record ignored by analytics history")
must_fail("Edit an archived record", dm.update_reading, rid2, D2, 310, 20)
must_fail("Archive twice", dm.archive_reading, rid2)
must_fail("Duplicate date of an archived record", dm.add_reading, m, D2, 1, 1)
dm.restore_reading(rid2)
assert len(dm.get_meter_history(m)) == 2; ok("Restore brings the record back")
import analytics
preview = analytics.preview_score(m, D3, 100, 10)
assert preview["status"] in ("Not enough data", "Normal"); ok("Live score preview works")
from validators import validate_record_id
assert validate_record_id("ER-0435") == 435 and validate_record_id("12") == 12; ok("Record ID parsing")

print(f"\nAll {passed} checks passed. Day 1 code works.")
