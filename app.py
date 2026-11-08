"""
app.py
------
Flask backend for the Household Electricity Consumption & Cost
Prediction System.

This file = routes + auth + error handling ("plumbing"). It calls out
to two other files rather than doing everything itself:
  - database.py    -> the SQLite tables (User, Household, Appliance, WeeklyLog)
  - calculations.py -> the actual electricity maths

Covers the existing account, household, appliance and dashboard routes, plus
public Stats SA ML endpoints for regional electricity distribution, the
national production index, and higher-than-usual distribution classification.
Personal household ML forecasts are separate because they require verified
bill-history records and a suitable bill database model.
"""

import json
import os
import re
import time
from datetime import date
from functools import wraps
from pathlib import Path

from flask import Flask, request, jsonify, session, redirect, url_for, send_from_directory
from flask_cors import CORS
from sqlalchemy import func

import twofactor
from database import db, init_db, User, Household, Appliance, WeeklyLog, BillRecord, PredictionRecord
from calculations import (
    parse_appliance_data,
    calculate_metrics,
    calculate_tariff_cost,
    generate_recommendations,
    DEFAULT_TARIFF_RATE,
    DEFAULT_DATA_DIR,
    DEFAULT_MODEL_DIR,
    load_distribution_data,
    predict_distribution_next_month,
    predict_production_index_next_month,
    predict_high_demand_probability,
)

app = Flask(__name__)

# --- Config -------------------------------------------------------
app.config.update(
    SECRET_KEY=os.environ.get("SECRET_KEY", "dev-capstone-secret-key-2026"),
    SQLALCHEMY_DATABASE_URI=os.environ.get("DATABASE_URL", "sqlite:///household_energy.db"),
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    SESSION_COOKIE_HTTPONLY=True,   # JS can't read the session cookie (helps against XSS)
    SESSION_COOKIE_SAMESITE="Lax",  # fine as long as Flask serves the front end itself
)

if app.config["SECRET_KEY"] == "dev-capstone-secret-key-2026":
    app.logger.warning("Using the default SECRET_KEY - set a real one before deploying.")

# Who counts as an admin. The users table has no admin flag, so admins are
# identified by email: set ADMIN_EMAILS to one or more comma-separated emails
# (for example "admin@example.com,second@example.com") and log in with one of
# those accounts. If it isn't set, nobody is an admin and the admin routes stay
# locked. Register the admin account before the app goes public, because
# registration doesn't verify email addresses.
ADMIN_EMAILS = {
    email.strip().lower()
    for email in os.environ.get("ADMIN_EMAILS", "").split(",")
    if email.strip()
}
if not ADMIN_EMAILS:
    app.logger.warning("ADMIN_EMAILS is not set - the admin dashboard is locked for everyone.")

# supports_credentials=True: keeps login sessions working even if the
# front end ever runs from a separate dev server instead of through
# Flask's own templates (their fetch() calls would need credentials: "include").
CORS(app, supports_credentials=True)
init_db(app)


# --- Helpers --------------------------------------------------------

def login_required(f):
    """Blocks a route unless someone's logged in. API calls get a 401 (JSON);
    normal page visits get redirected to the login page."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            if request.is_json or request.path.startswith("/api/"):
                return jsonify({"error": "Unauthorized. Please log in first."}), 401
            return redirect(url_for("render_page", page="login"))
        return f(*args, **kwargs)
    return decorated


def get_or_create_household(user_id, default_name="Main Residence"):
    """Every user should have exactly one household. Registration already
    creates it - this is just a safety net for older/edited accounts."""
    household = Household.query.filter_by(user_id=user_id).first()
    if not household:
        household = Household(user_id=user_id, name=default_name, tariff_rate=DEFAULT_TARIFF_RATE)
        db.session.add(household)
        db.session.commit()
    return household


def is_admin_user(user_id):
    """True when this user's email is listed in ADMIN_EMAILS. Checked against
    the database on every request, so removing someone from ADMIN_EMAILS takes
    effect straight away instead of waiting for their session to expire."""
    user = db.session.get(User, user_id)
    return bool(user and user.email.strip().lower() in ADMIN_EMAILS)


def admin_required(f):
    """Blocks a route unless the logged-in user is an admin. Not logged in gets
    401; logged in but not an admin gets 403."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            return jsonify({"error": "Unauthorized. Please log in first."}), 401
        if not is_admin_user(session["user_id"]):
            return jsonify({"error": "Forbidden. Admin access required."}), 403
        return f(*args, **kwargs)
    return decorated


# --- Errors & page routing ------------------------------------------

@app.after_request
def keep_pages_fresh(response):
    """Make browsers re-check pages, scripts and styles on every load.

    Without this a browser can keep using an OLD cached script after you update
    the project, and the new backend then fails against the old page code.
    "no-cache" still allows fast 304 replies, it just forces the check.
    """
    if request.path == "/" or request.path.endswith((".html", ".js", ".css")):
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.errorhandler(404)
@app.errorhandler(500)
def handle_errors(error):
    """Return JSON errors for API requests and simple page errors for browsers."""
    code = getattr(error, "code", 500)
    if code == 500:
        db.session.rollback()
        app.logger.exception("Unhandled server error")

    # Keep API responses predictable so JavaScript can display a useful message.
    if request.path.startswith("/api/"):
        message = getattr(error, "description", "Not found") if code == 404 else "Internal server error."
        return jsonify({"error": message}), code

    # The supplied project keeps HTML files in the project root, not templates/.
    # Serve a custom error page if one exists; otherwise return a safe plain message.
    error_filename = f"{code}.html"
    if (Path(app.root_path) / error_filename).is_file():
        return send_from_directory(app.root_path, error_filename), code
    message = "Page not found." if code == 404 else "Something went wrong while loading the page."
    return message, code


# These names are the HTML pages supplied with the existing frontend. An allowlist
# prevents the page route from becoming a way to request arbitrary files.
FRONTEND_PAGES = {
    "index", "register", "login", "household", "appliances",
    "dashboard", "estimate", "weekly", "bills", "history", "admin", "ml",
}


@app.route("/")
def home_page():
    """Open the existing home page at the base URL."""
    return redirect(url_for("render_page", page="index"))


@app.route("/<page>.html")
def render_page(page):
    """Serve one of the supplied HTML files without requiring a templates folder.

    Household and appliance setup pages retain the original login requirement.
    """
    if page not in FRONTEND_PAGES:
        return "Page not found.", 404

    protected_pages = {"household", "appliances"}
    if page in protected_pages and "user_id" not in session:
        return redirect(url_for("render_page", page="login"))

    # admin.html is for admins only: visitors who aren't logged in go to the
    # login page, and logged-in users who aren't admins are turned away.
    if page == "admin":
        if "user_id" not in session:
            return redirect(url_for("render_page", page="login"))
        if not is_admin_user(session["user_id"]):
            return "Forbidden.", 403

    html_path = Path(app.root_path) / f"{page}.html"
    if not html_path.is_file():
        return "Page not found.", 404
    return send_from_directory(app.root_path, html_path.name)


@app.route("/css/<path:filename>")
def serve_css(filename):
    """Serve the existing CSS files while keeping them inside the css folder."""
    return send_from_directory(Path(app.root_path) / "css", filename)


@app.route("/js/<path:filename>")
def serve_javascript(filename):
    """Serve the existing frontend scripts from the project's js folder."""
    return send_from_directory(Path(app.root_path) / "js", filename)


# --- Guest calculator (FR1) ------------------------------------------

@app.route("/api/guest/calculate", methods=["POST"])
def api_guest_calculate():
    """No account needed - appliances come straight from the request body
    and are calculated on the spot. Nothing is saved."""
    data = request.get_json() or {}

    try:
        tariff = float(data.get("tariff_rate", DEFAULT_TARIFF_RATE))
        if tariff < 0:
            raise ValueError
    except (ValueError, TypeError):
        return jsonify({"error": "Tariff rate must be a non-negative number."}), 400

    appliances_raw = data.get("appliances", [])
    if not appliances_raw:
        return jsonify({"error": "Please enter at least one appliance."}), 400

    processed = []
    total_monthly_kwh = 0.0

    for item in appliances_raw:
        appliance_data, err = parse_appliance_data(item)
        if err:
            return jsonify({"error": err}), 400

        metrics = calculate_metrics(
            appliance_data["wattage"], appliance_data["hours"], appliance_data["days"], tariff
        )
        total_monthly_kwh += metrics["monthly_kwh"]
        processed.append({
            "name": appliance_data["name"],
            "wattage": appliance_data["wattage"],
            "hours_per_day": appliance_data["hours"],
            "days_per_week": appliance_data["days"],
            **metrics,
        })

    processed.sort(key=lambda item: item["monthly_kwh"], reverse=True)  # biggest users first (FR10)
    top_consumers = processed[:3]

    # Optional: price the household total with one of the Gauteng tariffs
    # (block rates + fixed monthly charge). Leave "municipality" out and the
    # flat tariff_rate above is used, exactly as before. Per-appliance costs
    # always use the flat rate, because blocks apply to the whole bill.
    total_monthly_cost = round(total_monthly_kwh * tariff, 2)
    tariff_breakdown = None
    municipality = str(data.get("municipality") or "").strip()
    if municipality:
        try:
            tariff_breakdown = calculate_tariff_cost(
                total_monthly_kwh, municipality, data.get("three_phase") is True
            )
        except ValueError as error:
            return jsonify({"error": str(error)}), 400
        total_monthly_cost = tariff_breakdown["total_cost"]

    return jsonify({
        "success": True,
        "tariff_rate": tariff,
        "total_monthly_kwh": round(total_monthly_kwh, 2),
        "total_monthly_cost": total_monthly_cost,
        "tariff_breakdown": tariff_breakdown,
        "top_consumers": top_consumers,
        "all_appliances": processed,
        "recommendations": generate_recommendations(top_consumers),  # FR11, simple version
    }), 200


# --- Accounts (FR2) with two-factor sign-in --------------------------------
#
# Registering and logging in are now TWO steps:
#   1. /api/auth/register or /api/auth/login checks the details, emails a
#      6-digit code (see twofactor.py) and remembers who is "pending" in the
#      session. The user is NOT logged in yet.
#   2. /api/auth/verify takes the code. Only a correct code creates the real
#      login session (session["user_id"]).
# Registration uses the same code to prove the email address really exists.

EMAIL_PATTERN = re.compile(
    r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}$"
)
PENDING_AUTH_MAX_AGE_SECONDS = 15 * 60  # time allowed to finish step 2


def _start_pending_auth(user, purpose):
    """Remember who is mid-way through signing in. This is NOT a login."""
    session.clear()
    session["pending_auth"] = {
        "user_id": user.id,
        "purpose": purpose,
        "started": int(time.time()),
    }


def _get_pending_auth():
    """Return (user, purpose) for a half-finished sign-in, or (None, None)."""
    pending = session.get("pending_auth")
    if not isinstance(pending, dict):
        return None, None
    if time.time() - int(pending.get("started", 0)) > PENDING_AUTH_MAX_AGE_SECONDS:
        session.pop("pending_auth", None)
        return None, None
    if pending.get("purpose") not in twofactor.PURPOSES:
        return None, None
    user = db.session.get(User, pending.get("user_id"))
    if user is None:
        return None, None
    return user, pending["purpose"]


def _code_reply(user, purpose, message, delivery, resend_after, **extra):
    """The JSON the front end needs to show the 'enter your code' step."""
    return {
        "message": message,
        "code_required": True,
        "purpose": purpose,
        "email": twofactor.mask_email(user.email),
        "delivery": delivery,  # "email", or "console" in DEV MODE (no SMTP set)
        "code_length": twofactor.CODE_LENGTH,
        "expires_in_minutes": twofactor.CODE_LIFETIME_MINUTES,
        "resend_after": resend_after,
        **extra,
    }


def _send_code_response(user, purpose, status_code, message, reuse_active_code=False):
    """Create a code, email it and build the JSON reply for the front end.

    reuse_active_code=True (used by register/login): if a valid code was sent
    moments ago, don't error - just show the code box so they can enter it.
    The explicit "resend" button leaves it False, so it reports the wait instead.
    """
    issued = twofactor.issue_code(user, purpose)
    if issued.error:
        if reuse_active_code and issued.already_sent:
            return jsonify(_code_reply(
                user, purpose,
                "We already emailed you a code a moment ago. Enter it below, "
                f"or wait {issued.retry_after} seconds to get a new one.",
                twofactor.delivery_mode(), issued.retry_after, already_sent=True,
            )), 200
        return jsonify({"error": issued.error, "retry_after": issued.retry_after}), 429
    try:
        delivery = twofactor.send_code_email(user.email, issued.code, purpose)
    except twofactor.EmailDeliveryError:
        # Don't count a code that never arrived against the resend limits.
        db.session.delete(issued.row)
        db.session.commit()
        return jsonify({
            "error": "We couldn't send the code to that email address. "
                     "Check it is correct and try again.",
        }), 502
    return jsonify(_code_reply(
        user, purpose, message, delivery, twofactor.RESEND_COOLDOWN_SECONDS,
    )), status_code


@app.route("/api/auth/email-available", methods=["GET"])
def api_email_available():
    """Lets the sign-up form say 'already registered' before it is submitted."""
    email = (request.args.get("email") or "").strip().lower()
    if not EMAIL_PATTERN.match(email):
        return jsonify({"valid": False, "available": False,
                        "message": "Please enter a valid email address."}), 200
    existing = User.query.filter(func.lower(User.email) == email).first()
    taken = bool(existing and existing.email_verified)
    return jsonify({
        "valid": True,
        "available": not taken,
        "message": "An account with this email already exists. Please log in." if taken else "",
    }), 200


@app.route("/api/auth/register", methods=["POST"])
def api_register():
    """Step 1 of sign-up: create the (unverified) account and email a code.

    The frontend asks for a full name, email and password but has no username
    field, so a username is generated from the email unless one is supplied.
    The user is only logged in after /api/auth/verify accepts the code.
    """
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    full_name = (data.get("full_name") or data.get("name") or "").strip()
    requested_username = (data.get("username") or "").strip()
    if not email or not password:
        return jsonify({"error": "Email and password are required."}), 400
    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters."}), 400
    if not EMAIL_PATTERN.match(email):
        return jsonify({"error": "Please enter a valid email address, for example name@gmail.com."}), 400

    # func.lower(...) == email is an exact, case-insensitive match. (ilike would
    # treat "_" and "%" in an address as wildcards and give false matches.)
    existing = User.query.filter(func.lower(User.email) == email).first()
    if existing and existing.email_verified:
        return jsonify({"error": "An account with this email already exists. Please log in."}), 409

    try:
        if existing:
            # An earlier sign-up was never finished. Let the person who can read
            # this inbox finish it: they get a new code and may pick a new password.
            user = existing
            user.set_password(password)
            household = Household.query.filter_by(user_id=user.id).first()
            if household and full_name:
                household.name = f"{full_name}'s Home"
        else:
            if requested_username:
                username = requested_username
                if User.query.filter(func.lower(User.username) == username.lower()).first():
                    return jsonify({"error": "That username is already taken."}), 409
            else:
                base_username = email.split("@", 1)[0].strip().lower()
                base_username = re.sub(r"[^a-z0-9_.-]+", ".", base_username).strip("._-") or "user"
                username = base_username
                suffix = 2
                while User.query.filter(func.lower(User.username) == username.lower()).first():
                    username = f"{base_username}{suffix}"
                    suffix += 1

            user = User(username=username, email=email, email_verified=False)
            user.set_password(password)
            db.session.add(user)
            db.session.flush()  # Obtain the user ID before creating the household.
            household_name = f"{full_name}'s Home" if full_name else f"{username}'s Home"
            db.session.add(Household(
                user_id=user.id, name=household_name, tariff_rate=DEFAULT_TARIFF_RATE,
            ))
        db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.exception("Registration failed")
        return jsonify({"error": "Registration failed. Please try again."}), 500

    _start_pending_auth(user, "register")
    return _send_code_response(
        user, "register", 201,
        "Almost done! We've emailed you a 6-digit code to confirm your email address.",
        reuse_active_code=True,
    )


@app.route("/api/auth/login", methods=["POST"])
def api_login():
    """Step 1 of login: check the password, then email a code (two-factor).

    Accepts an email or a username. A correct password does NOT log anyone in
    by itself - the session is only created by /api/auth/verify.
    """
    data = request.get_json(silent=True) or {}
    identifier = (data.get("email") or data.get("username") or "").strip().lower()
    password = data.get("password") or ""

    if not identifier or not password:
        return jsonify({"error": "Email/username and password are required."}), 400

    user = User.query.filter(
        (func.lower(User.email) == identifier) | (func.lower(User.username) == identifier)
    ).first()

    if user and user.check_password(password):
        _start_pending_auth(user, "login")
        return _send_code_response(
            user, "login", 200,
            "Password accepted. We've emailed you a 6-digit code to finish logging in.",
            reuse_active_code=True,
        )

    return jsonify({"error": "Invalid email/username or password."}), 401


@app.route("/api/auth/verify", methods=["POST"])
def api_verify_code():
    """Step 2: check the emailed code and, if it is right, log the user in."""
    user, purpose = _get_pending_auth()
    if user is None:
        return jsonify({
            "error": "Your sign-in timed out. Please start again.",
            "restart": True,
        }), 401

    data = request.get_json(silent=True) or {}
    status, attempts_left = twofactor.check_code(user, purpose, data.get("code"))

    if status == "ok":
        if not user.email_verified:
            user.email_verified = True  # they just proved they can read this inbox
            db.session.commit()
        session.clear()
        session["user_id"] = user.id
        session["username"] = user.username
        return jsonify({
            "message": "Verified! You're logged in.",
            "user": {"id": user.id, "username": user.username, "email": user.email},
            "redirect": "household.html" if purpose == "register" else "dashboard.html",
        }), 200

    if status == "invalid":
        plural = "" if attempts_left == 1 else "s"
        return jsonify({
            "error": f"That code isn't right. You have {attempts_left} attempt{plural} left.",
            "attempts_left": attempts_left,
        }), 400
    if status == "malformed":
        return jsonify({"error": f"Enter the {twofactor.CODE_LENGTH}-digit code from your email."}), 400
    if status == "locked":
        return jsonify({
            "error": "Too many wrong attempts. Request a new code to try again.",
            "needs_new_code": True,
        }), 429
    if status == "expired":
        return jsonify({"error": "That code has expired. Request a new one.", "needs_new_code": True}), 400
    return jsonify({"error": "There is no active code. Request a new one.", "needs_new_code": True}), 400


@app.route("/api/auth/resend", methods=["POST"])
def api_resend_code():
    """Email a fresh code to someone who is part-way through signing in."""
    user, purpose = _get_pending_auth()
    if user is None:
        return jsonify({
            "error": "Your sign-in timed out. Please start again.",
            "restart": True,
        }), 401
    return _send_code_response(user, purpose, 200, "A new code is on its way.")


@app.route("/api/auth/logout", methods=["POST"])
def api_logout():
    session.clear()
    return jsonify({"message": "Logged out successfully."}), 200

@app.route("/api/auth/delete-account", methods=["DELETE"])
@login_required
def api_delete_account():
    """Permanently delete the logged-in user's account and associated data."""

    data = request.get_json(silent=True) or {}
    password = data.get("password") or ""

    user = db.session.get(User, session["user_id"])

    if not user:
        session.clear()
        return jsonify({"error": "Account not found. Please log in again."}), 404

    # Require the current password before permanent deletion.
    if not user.check_password(password):
        return jsonify({"error": "Incorrect password. Account was not deleted."}), 401

    try:
        # SQLAlchemy cascades deletion to this user's related records.
        db.session.delete(user)
        db.session.commit()

        # End the user's login session.
        session.clear()

        return jsonify({
            "message": "Your account and all associated data have been permanently deleted."
        }), 200

    except Exception:
        db.session.rollback()
        app.logger.exception("Account deletion failed")
        return jsonify({
            "error": "Account deletion failed. Please try again."
        }), 500



# --- Household (FR3) --------------------------------------------------

@app.route("/api/household", methods=["GET", "POST"])
@login_required
def api_household():
    """Read or update the authenticated user's household profile."""
    household = get_or_create_household(session["user_id"])

    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        try:
            if "name" in data:
                name = str(data["name"] or "").strip()
                if not name or len(name) > 120:
                    raise ValueError("Household name must contain 1–120 characters.")
                household.name = name
            if "tariff_rate" in data:
                tariff = float(data["tariff_rate"])
                if tariff < 0:
                    raise ValueError("Tariff rate cannot be negative.")
                household.tariff_rate = tariff
            if "budget" in data:
                budget = float(data["budget"])
                if budget < 0:
                    raise ValueError("Budget cannot be negative.")
                household.budget = budget
            if "municipality" in data:
                household.municipality = str(data["municipality"] or "").strip() or None
            if "occupants" in data:
                occupants = int(data["occupants"])
                if occupants < 1:
                    raise ValueError("Occupants must be at least 1.")
                household.occupants = occupants
            if "property_type" in data:
                household.property_type = str(data["property_type"] or "House")[:60]
            if "rooms" in data:
                rooms = int(data["rooms"])
                if rooms < 1:
                    raise ValueError("Rooms must be at least 1.")
                household.rooms = rooms
            if "electricity_type" in data:
                household.electricity_type = str(data["electricity_type"] or "Prepaid")[:60]
            db.session.commit()
        except (ValueError, TypeError) as error:
            db.session.rollback()
            return jsonify({"error": str(error)}), 400
        except Exception:
            db.session.rollback()
            app.logger.exception("Could not save household")
            return jsonify({"error": "Could not save household information."}), 500

        return jsonify({"message": "Household saved successfully.", "household": household.to_dict()}), 200

    return jsonify({"household": household.to_dict()}), 200


@app.route("/api/weekly-logs", methods=["GET", "POST"])
@login_required
def api_weekly_logs():
    """List, create or delete weekly consumption records for the signed-in user."""
    user_id = session["user_id"]
    if request.method == "GET":
        logs = WeeklyLog.query.filter_by(user_id=user_id).order_by(
            WeeklyLog.week_year, WeeklyLog.week_number
        ).all()
        return jsonify({"weekly_logs": [log.to_dict() for log in logs]}), 200

    data = request.get_json(silent=True) or {}
    try:
        week_start = date.fromisoformat(str(data.get("week_start_date", "")))
        iso_year, week_number, _ = week_start.isocalendar()
        total_kwh = float(data.get("total_kwh"))
        if total_kwh < 0:
            raise ValueError("Usage cannot be negative.")
    except (TypeError, ValueError):
        return jsonify({"error": "Provide a valid week_start_date and non-negative total_kwh."}), 400

    existing = WeeklyLog.query.filter_by(
        user_id=user_id, week_year=iso_year, week_number=week_number
    ).first()
    if existing:
        return jsonify({"error": "That week has already been recorded."}), 409

    log = WeeklyLog(
        user_id=user_id,
        week_year=iso_year,
        week_number=week_number,
        week_start_date=week_start,
        total_kwh=total_kwh,
        is_unusual_week=bool(data.get("is_unusual_week", False)),
        notes=str(data.get("notes") or "")[:1000] or None,
    )
    try:
        db.session.add(log)
        db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.exception("Could not save weekly log")
        return jsonify({"error": "Could not save weekly record."}), 500
    return jsonify({"message": "Weekly record saved.", "log": log.to_dict()}), 201


@app.route("/api/household/weekly-log", methods=["POST"])
@login_required
def api_weekly_log_legacy():
    """Compatibility endpoint for older clients that only record week number/flag."""
    data = request.get_json(silent=True) or {}
    try:
        week_number = int(data.get("week_number", 1))
        if not 1 <= week_number <= 53:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({"error": "week_number must be between 1 and 53."}), 400
    log = WeeklyLog(
        user_id=session["user_id"], week_number=week_number,
        week_year=int(data.get("week_year") or date.today().isocalendar().year),
        is_unusual_week=bool(data.get("is_unusual_week", False)),
    )
    try:
        db.session.add(log)
        db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.exception("Could not save legacy weekly log")
        return jsonify({"error": "Could not save weekly record."}), 500
    return jsonify({"message": "Weekly record saved.", "log": log.to_dict()}), 201


@app.route("/api/weekly-logs/<int:log_id>", methods=["DELETE"])
@login_required
def api_weekly_log_detail(log_id):
    log = WeeklyLog.query.filter_by(id=log_id, user_id=session["user_id"]).first()
    if not log:
        return jsonify({"error": "Weekly record not found."}), 404
    db.session.delete(log)
    db.session.commit()
    return jsonify({"message": "Weekly record deleted."}), 200


@app.route("/api/bills", methods=["GET", "POST"])
@login_required
def api_bills():
    """List and create electricity bill records owned by the current user."""
    user_id = session["user_id"]
    if request.method == "GET":
        bills = BillRecord.query.filter_by(user_id=user_id).order_by(BillRecord.period_end).all()
        return jsonify({"bills": [bill.to_dict() for bill in bills]}), 200

    data = request.get_json(silent=True) or {}
    try:
        start_text = data.get("period_start")
        end_text = data.get("period_end")
        start = date.fromisoformat(start_text) if start_text else None
        end = date.fromisoformat(end_text) if end_text else None
        if start and end and end < start:
            raise ValueError("The end date must not be before the start date.")
        def optional_nonnegative(key):
            raw = data.get(key)
            if raw in (None, ""):
                return None
            value = float(raw)
            if value < 0:
                raise ValueError(f"{key} cannot be negative.")
            return value
        actual_kwh = optional_nonnegative("actual_kwh")
        actual_cost = optional_nonnegative("actual_cost")
        top_up = optional_nonnegative("top_up")
        if all(value in (None, 0) for value in (actual_kwh, actual_cost, top_up)):
            raise ValueError("Enter kWh usage, an amount paid or a prepaid top-up.")
    except (TypeError, ValueError) as error:
        return jsonify({"error": str(error) or "Please provide valid bill information."}), 400

    bill = BillRecord(
        user_id=user_id, period_start=start, period_end=end,
        actual_kwh=actual_kwh, actual_cost=actual_cost, top_up=top_up,
        notes=str(data.get("notes") or "")[:1000] or None,
    )
    try:
        db.session.add(bill)
        db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.exception("Could not save bill")
        return jsonify({"error": "Could not save bill."}), 500
    return jsonify({"message": "Bill saved successfully.", "bill": bill.to_dict()}), 201


@app.route("/api/bills/<int:bill_id>", methods=["DELETE"])
@login_required
def api_bill_detail(bill_id):
    bill = BillRecord.query.filter_by(id=bill_id, user_id=session["user_id"]).first()
    if not bill:
        return jsonify({"error": "Bill not found."}), 404
    db.session.delete(bill)
    db.session.commit()
    return jsonify({"message": "Bill deleted successfully."}), 200


# --- Appliances (FR4, FR5) ---------------------------------------------

@app.route("/api/appliances", methods=["GET", "POST"])
@login_required
def api_appliances():
    user_id = session["user_id"]

    if request.method == "POST":
        appliance_data, err = parse_appliance_data(request.get_json() or {})
        if err:
            return jsonify({"error": err}), 400

        appliance = Appliance(
            user_id=user_id,
            name=appliance_data["name"],
            category=str((request.get_json(silent=True) or {}).get("category") or "Other")[:80],
            wattage=appliance_data["wattage"],
            hours_per_day=appliance_data["hours"],
            days_per_week=appliance_data["days"],
        )
        db.session.add(appliance)
        db.session.commit()

        household = get_or_create_household(user_id)
        return jsonify({
            "message": f"Saved {appliance.name}!",
            "appliance": appliance.to_dict(tariff_rate=household.tariff_rate),
        }), 201

    household = get_or_create_household(user_id)
    appliances = Appliance.query.filter_by(user_id=user_id).all()
    return jsonify({
        "appliances": [a.to_dict(tariff_rate=household.tariff_rate) for a in appliances]
    }), 200


@app.route("/api/appliances/<int:appliance_id>", methods=["PUT", "DELETE"])
@login_required
def api_appliance_detail(appliance_id):
    user_id = session["user_id"]
    appliance = Appliance.query.filter_by(id=appliance_id, user_id=user_id).first()
    if not appliance:
        return jsonify({"error": "Appliance not found."}), 404

    if request.method == "DELETE":
        db.session.delete(appliance)
        db.session.commit()
        return jsonify({"message": "Appliance removed successfully."}), 200

    # PUT: update usage that's changed (FR5)
    appliance_data, err = parse_appliance_data(request.get_json() or {})
    if err:
        return jsonify({"error": err}), 400

    appliance.name = appliance_data["name"]
    appliance.category = str((request.get_json(silent=True) or {}).get("category") or appliance.category or "Other")[:80]
    appliance.wattage = appliance_data["wattage"]
    appliance.hours_per_day = appliance_data["hours"]
    appliance.days_per_week = appliance_data["days"]
    db.session.commit()

    household = get_or_create_household(user_id)
    return jsonify({
        "message": f"Updated {appliance.name} successfully!",
        "appliance": appliance.to_dict(tariff_rate=household.tariff_rate),
    }), 200


# --- Dashboard (FR8, FR10, FR11, FR14) ----------------------------------

@app.route("/api/dashboard", methods=["GET"])
@login_required
def api_dashboard():
    """Adds up all of a household's appliances against the CURRENT tariff:
    total usage/cost, the biggest consumers, basic tips, and weekly log
    history for a trend chart. This is the one place everything comes together."""
    user_id = session["user_id"]
    household = get_or_create_household(user_id)
    appliances = Appliance.query.filter_by(user_id=user_id).all()

    processed = [a.to_dict(tariff_rate=household.tariff_rate) for a in appliances]
    processed.sort(key=lambda item: item["monthly_kwh"], reverse=True)

    total_monthly_kwh = sum(item["monthly_kwh"] for item in processed)
    top_consumers = processed[:3]
    weekly_logs = WeeklyLog.query.filter_by(user_id=user_id).order_by(WeeklyLog.week_number).all()

    # Optional: /api/dashboard?municipality=City of Tshwane (add &three_phase=true
    # where it applies) prices the total with that Gauteng tariff. Without it the
    # household's saved flat tariff_rate is used, exactly as before.
    total_monthly_cost = round(total_monthly_kwh * household.tariff_rate, 2)
    tariff_breakdown = None
    municipality = (request.args.get("municipality") or "").strip()
    if municipality:
        try:
            tariff_breakdown = calculate_tariff_cost(
                total_monthly_kwh,
                municipality,
                request.args.get("three_phase", "").lower() == "true",
            )
        except ValueError as error:
            return jsonify({"error": str(error)}), 400
        total_monthly_cost = tariff_breakdown["total_cost"]

    return jsonify({
        "household": household.to_dict(),
        "appliances": processed,
        "total_monthly_kwh": round(total_monthly_kwh, 2),
        "total_monthly_cost": total_monthly_cost,
        "tariff_breakdown": tariff_breakdown,
        "top_consumers": top_consumers,
        "recommendations": generate_recommendations(top_consumers),
        "weekly_logs": [log.to_dict() for log in weekly_logs],
    }), 200


# --- Admin dashboard ------------------------------------------------------
# Admin-only view of who has signed up: usernames, emails and the total count.
# Passwords, ids, households and appliances are deliberately never included.

@app.route("/api/admin/dashboard", methods=["GET"])
@admin_required
def api_admin_dashboard():
    """Return admin overview counts, municipality totals and user accounts."""

    users = User.query.order_by(User.created_at.desc()).all()

    municipality_rows = (
        db.session.query(
            Household.municipality,
            db.func.count(Household.id)
        )
        .group_by(Household.municipality)
        .order_by(db.func.count(Household.id).desc())
        .all()
    )

    municipalities = []

    for municipality, count in municipality_rows:
        municipalities.append({
            "municipality": municipality or "Not specified",
            "households": count
        })

    user_data = []

    for user in users:
        household = user.household

        user_data.append({
            "id": user.id,
            "username": user.username,
            "email": user.email,
            "created_at": (
                user.created_at.isoformat()
                if user.created_at else None
            ),
            "municipality": (
                household.municipality
                if household and household.municipality
                else "Not specified"
            )
        })

    return jsonify({
        "counts": {
            "total_users": User.query.count(),
            "total_households": Household.query.count(),
            "total_appliances": Appliance.query.count(),
            "total_bills": BillRecord.query.count()
        },
        "municipalities": municipalities,
        "users": user_data
    }), 200


# --- Personal household ML forecast ------------------------------------
@app.route("/api/ml/personal-forecast", methods=["POST"])
@login_required
def api_ml_personal_forecast():
    """Predict this signed-in user's next-month kWh from their own bill history.

    Only real kWh readings are accepted; cost-only bills and weekly appliance
    estimates are not treated as actual meter readings. Records are loaded from
    the authenticated user's BillRecord rows in SQLite.
    """
    # Read verified bill records from SQLite. Never accept another user's
    # bill history from a browser-supplied request body.
    bills = BillRecord.query.filter_by(user_id=session["user_id"]).all()
    observations = []
    for bill in bills:
        if bill.actual_kwh is None or bill.actual_kwh <= 0 or bill.period_end is None:
            continue
        observations.append((bill.period_end, float(bill.actual_kwh)))

    # A single bill is not enough to learn a trend; require three distinct periods.
    unique = {}
    for period_end, kwh in observations:
        unique[period_end] = kwh
    observations = sorted(unique.items())
    if len(observations) < 3:
        return jsonify({
            "success": True,
            "ready": False,
            "message": "Add at least 3 bills with actual kWh readings from different periods to create a personal forecast.",
            "readings_used": len(observations),
            "required_readings": 3,
        }), 200

    try:
        import numpy as np
        from sklearn.linear_model import LinearRegression
        # Monthly time index: sorted actual bills form the household's own series.
        x = np.arange(len(observations), dtype=float).reshape(-1, 1)
        y = np.array([item[1] for item in observations], dtype=float)
        model = LinearRegression().fit(x, y)
        prediction = max(0.0, float(model.predict(np.array([[len(observations)]], dtype=float))[0]))
        fitted = model.predict(x)
        mae = float(np.mean(np.abs(y - fitted)))
        last_period = observations[-1][0]
        from datetime import date
        next_month = (last_period.replace(day=1).replace(year=last_period.year + (last_period.month == 12), month=1 if last_period.month == 12 else last_period.month + 1)).isoformat()
        return jsonify({
            "success": True,
            "ready": True,
            "prediction_kwh": round(prediction, 1),
            "next_period_from": next_month,
            "readings_used": len(observations),
            "mae_kwh": round(mae, 1),
            "method": "Linear Regression",
            "message": "Forecast generated from this account's own bill kWh readings. This is an estimate, not a guarantee."
        })
    except Exception:
        app.logger.exception("Personal household forecast failed")
        return jsonify({"error": "The personal forecast could not be calculated. Check that scikit-learn and NumPy are installed."}), 500


# --- Public Stats SA ML API (FR9, FR13, FR15) ---------------------------
# These endpoints use public national/provincial statistics. They do not
# require login because the predictions do not use private household data.
# Training is intentionally NOT exposed as a public HTTP endpoint. Run
# `python calculations.py --train-ml` from the project folder when the data
# needs to be retrained. The saved models are then loaded for each prediction.


def ml_resources_error(error: Exception):
    """Return a safe, helpful response when data or trained models are missing."""
    # Log the technical detail for the developer, but don't expose file paths
    # or a Python traceback to the caller of the API.
    app.logger.warning("ML resource unavailable: %s", error)
    return jsonify({
        "success": False,
        "error": (
            "ML data or trained models are not available yet. Check that the "
            "Stats SA CSV files are in the project's data/ folder, then run "
            "`python calculations.py --train-ml` to train and save the models."
        ),
    }), 503


def ml_prediction_error(error: Exception):
    """Log an unexpected prediction problem and return a generic API error."""
    app.logger.exception("ML prediction failed", exc_info=error)
    return jsonify({
        "success": False,
        "error": "The model could not create this prediction. Please try again later.",
    }), 500


@app.route("/api/ml/geographies", methods=["GET"])
def api_ml_geographies():
    """List the geography names accepted by the regional ML endpoints."""
    try:
        # Read the canonical names from the supplied CSV instead of maintaining
        # a second hard-coded list that could become stale when data changes.
        data = load_distribution_data(DEFAULT_DATA_DIR)
        geographies = sorted(data["geography"].dropna().astype(str).unique().tolist())
        latest_observation = data["date"].max().strftime("%Y-%m")
        return jsonify({
            "success": True,
            "geographies": geographies,
            "latest_observation": latest_observation,
            "source": "Statistics South Africa, publication P4141",
        }), 200
    except (FileNotFoundError, PermissionError) as error:
        return ml_resources_error(error)
    except Exception as error:
        return ml_prediction_error(error)


@app.route("/api/ml/forecast", methods=["GET"])
def api_ml_distribution_forecast():
    """Forecast next month's published electricity distribution for an area.

    Example: GET /api/ml/forecast?geography=Gauteng
    The response target is GWh, not an individual household's kWh.
    """
    geography = (request.args.get("geography") or "").strip()
    if not geography:
        return jsonify({
            "success": False,
            "error": "The geography query parameter is required.",
            "example": "/api/ml/forecast?geography=Gauteng",
        }), 400

    try:
        result = predict_distribution_next_month(geography=geography)
        return jsonify({"success": True, **result}), 200
    except (FileNotFoundError, PermissionError) as error:
        return ml_resources_error(error)
    except ValueError as error:
        # Invalid geography is a user input error. Other feature-preparation
        # ValueErrors are returned as a validation/unavailable response.
        if str(error).startswith("Unknown geography"):
            return jsonify({"success": False, "error": str(error)}), 400
        app.logger.warning("Could not prepare regional forecast: %s", error)
        return jsonify({
            "success": False,
            "error": "There is not enough valid history to create this forecast.",
        }), 422
    except Exception as error:
        return ml_prediction_error(error)


@app.route("/api/ml/production-forecast", methods=["GET"])
def api_ml_production_forecast():
    """Forecast the national ELEKIN11 production index for the next month."""
    try:
        result = predict_production_index_next_month()
        return jsonify({"success": True, **result}), 200
    except (FileNotFoundError, PermissionError) as error:
        return ml_resources_error(error)
    except ValueError as error:
        app.logger.warning("Could not prepare production-index forecast: %s", error)
        return jsonify({
            "success": False,
            "error": "There is not enough valid history to create the production forecast.",
        }), 422
    except Exception as error:
        return ml_prediction_error(error)


@app.route("/api/ml/high-demand", methods=["GET"])
def api_ml_high_demand():
    """Estimate the probability of higher-than-usual electricity distribution.

    This is not a load-shedding, power-shortage or outage prediction.
    Example: GET /api/ml/high-demand?geography=Gauteng
    """
    geography = (request.args.get("geography") or "").strip()
    if not geography:
        return jsonify({
            "success": False,
            "error": "The geography query parameter is required.",
            "example": "/api/ml/high-demand?geography=Gauteng",
        }), 400

    try:
        result = predict_high_demand_probability(geography=geography)
        return jsonify({"success": True, **result}), 200
    except (FileNotFoundError, PermissionError) as error:
        return ml_resources_error(error)
    except ValueError as error:
        if str(error).startswith("Unknown geography"):
            return jsonify({"success": False, "error": str(error)}), 400
        app.logger.warning("Could not prepare high-demand prediction: %s", error)
        return jsonify({
            "success": False,
            "error": "There is not enough valid history to create this classification.",
        }), 422
    except Exception as error:
        return ml_prediction_error(error)


@app.route("/api/ml/metrics", methods=["GET"])
def api_ml_metrics():
    """Return real evaluation metrics written by the training script."""
    metrics_path = Path(DEFAULT_MODEL_DIR) / "metrics.json"
    if not metrics_path.exists():
        return ml_resources_error(FileNotFoundError("models/metrics.json not found"))

    try:
        with metrics_path.open("r", encoding="utf-8") as metrics_file:
            report = json.load(metrics_file)
        return jsonify({"success": True, **report}), 200
    except (OSError, json.JSONDecodeError) as error:
        app.logger.exception("Could not read the saved ML metrics report")
        return jsonify({
            "success": False,
            "error": "The saved metrics report could not be read. Run ML training again.",
        }), 500


if __name__ == "__main__":
    app.run(debug=True, port=5000)