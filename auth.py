"""
auth.py
Accounts and security: register, log in, change password.
Passwords are NEVER stored. We store a random salt + a PBKDF2-SHA256 hash of the password.
"""
import hashlib
import hmac
import secrets
import string

import data_manager as dm
import validators as v
from validators import ValidationError

ITERATIONS = 200_000
DEFAULT_ADMIN = {"username": "admin", "password": "Admin@123"}      # company account - change it after first login


def _hash(password, salt_hex):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), ITERATIONS).hex()


def make_password_record(password):
    """Input: a plain password. Output: (hash, salt) - these are what we save."""
    salt = secrets.token_hex(16)
    return _hash(password, salt), salt


def public_user(user):
    """The user without the password hash and salt (safe to keep in memory and show)."""
    return {k: val for k, val in user.items() if k not in ("password_hash", "salt")}


def ensure_default_admin():
    """First run: creates the company administrator account if there is no company account yet."""
    if not dm.search_users(role="Company"):
        hashed, salt = make_password_record(DEFAULT_ADMIN["password"])
        dm.add_user(DEFAULT_ADMIN["username"], hashed, salt, "System Administrator", "UEM Edgenta",
                    "admin@example.com", "Company")


def register_customer(full_name, organisation, email, username, password, confirm):
    """Creates a Customer account after validating every field. Returns the public user dict."""
    full_name = v.validate_text(full_name, "Full name")
    organisation = v.validate_text(organisation, "Organisation / company name")
    email = v.validate_email(email)
    username = v.validate_username(username)
    password = v.validate_password(password)
    if password != confirm:
        raise ValidationError("The two passwords do not match.")
    hashed, salt = make_password_record(password)
    user_id = dm.add_user(username, hashed, salt, full_name, organisation, email, "Customer")
    return public_user(dm.get_user(user_id))


def login(username, password):
    """Returns the public user dict if the username and password are right, otherwise raises ValidationError."""
    user = dm.get_user_by_username(username or "")
    if user is None:
        _hash(password or "", "00" * 16)             # same waiting time, so the answer does not reveal usernames
        raise ValidationError("Incorrect username or password.")
    if not hmac.compare_digest(_hash(password or "", user["salt"]), user["password_hash"]):
        raise ValidationError("Incorrect username or password.")
    if user["status"] != "Active":
        raise ValidationError("This account has been deactivated. Please contact UEM Edgenta.")
    return public_user(user)


def change_password(user_id, old_password, new_password, confirm):
    user = dm.get_user(user_id)
    if not hmac.compare_digest(_hash(old_password or "", user["salt"]), user["password_hash"]):
        raise ValidationError("Your current password is not correct.")
    new_password = v.validate_password(new_password)
    if new_password != confirm:
        raise ValidationError("The two new passwords do not match.")
    if new_password == old_password:
        raise ValidationError("The new password must be different from the current one.")
    hashed, salt = make_password_record(new_password)
    dm.update_user(user_id, password_hash=hashed, salt=salt)


def reset_password(user_id):
    """Company staff: gives a customer a new temporary password (shown once). Returns that password."""
    dm.get_user(user_id)
    letters = string.ascii_letters
    temp = "".join(secrets.choice(letters) for _ in range(7)) + "".join(secrets.choice(string.digits) for _ in range(3))
    hashed, salt = make_password_record(temp)
    dm.update_user(user_id, password_hash=hashed, salt=salt)
    return temp


def update_profile(user_id, full_name, organisation, email):
    dm.update_user(user_id, full_name=v.validate_text(full_name, "Full name"),
                   organisation=v.validate_text(organisation, "Organisation / company name"),
                   email=v.validate_email(email))
    return public_user(dm.get_user(user_id))


def set_status(user_id, status):
    user = dm.get_user(user_id)
    if user["role"] == "Company":
        raise ValidationError("Company accounts cannot be deactivated here.")
    dm.update_user(user_id, status=status)
