"""
database.py
-----------
SQLite database setup and SQLAlchemy models for the EyeWatt project.

This file defines the data that the Flask application stores:
- User: account information and password hash.
- Household: a user's home, tariff, budget and municipality.
- Appliance: an appliance and its estimated usage.
- WeeklyLog: weekly observations and unusual-week flags.
- BillRecord: actual billing history, ready for later household forecasting.
- PredictionRecord: saved prediction metadata and results.
- AuthCode: one-time email codes for two-factor login and email verification.

Important:
- Passwords are never stored as plain text.
- This module does not contain Flask routes. app.py handles HTTP requests.
- db.create_all() creates missing tables, but it does not migrate existing
  tables when their columns change. Back up any existing database first.
"""

from datetime import date, datetime

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import CheckConstraint, event
from werkzeug.security import check_password_hash, generate_password_hash


# app.py imports this object and uses it for all database queries.
# init_db(app) connects the object to the Flask application.
db = SQLAlchemy()


def _current_iso_year():
    """Return the current ISO calendar year for a newly created weekly log."""
    return date.today().isocalendar().year


class User(db.Model):
    """An account that owns a household, appliances and usage history."""

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    email = db.Column(db.String(254), unique=True, nullable=False, index=True)

    # Store a secure one-way hash, never the user's original password.
    password_hash = db.Column(db.String(255), nullable=False)

    # False until the owner proves they can read this inbox by typing the
    # one-time code we email them. A successful two-factor login also sets it.
    email_verified = db.Column(db.Boolean, nullable=False, default=False)

    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    # One user has one primary household in the current application design.
    household = db.relationship(
        "Household",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
    )
    appliances = db.relationship(
        "Appliance",
        back_populates="user",
        cascade="all, delete-orphan",
        order_by="Appliance.id",
    )
    weekly_logs = db.relationship(
        "WeeklyLog",
        back_populates="user",
        cascade="all, delete-orphan",
        order_by="WeeklyLog.week_number",
    )
    bills = db.relationship(
        "BillRecord",
        back_populates="user",
        cascade="all, delete-orphan",
        order_by="BillRecord.period_end",
    )
    predictions = db.relationship(
        "PredictionRecord",
        back_populates="user",
        cascade="all, delete-orphan",
        order_by="PredictionRecord.created_at",
    )
    auth_codes = db.relationship(
        "AuthCode",
        back_populates="user",
        cascade="all, delete-orphan",
    )

    def set_password(self, password):
        """Hash and save a password supplied during registration."""
        if not isinstance(password, str) or not password:
            raise ValueError("Password must be a non-empty string.")

        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        """Check a login password against the saved secure hash."""
        if not isinstance(password, str) or not self.password_hash:
            return False

        return check_password_hash(self.password_hash, password)

    def to_dict(self):
        """Return account fields that are safe to send to the frontend."""
        return {
            "id": self.id,
            "username": self.username,
            "email": self.email,
            "email_verified": bool(self.email_verified),
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class Household(db.Model):
    """Household preferences used for estimates and cost calculations."""

    __tablename__ = "households"
    __table_args__ = (
        CheckConstraint("tariff_rate >= 0", name="check_household_tariff_nonnegative"),
        CheckConstraint(
            "budget IS NULL OR budget >= 0",
            name="check_household_budget_nonnegative",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)

    # unique=True enforces one primary household per user in the current design.
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    name = db.Column(db.String(120), nullable=False, default="Main Residence")
    tariff_rate = db.Column(db.Float, nullable=False, default=3.00)

    # These fields preserve common frontend household preferences.
    municipality = db.Column(db.String(120), nullable=True)
    budget = db.Column(db.Float, nullable=True)
    occupants = db.Column(db.Integer, nullable=True, default=3)
    property_type = db.Column(db.String(60), nullable=True, default="House")
    rooms = db.Column(db.Integer, nullable=True, default=4)
    electricity_type = db.Column(db.String(60), nullable=True, default="Prepaid")

    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )

    user = db.relationship("User", back_populates="household")

    def to_dict(self):
        """Convert the household to JSON-friendly values for the API."""
        return {
            "id": self.id,
            "user_id": self.user_id,
            "name": self.name,
            "tariff_rate": round(float(self.tariff_rate or 0), 4),
            "municipality": self.municipality,
            "budget": (
                round(float(self.budget), 2) if self.budget is not None else None
            ),
            "occupants": self.occupants,
            "property_type": self.property_type,
            "rooms": self.rooms,
            "electricity_type": self.electricity_type,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class Appliance(db.Model):
    """One appliance and the user's typical weekly usage for it."""

    __tablename__ = "appliances"
    __table_args__ = (
        CheckConstraint("wattage >= 0", name="check_appliance_wattage_nonnegative"),
        CheckConstraint(
            "hours_per_day >= 0 AND hours_per_day <= 24",
            name="check_appliance_hours_0_to_24",
        ),
        CheckConstraint(
            "days_per_week >= 0 AND days_per_week <= 7",
            name="check_appliance_days_0_to_7",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name = db.Column(db.String(120), nullable=False)
    category = db.Column(db.String(80), nullable=True, default="Other")
    wattage = db.Column(db.Float, nullable=False)
    hours_per_day = db.Column(db.Float, nullable=False)
    days_per_week = db.Column(db.Float, nullable=False)

    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )

    user = db.relationship("User", back_populates="appliances")

    def to_dict(self, tariff_rate=3.00):
        """
        Return appliance details plus the calculated usage/cost metrics.

        calculate_metrics() is imported inside the method to avoid a circular
        import: app.py imports both database.py and calculations.py.
        """
        # Keep the calculation in one place so the API and this model use
        # exactly the same electricity formulas.
        from calculations import calculate_metrics

        metrics = calculate_metrics(
            self.wattage,
            self.hours_per_day,
            self.days_per_week,
            tariff_rate,
        )

        result = dict(metrics)
        result.update(
            {
                "id": self.id,
                "user_id": self.user_id,
                "name": self.name,
                "category": self.category or "Other",
                "wattage": float(self.wattage),
                "hours_per_day": float(self.hours_per_day),
                "days_per_week": float(self.days_per_week),
                "created_at": self.created_at.isoformat() if self.created_at else None,
                "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            }
        )
        return result


class WeeklyLog(db.Model):
    """
    A weekly household usage record.

    The current app.py route supplies week_number and is_unusual_week. Optional
    date and kWh fields are included so the project can later save measured
    weekly usage without needing to redesign this model again.
    """

    __tablename__ = "weekly_logs"
    __table_args__ = (
        CheckConstraint("week_number >= 1 AND week_number <= 53",
                        name="check_week_number_1_to_53"),
        CheckConstraint(
            "total_kwh IS NULL OR total_kwh >= 0",
            name="check_weekly_kwh_nonnegative",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    week_number = db.Column(db.Integer, nullable=False)
    week_year = db.Column(db.Integer, nullable=False, default=_current_iso_year)
    week_start_date = db.Column(db.Date, nullable=True)

    # Leave total_kwh empty if the record is only a log/flag and no measured
    # consumption has been provided. Do not treat an estimate as an actual
    # meter reading when training a household ML model.
    total_kwh = db.Column(db.Float, nullable=True)
    is_unusual_week = db.Column(db.Boolean, nullable=False, default=False)
    notes = db.Column(db.Text, nullable=True)

    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    user = db.relationship("User", back_populates="weekly_logs")

    def to_dict(self):
        """Return a weekly log with JSON-friendly dates and the unusual-week flag."""
        return {
            "id": self.id,
            "user_id": self.user_id,
            "week_number": self.week_number,
            "week_year": self.week_year,
            "week_start_date": (
                self.week_start_date.isoformat() if self.week_start_date else None
            ),
            "total_kwh": (
                round(float(self.total_kwh), 3) if self.total_kwh is not None else None
            ),
            "is_unusual_week": bool(self.is_unusual_week),
            # "unusual" is a small compatibility alias for older frontend code.
            "unusual": bool(self.is_unusual_week),
            "notes": self.notes,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class BillRecord(db.Model):
    """
    One electricity bill or prepaid purchase record for a user.

    These fields support the existing bill-history concept and, later, personal
    ML forecasting. A real actual_kwh reading should be used as a supervised
    target; cost-only records must not be treated as measured kWh.
    """

    __tablename__ = "bill_records"
    __table_args__ = (
        CheckConstraint(
            "actual_kwh IS NULL OR actual_kwh >= 0",
            name="check_bill_kwh_nonnegative",
        ),
        CheckConstraint(
            "actual_cost IS NULL OR actual_cost >= 0",
            name="check_bill_cost_nonnegative",
        ),
        CheckConstraint(
            "top_up IS NULL OR top_up >= 0",
            name="check_bill_topup_nonnegative",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    period_start = db.Column(db.Date, nullable=True)
    period_end = db.Column(db.Date, nullable=True)
    actual_kwh = db.Column(db.Float, nullable=True)
    actual_cost = db.Column(db.Float, nullable=True)
    top_up = db.Column(db.Float, nullable=True)
    notes = db.Column(db.Text, nullable=True)

    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    user = db.relationship("User", back_populates="bills")

    def to_dict(self):
        """Return a bill record without exposing unrelated user information."""
        return {
            "id": self.id,
            "user_id": self.user_id,
            "period_start": (
                self.period_start.isoformat() if self.period_start else None
            ),
            "period_end": self.period_end.isoformat() if self.period_end else None,
            "actual_kwh": (
                round(float(self.actual_kwh), 3)
                if self.actual_kwh is not None
                else None
            ),
            "actual_cost": (
                round(float(self.actual_cost), 2)
                if self.actual_cost is not None
                else None
            ),
            "top_up": (
                round(float(self.top_up), 2) if self.top_up is not None else None
            ),
            "notes": self.notes,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class PredictionRecord(db.Model):
    """Optional history table for recording predictions and their metadata."""

    __tablename__ = "prediction_records"
    __table_args__ = (
        CheckConstraint(
            "predicted_value IS NULL OR predicted_value >= 0",
            name="check_prediction_value_nonnegative",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)

    # A public dataset forecast may have no user. A household forecast should
    # reference its authenticated user.
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    prediction_type = db.Column(db.String(60), nullable=False)
    geography = db.Column(db.String(100), nullable=True)
    target_period = db.Column(db.Date, nullable=True)
    predicted_value = db.Column(db.Float, nullable=True)
    unit = db.Column(db.String(40), nullable=True)
    model_version = db.Column(db.String(100), nullable=True)

    # Name the attribute details_json rather than "metadata", which is reserved
    # by SQLAlchemy declarative models.
    details_json = db.Column(db.JSON, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    user = db.relationship("User", back_populates="predictions")

    def to_dict(self):
        """Return a saved prediction and its model metadata in API-friendly form."""
        return {
            "id": self.id,
            "user_id": self.user_id,
            "prediction_type": self.prediction_type,
            "geography": self.geography,
            "target_period": (
                self.target_period.isoformat() if self.target_period else None
            ),
            "predicted_value": (
                float(self.predicted_value)
                if self.predicted_value is not None
                else None
            ),
            "unit": self.unit,
            "model_version": self.model_version,
            "details": self.details_json or {},
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class AuthCode(db.Model):
    """
    A one-time code emailed to a user (two-factor login or email verification).

    Only an HMAC hash of the code is stored, never the code itself. A code is
    used up (consumed_at is set) as soon as it is entered correctly, expires
    after a few minutes, and is burned after too many wrong guesses.
    """

    __tablename__ = "auth_codes"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    purpose = db.Column(db.String(20), nullable=False)  # "login" or "register"
    code_hash = db.Column(db.String(64), nullable=False)
    attempts = db.Column(db.Integer, nullable=False, default=0)
    expires_at = db.Column(db.DateTime, nullable=False)
    consumed_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    user = db.relationship("User", back_populates="auth_codes")


def init_db(app):
    """
    Attach SQLAlchemy to the Flask app and create tables that do not exist yet.

    app.py must set SQLALCHEMY_DATABASE_URI before calling init_db(app).
    This function is safe for the normal one-time application startup.
    """
    db.init_app(app)

    with app.app_context():
        # SQLite does not enforce foreign-key relationships unless this PRAGMA
        # is enabled for each connection. Other database engines are unchanged.
        if db.engine.dialect.name == "sqlite":

            @event.listens_for(db.engine, "connect")
            def _enable_sqlite_foreign_keys(connection, _connection_record):
                cursor = connection.cursor()
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.close()

        # Create any missing tables, then apply safe additive SQLite migrations.
        # These ALTER TABLE statements only add columns; existing user records remain intact.
        db.create_all()
        if db.engine.dialect.name == "sqlite":
            from sqlalchemy import inspect

            inspector = inspect(db.engine)
            migrations = {
                "users": {
                    # Existing accounts start unverified; their next login code verifies them.
                    "email_verified": "BOOLEAN NOT NULL DEFAULT 0",
                },
                "households": {
                    "occupants": "INTEGER DEFAULT 3",
                    "property_type": "VARCHAR(60) DEFAULT 'House'",
                    "rooms": "INTEGER DEFAULT 4",
                    "electricity_type": "VARCHAR(60) DEFAULT 'Prepaid'",
                },
                "appliances": {
                    "category": "VARCHAR(80) DEFAULT 'Other'",
                },
            }
            with db.engine.begin() as connection:
                for table_name, columns in migrations.items():
                    if table_name not in inspector.get_table_names():
                        continue
                    existing = {column["name"] for column in inspector.get_columns(table_name)}
                    for column_name, column_type in columns.items():
                        if column_name not in existing:
                            connection.exec_driver_sql(
                                f'ALTER TABLE "{table_name}" ADD COLUMN "{column_name}" {column_type}'
                            )
