"""
app.py
------
Flask backend for the Household Electricity Consumption & Cost
Prediction System.

This file = routes + auth + error handling ("plumbing"). It calls out
to two other files rather than doing everything itself:
  - database.py    -> the SQLite tables (User, Household, Appliance, WeeklyLog)
  - calculations.py -> the actual electricity maths

Covers FR1-FR8, FR10, FR11, FR14. Does NOT cover FR9/FR13/FR15
(the machine learning prediction) - see the note at the bottom.
"""

import os
from functools import wraps

from flask import Flask, request, jsonify, session, render_template, redirect, url_for
from flask_cors import CORS
from jinja2 import TemplateNotFound

from database import db, init_db, User, Household, Appliance, WeeklyLog
from calculations import (
    parse_appliance_data,
    calculate_metrics,
    generate_recommendations,
    DEFAULT_TARIFF_RATE,
)

app = Flask(__name__)

# --- Config -------------------------------------------------------
app.config.update(
    SECRET_KEY=os.environ.get("SECRET_KEY", "dev-capstone-secret-key-2026"),
    SQLALCHEMY_DATABASE_URI="sqlite:///household_energy.db",
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    SESSION_COOKIE_HTTPONLY=True,   # JS can't read the session cookie (helps against XSS)
    SESSION_COOKIE_SAMESITE="Lax",  # fine as long as Flask serves the front end itself
)

if app.config["SECRET_KEY"] == "dev-capstone-secret-key-2026":
    app.logger.warning("Using the default SECRET_KEY - set a real one before deploying.")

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


# --- Errors & page routing ------------------------------------------

@app.errorhandler(404)
@app.errorhandler(500)
def handle_errors(error):
    """One handler for both codes: API calls get clean JSON, browser
    visits get a proper error page. 500s get logged and rolled back."""
    code = getattr(error, "code", 500)
    if code == 500:
        db.session.rollback()
        app.logger.exception("Unhandled server error")

    if request.path.startswith("/api/"):
        return jsonify({"error": error.description if code == 404 else "Internal server error."}), code
    return render_template(f"{code}.html"), code


@app.route("/")
@app.route("/<page>")
def render_page(page="index"):
    """Serves templates/<page>.html for any page name. `household` and
    `appliances` require login first."""
    protected_pages = ["household", "appliances"]
    if page in protected_pages and "user_id" not in session:
        return redirect(url_for("render_page", page="login"))

    try:
        return render_template(f"{page}.html")
    except TemplateNotFound:
        # Only catch a MISSING template as 404 - a real template bug
        # should surface as a loud 500, not look like "page not found".
        return render_template("404.html"), 404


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

    return jsonify({
        "success": True,
        "tariff_rate": tariff,
        "total_monthly_kwh": round(total_monthly_kwh, 2),
        "total_monthly_cost": round(total_monthly_kwh * tariff, 2),
        "top_consumers": top_consumers,
        "all_appliances": processed,
        "recommendations": generate_recommendations(top_consumers),  # FR11, simple version
    }), 200


# --- Accounts (FR2) --------------------------------------------------

@app.route("/api/auth/register", methods=["POST"])
def api_register():
    data = request.get_json() or {}
    username = (data.get("username") or "").strip()
    email = (data.get("email") or "").strip()
    password = (data.get("password") or "").strip()

    if not all([username, email, password]):
        return jsonify({"error": "Username, email, and password are required."}), 400
    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters."}), 400

    # ilike() = case-insensitive, so "Bob" can't duplicate an existing "bob".
    existing = User.query.filter(
        (User.username.ilike(username)) | (User.email.ilike(email))
    ).first()
    if existing:
        return jsonify({"error": "Username or email is already taken."}), 409

    try:
        user = User(username=username, email=email)
        user.set_password(password)
        db.session.add(user)
        db.session.flush()  # gives us user.id before commit, so we can use it below

        db.session.add(Household(user_id=user.id, name=f"{username}'s Home", tariff_rate=DEFAULT_TARIFF_RATE))
        db.session.commit()
        return jsonify({"message": "Registration successful! You can now log in."}), 201
    except Exception:
        db.session.rollback()
        app.logger.exception("Registration failed")  # log the real error, keep the reply generic
        return jsonify({"error": "Registration failed. Please try again."}), 500


@app.route("/api/auth/login", methods=["POST"])
def api_login():
    data = request.get_json() or {}
    username = (data.get("username") or "").strip()
    password = (data.get("password") or "").strip()

    user = User.query.filter_by(username=username).first()

    # Same error message either way - don't give away which usernames exist.
    if user and user.check_password(password):
        session["user_id"], session["username"] = user.id, user.username
        return jsonify({"message": "Login successful!"}), 200

    return jsonify({"error": "Invalid username or password."}), 401


@app.route("/api/auth/logout", methods=["POST"])
def api_logout():
    session.clear()
    return jsonify({"message": "Logged out successfully."}), 200


# --- Household (FR3) --------------------------------------------------

@app.route("/api/household", methods=["GET", "POST"])
@login_required
def api_household():
    household = get_or_create_household(session["user_id"])

    if request.method == "POST":
        data = request.get_json() or {}
        if "name" in data:
            household.name = (data["name"] or "").strip() or household.name
        if "tariff_rate" in data:
            try:
                tariff = float(data["tariff_rate"])
                if tariff < 0:
                    raise ValueError
                household.tariff_rate = tariff
            except (ValueError, TypeError):
                return jsonify({"error": "Tariff must be a non-negative number."}), 400

        db.session.commit()
        return jsonify({"message": "Household updated successfully!", "household": household.to_dict()}), 200

    return jsonify({"household": household.to_dict()}), 200


@app.route("/api/household/weekly-log", methods=["POST"])
@login_required
def api_weekly_log():
    """Saves one week's log, with an is_unusual_week flag (FR6) for
    holidays/guests etc, so those weeks can be excluded from training later (FR7)."""
    data = request.get_json() or {}
    try:
        week_number = int(data.get("week_number", 1))
    except (ValueError, TypeError):
        return jsonify({"error": "week_number must be a whole number."}), 400

    log = WeeklyLog(
        user_id=session["user_id"],
        week_number=week_number,
        is_unusual_week=bool(data.get("is_unusual_week", False)),
    )
    try:
        db.session.add(log)
        db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.exception("Failed to save weekly log")
        return jsonify({"error": "Failed to create weekly log."}), 500

    return jsonify({"message": f"Week {log.week_number} logged successfully!", "log": log.to_dict()}), 201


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

    return jsonify({
        "household": household.to_dict(),
        "appliances": processed,
        "total_monthly_kwh": round(total_monthly_kwh, 2),
        "total_monthly_cost": round(total_monthly_kwh * household.tariff_rate, 2),
        "top_consumers": top_consumers,
        "recommendations": generate_recommendations(top_consumers),
        "weekly_logs": [log.to_dict() for log in weekly_logs],
    }), 200


# --- Not built yet, on purpose (FR9, FR13, FR15) ------------------------
# Predicting next month's usage needs a trained regression model, which
# doesn't exist yet. Planned routes, for whenever it's ready:
#   GET  /api/predict            -> predicted usage/cost
#   POST /api/predict/retrain    -> retrain on new data
#   GET  /api/predict/accuracy   -> report Mean Absolute Error
# All three will skip weeks flagged unusual (FR7) - that's why
# WeeklyLog.is_unusual_week is already being recorded today.


if __name__ == "__main__":
    app.run(debug=True, port=5000)