-- database: :memory:
-- =====================================================================
-- EyeWatt: Household Electricity Consumption and Cost Prediction System
-- SQLite schema aligned with the SQLAlchemy models in database.py.
--
-- The Flask application uses SQLAlchemy db.create_all() at startup to
-- create missing tables. This file is the matching SQL reference and can
-- also create a fresh database manually.
--
-- IMPORTANT:
--   * These table names/columns intentionally match database.py.
--   * This script does not migrate an older database with different columns.
--     Back up any existing household_energy.db before changing its schema.
--   * Python-side defaults are set by SQLAlchemy when normal app inserts run.
-- =====================================================================

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------
-- USERS
-- Passwords are stored as secure hashes, never as plain text.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    id              INTEGER NOT NULL PRIMARY KEY,
    username        VARCHAR(80)  NOT NULL,
    email           VARCHAR(254) NOT NULL,
    password_hash   VARCHAR(255) NOT NULL,
    created_at      DATETIME     NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS ix_users_username ON users (username);
CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email ON users (email);

-- ---------------------------------------------------------------------
-- HOUSEHOLDS
-- The current application design supports one primary household per user.
-- The tariff is stored directly on the household, matching database.py.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS households (
    id              INTEGER NOT NULL PRIMARY KEY,
    user_id         INTEGER NOT NULL,
    name            VARCHAR(120) NOT NULL,
    tariff_rate     FLOAT NOT NULL,
    municipality    VARCHAR(120),
    budget          FLOAT,
    created_at      DATETIME NOT NULL,
    updated_at      DATETIME NOT NULL,

    CONSTRAINT check_household_tariff_nonnegative
        CHECK (tariff_rate >= 0),
    CONSTRAINT check_household_budget_nonnegative
        CHECK (budget IS NULL OR budget >= 0),
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX IF NOT EXISTS ix_households_user_id
    ON households (user_id);

-- ---------------------------------------------------------------------
-- APPLIANCES
-- Appliance ownership is linked to the user, matching the API queries.
-- Usage is based on wattage, hours per day and days per week.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS appliances (
    id              INTEGER NOT NULL PRIMARY KEY,
    user_id         INTEGER NOT NULL,
    name            VARCHAR(120) NOT NULL,
    wattage         FLOAT NOT NULL,
    hours_per_day   FLOAT NOT NULL,
    days_per_week   FLOAT NOT NULL,
    created_at      DATETIME NOT NULL,
    updated_at      DATETIME NOT NULL,

    CONSTRAINT check_appliance_wattage_nonnegative
        CHECK (wattage >= 0),
    CONSTRAINT check_appliance_hours_0_to_24
        CHECK (hours_per_day >= 0 AND hours_per_day <= 24),
    CONSTRAINT check_appliance_days_0_to_7
        CHECK (days_per_week >= 0 AND days_per_week <= 7),
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_appliances_user_id ON appliances (user_id);

-- ---------------------------------------------------------------------
-- WEEKLY LOGS
-- is_unusual_week allows unusual weeks (such as visitors or holidays) to
-- be identified and excluded from household ML training when appropriate.
-- total_kwh is optional: an estimated value must not be mislabelled as an
-- actual meter reading.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS weekly_logs (
    id                  INTEGER NOT NULL PRIMARY KEY,
    user_id             INTEGER NOT NULL,
    week_number         INTEGER NOT NULL,
    week_year           INTEGER NOT NULL,
    week_start_date     DATE,
    total_kwh           FLOAT,
    is_unusual_week     BOOLEAN NOT NULL,
    notes               TEXT,
    created_at          DATETIME NOT NULL,

    CONSTRAINT check_week_number_1_to_53
        CHECK (week_number >= 1 AND week_number <= 53),
    CONSTRAINT check_weekly_kwh_nonnegative
        CHECK (total_kwh IS NULL OR total_kwh >= 0),
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_weekly_logs_user_id ON weekly_logs (user_id);

-- ---------------------------------------------------------------------
-- BILL RECORDS
-- Actual kWh should come from the real bill/meter data if used as a
-- supervised ML target. Costs and prepaid top-ups are stored separately.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS bill_records (
    id              INTEGER NOT NULL PRIMARY KEY,
    user_id         INTEGER NOT NULL,
    period_start    DATE,
    period_end      DATE,
    actual_kwh      FLOAT,
    actual_cost     FLOAT,
    top_up          FLOAT,
    notes           TEXT,
    created_at      DATETIME NOT NULL,

    CONSTRAINT check_bill_kwh_nonnegative
        CHECK (actual_kwh IS NULL OR actual_kwh >= 0),
    CONSTRAINT check_bill_cost_nonnegative
        CHECK (actual_cost IS NULL OR actual_cost >= 0),
    CONSTRAINT check_bill_topup_nonnegative
        CHECK (top_up IS NULL OR top_up >= 0),
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_bill_records_user_id ON bill_records (user_id);

-- -----------------------
----------------------------------------------
-- PREDICTION RECORDS
-- Supports public electricity forecasts as well as future user-specific
-- forecasts. user_id is nullable because public forecasts do not belong
-- to a particular account.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS prediction_records (
    id                  INTEGER NOT NULL PRIMARY KEY,
    user_id             INTEGER,
    prediction_type     VARCHAR(60)  NOT NULL,
    geography           VARCHAR(100),
    target_period       DATE,
    predicted_value     FLOAT,
    unit                VARCHAR(40),
    model_version       VARCHAR(100),
    details_json        JSON,
    created_at          DATETIME NOT NULL,

    CONSTRAINT check_prediction_value_nonnegative
        CHECK (predicted_value IS NULL OR predicted_value >= 0),
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_prediction_records_user_id
    ON prediction_records (user_id);
