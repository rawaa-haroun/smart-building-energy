"""
data_manager.py
Storage layer for the Smart Building Energy Waste Detection & Optimization System.

The data lives in ONE Excel workbook (energy_data.xlsx) with five sheets:
    Buildings | Meters | Records | Settings | Users
Every building has an owner_id (the customer who owns it; empty = owned by the company).
pandas reads the workbook into tables (DataFrames), the functions below
insert / search / update / archive rows, and every change is saved back to Excel.
All input is checked through validators.py before anything is saved.
"""
import os
from datetime import datetime

import pandas as pd

import validators as v
from validators import ValidationError

DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "energy_data.xlsx")

COLUMNS = {
    "Buildings": ["building_id", "name", "location", "floor_area_sqm", "operating_start", "operating_end", "status", "owner_id"],
    "Meters": ["meter_id", "building_id", "zone_name", "meter_type", "status"],
    "Records": ["reading_id", "meter_id", "reading_date", "kwh_operating", "kwh_after_hours", "status"],
    "Settings": ["key", "value"],
    "Users": ["user_id", "username", "password_hash", "salt", "full_name", "organisation", "email",
              "role", "status", "created_at"],
}
NUMBER_COLUMNS = {"Buildings": ["floor_area_sqm"], "Records": ["reading_id", "kwh_operating", "kwh_after_hours"]}

DEFAULT_SETTINGS = {
    "tariff_rate": "0.50",                # RM per kWh - placeholder, set to the TNB commercial rate
    "baseline_days": "14",                # days used to compute a meter's normal usage
    "spike_threshold_pct": "50",          # % above baseline that earns the full spike score
    "allowed_after_hours_ratio": "0.10",  # share of daily kWh allowed after hours
}

# in-memory copy of the workbook, so we do not re-read Excel for every little question
_tables = {}
_cache_key = None


# =====================================================================
# Reading and writing the Excel file
# =====================================================================
def _file_key():
    stamp = os.path.getmtime(DATA_FILE) if os.path.exists(DATA_FILE) else None
    return (DATA_FILE, stamp)


def _tidy(name, df):
    """Makes sure a sheet has the right columns and number types."""
    for column in COLUMNS[name]:
        if column not in df.columns:
            df[column] = ""
    df = df[COLUMNS[name]].copy()
    for column in NUMBER_COLUMNS.get(name, []):
        df[column] = pd.to_numeric(df[column])
    if name == "Records":
        df["reading_id"] = df["reading_id"].astype("int64")
        df["reading_date"] = df["reading_date"].astype(str).str[:10]       # Excel may add a time part
    if name == "Buildings":
        for column in ("operating_start", "operating_end"):
            df[column] = df[column].astype(str).str[:5]
    return df.reset_index(drop=True)


def _read_file():
    if not os.path.exists(DATA_FILE):
        return {name: pd.DataFrame(columns=cols) for name, cols in COLUMNS.items()}
    sheets = pd.read_excel(DATA_FILE, sheet_name=None, dtype=str, keep_default_na=False, engine="openpyxl")
    return {name: _tidy(name, sheets.get(name, pd.DataFrame(columns=cols))) for name, cols in COLUMNS.items()}


def _tables_now():
    """Returns the tables, re-reading the file if it changed on disk."""
    global _tables, _cache_key
    if not _tables or _file_key() != _cache_key:
        _tables = _read_file()
        _cache_key = _file_key()
    return _tables


def _invalidate():
    global _tables, _cache_key
    _tables, _cache_key = {}, None


def style_sheet(sheet, df):
    """Gives a worksheet a navy header row and sensible column widths (used here and in reports.py)."""
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1E3A5F")
    for i, column in enumerate(df.columns, 1):
        longest = max([len(str(column))] + [len(str(x)) for x in df[column].head(200)])
        sheet.column_dimensions[get_column_letter(i)].width = min(longest + 3, 42)
    sheet.freeze_panes = "A2"


def _save():
    temp = os.path.join(os.path.dirname(DATA_FILE), "~energy_saving.xlsx")
    with pd.ExcelWriter(temp, engine="openpyxl") as writer:
        for name, df in _tables.items():
            df.to_excel(writer, sheet_name=name, index=False)
            style_sheet(writer.sheets[name], df)
    os.replace(temp, DATA_FILE)             # replace the old file only after the new one is complete


def _commit():
    """Saves the tables to Excel. If that fails, the in-memory copy is thrown away so nothing is half-saved."""
    global _cache_key
    try:
        _save()
    except PermissionError:
        _invalidate()
        raise ValidationError("Cannot save: energy_data.xlsx is open in Excel. Close the file and try again.")
    except Exception:
        _invalidate()
        raise
    _cache_key = _file_key()


def init_storage():
    """Creates the Excel workbook (with default settings) if it does not exist yet."""
    _invalidate()
    tables = _tables_now()
    settings = tables["Settings"]
    missing = [k for k in DEFAULT_SETTINGS if k not in set(settings["key"])]
    for key in missing:
        settings.loc[len(settings)] = [key, DEFAULT_SETTINGS[key]]
    if missing or not os.path.exists(DATA_FILE):
        _commit()


# ---- small helpers ----------------------------------------------------
def _records(df):
    """DataFrame -> list of plain dicts (Python numbers, not numpy ones)."""
    return df.astype(object).to_dict("records")


def _next_id(df, column, prefix):
    if df.empty:
        return f"{prefix}001"
    return f"{prefix}{int(df[column].str[1:].astype(int).max()) + 1:03d}"


def _add_row(name, row):
    table = _tables_now()[name]
    table.loc[len(table)] = [row[c] for c in COLUMNS[name]]
    _tables[name] = _tidy(name, table)


# =====================================================================
# SETTINGS
# =====================================================================
def get_settings():
    """Output: dict with numeric values, e.g. {'tariff_rate': 0.5, ...}"""
    table = _tables_now()["Settings"]
    result = {}
    for key, value in zip(table["key"], table["value"]):
        number = float(value)
        result[key] = int(number) if key == "baseline_days" else number
    return result


def update_settings(**changes):
    """Input: one or more settings, e.g. update_settings(tariff_rate=0.55)."""
    cleaned = {k: v.validate_setting(k, val) for k, val in changes.items()}
    table = _tables_now()["Settings"]
    for key, value in cleaned.items():
        table.loc[table["key"] == key, "value"] = str(value)
    _commit()


# =====================================================================
# BUILDINGS
# =====================================================================
def add_building(name, location, floor_area, op_start, op_end, building_id=None, owner_id=""):
    """INSERT. Returns the new building ID. owner_id = the customer who owns it (empty = company-owned)."""
    name = v.validate_required(name, "Building name")
    location = v.validate_required(location, "Location")
    area = v.validate_floor_area(floor_area)
    start, end = v.validate_operating_hours(op_start, op_end)
    owner_id = _check_owner(owner_id)
    table = _tables_now()["Buildings"]
    if (table["name"].str.lower() == name.lower()).any():
        raise ValidationError(f"A building named '{name}' already exists.")
    if building_id in (None, ""):
        building_id = _next_id(table, "building_id", "B")
    else:
        building_id = v.validate_building_id(building_id)
        if (table["building_id"] == building_id).any():
            raise ValidationError(f"Building ID {building_id} already exists.")
    _add_row("Buildings", {"building_id": building_id, "name": name, "location": location,
                           "floor_area_sqm": area, "operating_start": start, "operating_end": end,
                           "status": "Active", "owner_id": owner_id})
    _commit()
    return building_id


def get_building(building_id):
    building_id = v.validate_building_id(building_id)
    table = _tables_now()["Buildings"]
    found = table[table["building_id"] == building_id]
    if found.empty:
        raise ValidationError(f"Building {building_id} not found.")
    return _records(found)[0]


def search_buildings(keyword="", status=None, owner_id=None):
    """SEARCH by ID, name or location (partial match). owner_id=None means all owners (company view)."""
    table = _tables_now()["Buildings"]
    if owner_id is not None:
        table = table[table["owner_id"] == owner_id]
    word = keyword.strip()
    if word:
        match = pd.Series(False, index=table.index)
        for column in ("building_id", "name", "location"):
            match |= table[column].str.contains(word, case=False, regex=False)
        table = table[match]
    if status:
        table = table[table["status"] == status]
    return _records(table.sort_values("building_id"))


def update_building(building_id, name, location, floor_area, op_start, op_end, owner_id=None):
    """UPDATE all editable fields of a building. owner_id=None leaves the owner unchanged."""
    building_id = v.validate_building_id(building_id)
    name = v.validate_required(name, "Building name")
    location = v.validate_required(location, "Location")
    area = v.validate_floor_area(floor_area)
    start, end = v.validate_operating_hours(op_start, op_end)
    get_building(building_id)                                   # raises if missing
    new_owner = None if owner_id is None else _check_owner(owner_id)
    table = _tables_now()["Buildings"]
    same_name = (table["name"].str.lower() == name.lower()) & (table["building_id"] != building_id)
    if same_name.any():
        raise ValidationError(f"Another building is already named '{name}'.")
    row = table["building_id"] == building_id
    table.loc[row, ["name", "location", "floor_area_sqm", "operating_start", "operating_end"]] = \
        [name, location, area, start, end]
    if new_owner is not None:
        table.loc[row, "owner_id"] = new_owner
    _tables["Buildings"] = _tidy("Buildings", table)
    _commit()


def deactivate_building(building_id):
    """
    DELETE (soft). Marks the building Inactive and deactivates all its meters.
    History is kept because the records are needed for baselines and reports.
    Returns the number of meters that were deactivated.
    """
    building = get_building(building_id)
    if building["status"] == "Inactive":
        raise ValidationError(f"Building {building['building_id']} is already inactive.")
    tables = _tables_now()
    tables["Buildings"].loc[tables["Buildings"]["building_id"] == building["building_id"], "status"] = "Inactive"
    meters = tables["Meters"]
    affected = (meters["building_id"] == building["building_id"]) & (meters["status"] == "Active")
    count = int(affected.sum())
    meters.loc[affected, "status"] = "Inactive"
    _commit()
    return count


def reactivate_building(building_id):
    """Brings a building back. Its meters stay inactive until reactivated one by one."""
    building = get_building(building_id)
    if building["status"] == "Active":
        raise ValidationError(f"Building {building['building_id']} is already active.")
    table = _tables_now()["Buildings"]
    table.loc[table["building_id"] == building["building_id"], "status"] = "Active"
    _commit()


# =====================================================================
# METERS
# =====================================================================
def _meters_with_buildings():
    tables = _tables_now()
    names = tables["Buildings"][["building_id", "name", "status", "owner_id"]].rename(
        columns={"name": "building_name", "status": "building_status"})
    return tables["Meters"].merge(names, on="building_id", how="left")


def add_meter(building_id, zone_name, meter_type, meter_id=None):
    """INSERT. The building must exist and be Active."""
    building = get_building(building_id)
    if building["status"] != "Active":
        raise ValidationError("Cannot add a meter to an inactive building.")
    zone_name = v.validate_required(zone_name, "Zone name")
    meter_type = v.validate_meter_type(meter_type)
    table = _tables_now()["Meters"]
    same = ((table["building_id"] == building["building_id"]) &
            (table["zone_name"].str.lower() == zone_name.lower()) & (table["meter_type"] == meter_type))
    if same.any():
        raise ValidationError(f"This building already has a {meter_type} meter for zone '{zone_name}'.")
    if meter_id in (None, ""):
        meter_id = _next_id(table, "meter_id", "M")
    else:
        meter_id = v.validate_meter_id(meter_id)
        if (table["meter_id"] == meter_id).any():
            raise ValidationError(f"Meter ID {meter_id} already exists.")
    _add_row("Meters", {"meter_id": meter_id, "building_id": building["building_id"], "zone_name": zone_name,
                        "meter_type": meter_type, "status": "Active"})
    _commit()
    return meter_id


def get_meter(meter_id):
    meter_id = v.validate_meter_id(meter_id)
    table = _meters_with_buildings()
    found = table[table["meter_id"] == meter_id]
    if found.empty:
        raise ValidationError(f"Meter {meter_id} not found.")
    return _records(found)[0]


def search_meters(keyword="", building_id=None, status=None, owner_id=None):
    """SEARCH by meter ID, zone or building name; optional building, status and owner filters."""
    table = _meters_with_buildings()
    if owner_id is not None:
        table = table[table["owner_id"] == owner_id]
    word = keyword.strip()
    if word:
        match = pd.Series(False, index=table.index)
        for column in ("meter_id", "zone_name", "building_name"):
            match |= table[column].str.contains(word, case=False, regex=False)
        table = table[match]
    if building_id:
        table = table[table["building_id"] == v.validate_building_id(building_id)]
    if status:
        table = table[table["status"] == status]
    return _records(table.sort_values("meter_id"))


def update_meter(meter_id, zone_name, meter_type):
    """UPDATE zone name and type. A meter cannot be moved to another building."""
    meter = get_meter(meter_id)
    zone_name = v.validate_required(zone_name, "Zone name")
    meter_type = v.validate_meter_type(meter_type)
    table = _tables_now()["Meters"]
    same = ((table["building_id"] == meter["building_id"]) & (table["zone_name"].str.lower() == zone_name.lower())
            & (table["meter_type"] == meter_type) & (table["meter_id"] != meter["meter_id"]))
    if same.any():
        raise ValidationError(f"This building already has a {meter_type} meter for zone '{zone_name}'.")
    table.loc[table["meter_id"] == meter["meter_id"], ["zone_name", "meter_type"]] = [zone_name, meter_type]
    _commit()


def deactivate_meter(meter_id):
    meter = get_meter(meter_id)
    if meter["status"] == "Inactive":
        raise ValidationError(f"Meter {meter['meter_id']} is already inactive.")
    table = _tables_now()["Meters"]
    table.loc[table["meter_id"] == meter["meter_id"], "status"] = "Inactive"
    _commit()


def reactivate_meter(meter_id):
    meter = get_meter(meter_id)
    if meter["status"] == "Active":
        raise ValidationError(f"Meter {meter['meter_id']} is already active.")
    if meter["building_status"] != "Active":
        raise ValidationError("Reactivate the building first.")
    table = _tables_now()["Meters"]
    table.loc[table["meter_id"] == meter["meter_id"], "status"] = "Active"
    _commit()


# =====================================================================
# ENERGY RECORDS (daily readings)
# =====================================================================
def _check_reading_fields(reading_date, kwh_operating, kwh_after_hours):
    return (v.validate_date(reading_date, "Reading date"),
            v.validate_kwh(kwh_operating, "Operating-hours kWh"),
            v.validate_kwh(kwh_after_hours, "After-hours kWh"))


def _next_reading_id(table):
    return 1 if table.empty else int(table["reading_id"].max()) + 1


def add_reading(meter_id, reading_date, kwh_operating, kwh_after_hours):
    """INSERT one daily record. Meter must be Active; one record per meter per date."""
    meter = get_meter(meter_id)
    if meter["status"] != "Active":
        raise ValidationError("Cannot add a record to an inactive meter.")
    date_, op, after = _check_reading_fields(reading_date, kwh_operating, kwh_after_hours)
    table = _tables_now()["Records"]
    if ((table["meter_id"] == meter["meter_id"]) & (table["reading_date"] == date_)).any():
        raise ValidationError(f"Meter {meter['meter_id']} already has a record for {date_} "
                              "(it may be archived - restore it instead).")
    new_id = _next_reading_id(table)
    _add_row("Records", {"reading_id": new_id, "meter_id": meter["meter_id"], "reading_date": date_,
                         "kwh_operating": op, "kwh_after_hours": after, "status": "Active"})
    _commit()
    return new_id


def bulk_add_readings(rows):
    """
    Fast insert of many records with ONE save (used by sample_data.py).
    rows: list of (meter_id, date, kwh_operating, kwh_after_hours). All-or-nothing.
    """
    tables = _tables_now()
    known_meters = set(tables["Meters"]["meter_id"])
    table = tables["Records"]
    seen = set(zip(table["meter_id"], table["reading_date"]))
    next_id = _next_reading_id(table)
    new_rows = []
    for meter_id, d, op, after in rows:
        d, op, after = _check_reading_fields(d, op, after)
        if meter_id not in known_meters:
            raise ValidationError(f"Meter {meter_id} not found.")
        if (meter_id, d) in seen:
            raise ValidationError(f"Meter {meter_id} already has a record for {d}.")
        seen.add((meter_id, d))
        new_rows.append([next_id, meter_id, d, op, after, "Active"])
        next_id += 1
    new = pd.DataFrame(new_rows, columns=COLUMNS["Records"])
    tables["Records"] = _tidy("Records", new if table.empty else pd.concat([table, new], ignore_index=True))
    _commit()
    return len(new_rows)


def get_reading(reading_id):
    table = _tables_now()["Records"]
    found = table[table["reading_id"] == reading_id]
    if found.empty:
        raise ValidationError(f"Record #{reading_id} not found.")
    return _records(found)[0]


def search_readings(meter_id=None, building_id=None, start_date=None, end_date=None, limit=None,
                    status=None, reading_id=None, owner_id=None):
    """SEARCH records by meter, building, date range, status or record ID. Newest first."""
    start_date, end_date = v.validate_date_range(start_date, end_date)
    tables = _tables_now()
    names = tables["Buildings"][["building_id", "name", "owner_id"]].rename(columns={"name": "building_name"})
    table = (tables["Records"]
             .merge(tables["Meters"][["meter_id", "building_id", "zone_name", "meter_type"]], on="meter_id")
             .merge(names, on="building_id"))
    if owner_id is not None:
        table = table[table["owner_id"] == owner_id]
    if meter_id:
        table = table[table["meter_id"] == v.validate_meter_id(meter_id)]
    if building_id:
        table = table[table["building_id"] == v.validate_building_id(building_id)]
    if status:
        table = table[table["status"] == status]
    if reading_id:
        table = table[table["reading_id"] == int(reading_id)]
    if start_date:
        table = table[table["reading_date"] >= start_date]
    if end_date:
        table = table[table["reading_date"] <= end_date]
    table = table.sort_values(["reading_date", "meter_id"], ascending=[False, True])
    if limit:
        table = table.head(int(limit))
    return _records(table)


def get_meter_history(meter_id, include_archived=False):
    """Records of one meter, OLDEST first. Archived records are left out unless asked for."""
    meter_id = v.validate_meter_id(meter_id)
    table = _tables_now()["Records"]
    table = table[table["meter_id"] == meter_id]
    if not include_archived:
        table = table[table["status"] == "Active"]
    return _records(table.sort_values("reading_date"))


def update_reading(reading_id, reading_date, kwh_operating, kwh_after_hours):
    """UPDATE a record (e.g. to fix a typing error)."""
    existing = get_reading(reading_id)
    if existing["status"] == "Archived":
        raise ValidationError("Archived records cannot be edited. Restore the record first.")
    date_, op, after = _check_reading_fields(reading_date, kwh_operating, kwh_after_hours)
    table = _tables_now()["Records"]
    clash = ((table["meter_id"] == existing["meter_id"]) & (table["reading_date"] == date_)
             & (table["reading_id"] != reading_id))
    if clash.any():
        raise ValidationError(f"Meter {existing['meter_id']} already has a record for {date_}.")
    table.loc[table["reading_id"] == reading_id, ["reading_date", "kwh_operating", "kwh_after_hours"]] = \
        [date_, op, after]
    _tables["Records"] = _tidy("Records", table)
    _commit()


def delete_reading(reading_id):
    """Permanent delete - only for records entered by mistake (normally use archive)."""
    get_reading(reading_id)
    table = _tables_now()["Records"]
    _tables["Records"] = table[table["reading_id"] != reading_id].reset_index(drop=True)
    _commit()


def archive_reading(reading_id):
    """DELETE (soft) for energy records: the record stays in the file but is ignored by the analytics."""
    existing = get_reading(reading_id)
    if existing["status"] == "Archived":
        raise ValidationError("This record is already archived.")
    table = _tables_now()["Records"]
    table.loc[table["reading_id"] == reading_id, "status"] = "Archived"
    _commit()


def restore_reading(reading_id):
    existing = get_reading(reading_id)
    if existing["status"] == "Active":
        raise ValidationError("This record is already active.")
    table = _tables_now()["Records"]
    table.loc[table["reading_id"] == reading_id, "status"] = "Active"
    _commit()


# =====================================================================
# USER ACCOUNTS  (passwords are stored only as salted hashes - see auth.py)
# =====================================================================
def add_user(username, password_hash, salt, full_name, organisation, email, role):
    """INSERT a user account. Returns the new user ID (U001, U002, ...)."""
    table = _tables_now()["Users"]
    if (table["username"].str.lower() == username.lower()).any():
        raise ValidationError(f"The username '{username}' is already taken.")
    if (table["email"].str.lower() == email.lower()).any():
        raise ValidationError("An account with this email already exists.")
    user_id = _next_id(table, "user_id", "U")
    _add_row("Users", {"user_id": user_id, "username": username, "password_hash": password_hash, "salt": salt,
                       "full_name": full_name, "organisation": organisation, "email": email, "role": role,
                       "status": "Active", "created_at": datetime.now().strftime("%Y-%m-%d %H:%M")})
    _commit()
    return user_id


def get_user(user_id):
    table = _tables_now()["Users"]
    found = table[table["user_id"] == str(user_id)]
    if found.empty:
        raise ValidationError(f"User {user_id} not found.")
    return _records(found)[0]


def get_user_by_username(username):
    """Returns the user as a dict, or None if there is no such username."""
    table = _tables_now()["Users"]
    found = table[table["username"].str.lower() == str(username).strip().lower()]
    return None if found.empty else _records(found)[0]


def search_users(keyword="", role=None, status=None):
    table = _tables_now()["Users"]
    word = keyword.strip()
    if word:
        match = pd.Series(False, index=table.index)
        for column in ("username", "full_name", "organisation", "email"):
            match |= table[column].str.contains(word, case=False, regex=False)
        table = table[match]
    if role:
        table = table[table["role"] == role]
    if status:
        table = table[table["status"] == status]
    return _records(table.sort_values("user_id"))


def update_user(user_id, **fields):
    """UPDATE some fields of a user (full_name, organisation, email, password_hash, salt, status)."""
    allowed = {"full_name", "organisation", "email", "password_hash", "salt", "status"}
    unknown = set(fields) - allowed
    if unknown:
        raise ValidationError(f"Cannot change: {', '.join(sorted(unknown))}")
    get_user(user_id)
    table = _tables_now()["Users"]
    if "email" in fields:
        clash = (table["email"].str.lower() == fields["email"].lower()) & (table["user_id"] != str(user_id))
        if clash.any():
            raise ValidationError("Another account already uses this email.")
    for column, value in fields.items():
        table.loc[table["user_id"] == str(user_id), column] = value
    _commit()


# ---- ownership checks (a customer may only touch their own data) ----------
def _check_owner(owner_id):
    """Owner must be empty (company-owned) or an existing Customer account."""
    if owner_id in (None, ""):
        return ""
    user = get_user(owner_id)
    if user["role"] != "Customer":
        raise ValidationError("Buildings can only be assigned to customer accounts.")
    return user["user_id"]


def require_building_owner(building_id, owner_id):
    """owner_id=None = company staff (no restriction). Otherwise the building must belong to that customer."""
    if owner_id is not None and get_building(building_id)["owner_id"] != owner_id:
        raise ValidationError("You do not have access to this building.")


def require_meter_owner(meter_id, owner_id):
    if owner_id is not None and get_meter(meter_id)["owner_id"] != owner_id:
        raise ValidationError("You do not have access to this meter.")


def require_reading_owner(reading_id, owner_id):
    if owner_id is not None:
        require_meter_owner(get_reading(reading_id)["meter_id"], owner_id)
