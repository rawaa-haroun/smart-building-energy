"""
test_accounts.py - checks accounts, passwords and that each customer only sees their own data.
Run with F5 in IDLE. Uses a temporary Excel file, so your real data is never touched.
"""
import os
import tempfile

import analytics
import auth
import data_manager as dm
import reports
import sample_data
from validators import ValidationError

dm.DATA_FILE = os.path.join(tempfile.mkdtemp(), "accounts_test.xlsx")
passed = 0


def ok(label):
    global passed
    passed += 1
    print("PASS:", label)


def must_fail(label, func, *args, **kwargs):
    try:
        func(*args, **kwargs)
    except ValidationError as e:
        ok(f"{label}  ->  \"{e}\"")
    else:
        raise AssertionError("Should have failed: " + label)


# build the demo data inside the temporary file (this also creates the admin and 3 customers)
sample_data.main = sample_data.main
import io, contextlib
with contextlib.redirect_stdout(io.StringIO()):
    sample_data.main()

# ---- default admin and login ----
admin = auth.login("admin", "Admin@123")
assert admin["role"] == "Company"; ok("Company admin can log in")
user = auth.login("HARMONI", "Demo@1234")
assert user["role"] == "Customer" and "password_hash" not in user; ok("Customer login (username not case sensitive, no hash exposed)")
must_fail("Wrong password", auth.login, "harmoni", "wrong")
must_fail("Unknown username (same message)", auth.login, "nobody", "Demo@1234")
saved = dm.get_user_by_username("harmoni")
assert "Demo@1234" not in saved["password_hash"] and len(saved["salt"]) == 32; ok("Password is stored as salted hash, never plain")

# ---- registration validation ----
good = ("New Person", "New Co", "new@newco.com", "newuser", "Passw0rd1", "Passw0rd1")
new = auth.register_customer(*good); assert new["role"] == "Customer"; ok("Register a new customer")
must_fail("Username taken", auth.register_customer, "A B", "Co", "x@y.com", "newuser", "Passw0rd1", "Passw0rd1")
must_fail("Email already used", auth.register_customer, "A B", "Co", "NEW@newco.com", "other1", "Passw0rd1", "Passw0rd1")
must_fail("Weak password (no digit)", auth.register_customer, "A B", "Co", "z@y.com", "user22", "password", "password")
must_fail("Short password", auth.register_customer, "A B", "Co", "z@y.com", "user22", "Pw1", "Pw1")
must_fail("Passwords do not match", auth.register_customer, "A B", "Co", "z@y.com", "user22", "Passw0rd1", "Passw0rd2")
must_fail("Bad email", auth.register_customer, "A B", "Co", "not-an-email", "user22", "Passw0rd1", "Passw0rd1")
must_fail("Bad username", auth.register_customer, "A B", "Co", "z@y.com", "1abc", "Passw0rd1", "Passw0rd1")
must_fail("Empty organisation", auth.register_customer, "A B", "", "z@y.com", "user22", "Passw0rd1", "Passw0rd1")

# ---- password change / reset / deactivate ----
auth.change_password(new["user_id"], "Passw0rd1", "NewPass99", "NewPass99")
assert auth.login("newuser", "NewPass99"); ok("Change password")
must_fail("Change password with wrong current one", auth.change_password, new["user_id"], "bad", "NewPass99x", "NewPass99x")
temp = auth.reset_password(new["user_id"])
assert auth.login("newuser", temp); ok("Company reset gives a working temporary password")
auth.set_status(new["user_id"], "Inactive")
must_fail("Deactivated customer cannot log in", auth.login, "newuser", temp)
must_fail("Company account cannot be deactivated", auth.set_status, admin["user_id"], "Inactive")
auth.set_status(new["user_id"], "Active")

# ---- each customer sees only their own data ----
harmoni, medicare = user["user_id"], dm.get_user_by_username("medicare")["user_id"]
mine = dm.search_buildings(owner_id=harmoni)
assert sorted(b["name"] for b in mine) == ["Menara Cempaka", "Plaza Seri Murni"]; ok("Customer sees only their buildings")
assert len(dm.search_buildings()) == 5; ok("Company sees all 5 buildings")
assert all(m["owner_id"] == harmoni for m in dm.search_meters(owner_id=harmoni)); ok("Customer sees only their meters")
assert {r["owner_id"] for r in dm.search_readings(owner_id=medicare)} == {medicare}; ok("Customer sees only their records")
all_rows = analytics.scored_readings(); my_rows = analytics.scored_readings(owner_id=harmoni)
assert 0 < len(my_rows) < len(all_rows) and {r["building_name"] for r in my_rows} == {"Menara Cempaka", "Plaza Seri Murni"}
ok("Analytics are limited to the customer's buildings")
dash_all = analytics.dashboard_data(30); dash_mine = analytics.dashboard_data(30, owner_id=harmoni)
assert dash_mine["kpis"]["total_kwh"] < dash_all["kpis"]["total_kwh"]; ok("Dashboard totals: customer < company overall")
assert {c["name"] for c in dash_mine["compare"]} <= {"Menara Cempaka", "Plaza Seri Murni"}; ok("Expected vs actual only for own buildings")
text = reports.build_report(*analytics.default_period(30), owner_id=harmoni, prepared_for="Harmoni Corporation Sdn Bhd")
assert "Hospital Wing B" not in text and "Menara Cempaka" in text and "Harmoni Corporation" in text; ok("Customer report contains only their buildings")

# ---- customers cannot touch other customers' data ----
other_building = dm.search_buildings(owner_id=medicare)[0]["building_id"]
other_meter = dm.search_meters(owner_id=medicare)[0]["meter_id"]
other_record = dm.search_readings(owner_id=medicare, limit=1)[0]["reading_id"]
must_fail("Access another customer's building", dm.require_building_owner, other_building, harmoni)
must_fail("Access another customer's meter", dm.require_meter_owner, other_meter, harmoni)
must_fail("Access another customer's record", dm.require_reading_owner, other_record, harmoni)
dm.require_building_owner(other_building, None); ok("Company staff may access any building")

# ---- ownership assignment ----
b = dm.add_building("Assign Test", "KL", 1000, "08:00", "18:00", owner_id=harmoni)
assert dm.get_building(b)["owner_id"] == harmoni; ok("New building gets the customer as owner")
dm.update_building(b, "Assign Test", "KL", 1000, "08:00", "18:00", owner_id=medicare)
assert dm.get_building(b)["owner_id"] == medicare; ok("Company can reassign a building to another customer")
must_fail("Cannot assign to a company account", dm.update_building, b, "Assign Test", "KL", 1000, "08:00", "18:00", admin["user_id"])
must_fail("Owner must exist", dm.add_building, "Ghost", "KL", 1000, "08:00", "18:00", None, "U999")

print(f"\nAll {passed} account checks passed.")
