import os
from functools import wraps
from flask import Flask, request, jsonify, session, render_template, redirect, url_for
from flask_cors import CORS
from database import db, init_db, User, Household, Appliance, WeeklyLog

app = Flask(__name__)

# App Configuration
app.config.update(
    SECRET_KEY=os.environ.get("SECRET_KEY", "dev-capstone-secret-key-2026"),
    SQLALCHEMY_DATABASE_URI="sqlite:///household_energy.db",
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    SESSION_COOKIE_HTTPONLY=True,  # Mitigate XSS cookie tampering
    SESSION_COOKIE_SAMESITE="Lax"
)

CORS(app)
init_db(app)


# ----------------------------------------------------------------------
# Helpers & Decorators
# ----------------------------------------------------------------------

def login_required(f):
    """Restricts route access to logged-in users; returns JSON for API, redirects for browser."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            if request.is_json or request.path.startswith("/api/"):
                return jsonify({"error": "Unauthorized. Please log in first."}), 401
            return redirect(url_for("render_page", page="login"))
        return f(*args, **kwargs)
    return decorated


def parse_appliance_data(data):
    """Validates and extracts numerical appliance inputs in one place."""
    try:
        w = float(data.get("wattage", 0))
        h = float(data.get("hours_per_day", 0))
        d = float(data.get("days_per_week", 7))
        if w <= 0 or not (0 <= h <= 24) or not (0 <= d <= 7):
            return None, "Wattage must be > 0, hours 0-24, and days 0-7."
        return {"name": data.get("name", "Appliance").strip(), "wattage": w, "hours": h, "days": d}, None
    except (ValueError, TypeError):
        return None, "Wattage, hours, and days must be valid numbers."


def calculate_metrics(wattage, hours, days=7, tariff=2.50):
    """Calculates daily, weekly, and monthly usage alongside estimated cost."""
    daily_kwh = (wattage * hours) / 1000.0
    weekly_kwh = daily_kwh * days
    monthly_kwh_raw = (weekly_kwh / 7.0) * 30.0  # Standardized 30-day billing estimate
    return {
        "daily_kwh": round(daily_kwh, 3),
        "weekly_kwh": round(weekly_kwh, 3),
        "monthly_kwh": round(monthly_kwh_raw, 2),
        "monthly_cost": round(monthly_kwh_raw * tariff, 2),
        "_raw_monthly_kwh": monthly_kwh_raw  # Kept unrounded for accurate aggregate totals
    }


# ----------------------------------------------------------------------
# Error Handling & Dynamic Page Router
# ----------------------------------------------------------------------

@app.errorhandler(404)
@app.errorhandler(500)
def handle_errors(error):
    """Unified error handler returning JSON for APIs or custom HTML templates for pages."""
    code = getattr(error, "code", 500)
    if code == 500:
        db.session.rollback()
    if request.path.startswith("/api/"):
        return jsonify({"error": error.description if code == 404 else "Internal server error."}), code
    return render_template(f"{code}.html"), code


@app.route("/")
@app.route("/<page>")
def render_page(page="index"):
    """Single dynamic router serving template pages and enforcing auth on protected views."""
    protected = ["household", "appliances"]
    if page in protected and "user_id" not in session:
        return redirect(url_for("render_page", page="login"))
    try:
        return render_template(f"{page}.html")
    except Exception:
        return render_template("404.html"), 404


# ----------------------------------------------------------------------
# API Endpoints
# ----------------------------------------------------------------------

@app.route("/api/guest/calculate", methods=["POST"])
def api_guest_calculate():
    """Guest energy calculator endpoint for non-persisted estimates."""
    data = request.get_json() or {}
    try:
        tariff = float(data.get("tariff_rate", 2.50))
        if tariff < 0:
            raise ValueError
    except (ValueError, TypeError):
        return jsonify({"error": "Tariff rate must be a non-negative number."}), 400

    appliances_raw = data.get("appliances", [])
    if not appliances_raw:
        return jsonify({"error": "Please enter at least one appliance."}), 400

    processed, total_monthly_kwh_raw = [], 0.0

    for item in appliances_raw:
        app_data, err = parse_appliance_data(item)
        if err:
            return jsonify({"error": err}), 400

        metrics = calculate_metrics(app_data["wattage"], app_data["hours"], app_data["days"], tariff)
        total_monthly_kwh_raw += metrics["_raw_monthly_kwh"]

        processed.append({
            "name": app_data["name"],
            "wattage": app_data["wattage"],
            "hours_per_day": app_data["hours"],
            "days_per_week": app_data["days"],
            "daily_kwh": metrics["daily_kwh"],
            "weekly_kwh": metrics["weekly_kwh"],
            "monthly_kwh": metrics["monthly_kwh"],
            "monthly_cost": metrics["monthly_cost"]
        })

    # Sort high-consumption appliances first
    processed.sort(key=lambda x: x["monthly_kwh"], reverse=True)

    return jsonify({
        "success": True,
        "tariff_rate": tariff,
        "total_monthly_kwh": round(total_monthly_kwh_raw, 2),
        "total_monthly_cost": round(total_monthly_kwh_raw * tariff, 2),
        "top_consumers": processed[:3],
        "all_appliances": processed
    }), 200


@app.route("/api/auth/register", methods=["POST"])
def api_register():
    data = request.get_json() or {}
    username = data.get("username", "").strip()
    email = data.get("email", "").strip()
    password = data.get("password", "").strip()

    if not all([username, email, password]):
        return jsonify({"error": "Username, email, and password are required."}), 400

    if User.query.filter((User.username == username) | (User.email == email)).first():
        return jsonify({"error": "Username or email is already taken."}), 409

    try:
        user = User(username=username, email=email)
        user.set_password(password)
        db.session.add(user)
        db.session.flush()  # Obtain user ID without committing transaction yet

        db.session.add(Household(user_id=user.id, name=f"{username}'s Home", tariff_rate=2.50))
        db.session.commit()
        return jsonify({"message": "Registration successful! You can now log in."}), 201
    except Exception:
        db.session.rollback()
        return jsonify({"error": "Registration failed. Please try again."}), 500


@app.route("/api/auth/login", methods=["POST"])
def api_login():
    data = request.get_json() or {}
    user = User.query.filter_by(username=data.get("username", "").strip()).first()

    if user and user.check_password(data.get("password", "").strip()):
        session["user_id"], session["username"] = user.id, user.username
        return jsonify({"message": "Login successful!"}), 200

    # Generic error hides specific failure details for security
    return jsonify({"error": "Invalid username or password."}), 401


@app.route("/api/auth/logout", methods=["POST"])
def api_logout():
    session.clear()
    return jsonify({"message": "Logged out successfully."}), 200


@app.route("/api/household", methods=["GET", "POST"])
@login_required
def api_household():
    user_id = session["user_id"]
    household = Household.query.filter_by(user_id=user_id).first()

    # Create missing household record dynamically if missing
    if not household:
        household = Household(user_id=user_id, name="Main Residence", tariff_rate=2.50)
        db.session.add(household)
        db.session.commit()

    if request.method == "POST":
        data = request.get_json() or {}
        if "name" in data:
            household.name = data["name"].strip()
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
    data = request.get_json() or {}
    try:
        log = WeeklyLog(
            user_id=session["user_id"],
            week_number=int(data.get("week_number", 1)),
            is_unusual_week=bool(data.get("is_unusual_week", False))
        )
        db.session.add(log)
        db.session.commit()
        return jsonify({"message": f"Week {log.week_number} logged successfully!", "log": log.to_dict()}), 201
    except Exception:
        db.session.rollback()
        return jsonify({"error": "Failed to create weekly log."}), 500


@app.route("/api/appliances", methods=["GET", "POST"])
@login_required
def api_appliances():
    user_id = session["user_id"]

    if request.method == "POST":
        app_data, err = parse_appliance_data(request.get_json() or {})
        if err or not app_data["name"]:
            return jsonify({"error": err or "Appliance name is required."}), 400

        household = Household.query.filter_by(user_id=user_id).first()
        tariff = household.tariff_rate if household else 2.50
        metrics = calculate_metrics(app_data["wattage"], app_data["hours"], app_data["days"], tariff)

        appliance = Appliance(
            user_id=user_id,
            name=app_data["name"],
            wattage=app_data["wattage"],
            hours_per_day=app_data["hours"],
            days_per_week=app_data["days"],
            monthly_kwh=metrics["monthly_kwh"],
            monthly_cost=metrics["monthly_cost"]
        )
        db.session.add(appliance)
        db.session.commit()
        return jsonify({"message": f"Saved {app_data['name']}!", "appliance": appliance.to_dict()}), 201

    appliances = Appliance.query.filter_by(user_id=user_id).all()
    return jsonify({"appliances": [a.to_dict() for a in appliances]}), 200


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

    # PUT branch (Update)
    app_data, err = parse_appliance_data(request.get_json() or {})
    if err or not app_data["name"]:
        return jsonify({"error": err or "Appliance name cannot be empty."}), 400

    household = Household.query.filter_by(user_id=user_id).first()
    tariff = household.tariff_rate if household else 2.50
    metrics = calculate_metrics(app_data["wattage"], app_data["hours"], app_data["days"], tariff)

    appliance.name = app_data["name"]
    appliance.wattage = app_data["wattage"]
    appliance.hours_per_day = app_data["hours"]
    appliance.days_per_week = app_data["days"]
    appliance.monthly_kwh = metrics["monthly_kwh"]
    appliance.monthly_cost = metrics["monthly_cost"]

    db.session.commit()
    return jsonify({"message": f"Updated {appliance.name} successfully!", "appliance": appliance.to_dict()}), 200


if __name__ == "__main__":
    app.run(debug=True, port=5000)