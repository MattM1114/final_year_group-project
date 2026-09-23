-- ============================================================
-- Household Electricity Consumption Estimation & Cost Prediction
-- SQLite schema — derived from Phase 2 DRD (section 2.7)
-- ============================================================

PRAGMA foreign_keys = ON;

-- ------------------------------------------------------------
-- USER
-- ------------------------------------------------------------
CREATE TABLE User (
    user_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name       TEXT NOT NULL,
    email           TEXT NOT NULL UNIQUE,
    password_hash   TEXT NOT NULL,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ------------------------------------------------------------
-- TARIFF
-- ------------------------------------------------------------
CREATE TABLE Tariff (
    tariff_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    provider        TEXT NOT NULL,          -- e.g. 'Eskom', 'City of Cape Town'
    tariff_name     TEXT NOT NULL,          -- e.g. 'Domestic', 'Lifeline'
    rate_per_kwh    REAL NOT NULL,
    fixed_charge    REAL DEFAULT 0,
    effective_from  TEXT NOT NULL,          -- ISO date
    effective_to    TEXT                    -- NULL = still active
);

-- ------------------------------------------------------------
-- HOUSEHOLD
-- ------------------------------------------------------------
CREATE TABLE Household (
    household_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL,
    tariff_id       INTEGER,
    name            TEXT NOT NULL,
    billing_type    TEXT NOT NULL CHECK (billing_type IN ('prepaid', 'billed')),
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (user_id)   REFERENCES User(user_id)     ON DELETE CASCADE,
    FOREIGN KEY (tariff_id) REFERENCES Tariff(tariff_id)  ON DELETE SET NULL
);

-- ------------------------------------------------------------
-- APPLIANCE
-- ------------------------------------------------------------
CREATE TABLE Appliance (
    appliance_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    household_id    INTEGER NOT NULL,
    name            TEXT NOT NULL,
    wattage         REAL NOT NULL CHECK (wattage > 0),
    quantity        INTEGER NOT NULL DEFAULT 1 CHECK (quantity > 0),
    is_custom       INTEGER NOT NULL DEFAULT 0,   -- 0 = from reference list, 1 = user-added
    FOREIGN KEY (household_id) REFERENCES Household(household_id) ON DELETE CASCADE
);

-- ------------------------------------------------------------
-- USAGE_RECORD  (weekly questionnaire entries)
-- ------------------------------------------------------------
CREATE TABLE UsageRecord (
    usage_id            INTEGER PRIMARY KEY AUTOINCREMENT,
    appliance_id        INTEGER NOT NULL,
    week_start          TEXT NOT NULL,          -- ISO date, Monday of the week
    hours_per_day       REAL NOT NULL CHECK (hours_per_day >= 0 AND hours_per_day <= 24),
    days_used            INTEGER NOT NULL CHECK (days_used >= 0 AND days_used <= 7),
    unusual_week         INTEGER NOT NULL DEFAULT 0,   -- 1 = flagged (holiday/visitors)
    include_in_training  INTEGER NOT NULL DEFAULT 1,   -- derived: 0 when unusual_week = 1
    FOREIGN KEY (appliance_id) REFERENCES Appliance(appliance_id) ON DELETE CASCADE
);

-- ------------------------------------------------------------
-- BILL_RECORD  (actual bill / prepaid top-up entered after billing cycle)
-- ------------------------------------------------------------
CREATE TABLE BillRecord (
    bill_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    household_id    INTEGER NOT NULL,
    period_start    TEXT NOT NULL,
    period_end      TEXT NOT NULL,
    actual_kwh      REAL,
    actual_cost     REAL,
    top_up_amount   REAL,                       -- for prepaid households
    FOREIGN KEY (household_id) REFERENCES Household(household_id) ON DELETE CASCADE
);

-- ------------------------------------------------------------
-- PREDICTION  (regression model output)
-- ------------------------------------------------------------
CREATE TABLE Prediction (
    prediction_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    household_id    INTEGER NOT NULL,
    target_period   TEXT NOT NULL,              -- e.g. '2026-11'
    predicted_kwh   REAL NOT NULL,
    predicted_cost  REAL NOT NULL,
    model_version   TEXT NOT NULL,
    mae             REAL,
    rmse            REAL,
    r2              REAL,
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (household_id) REFERENCES Household(household_id) ON DELETE CASCADE
);

-- ------------------------------------------------------------
-- RECOMMENDATION
-- ------------------------------------------------------------
CREATE TABLE Recommendation (
    recommendation_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    household_id        INTEGER NOT NULL,
    appliance_id         INTEGER,               -- NULL = general household advice
    message              TEXT NOT NULL,
    created_at           TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (household_id) REFERENCES Household(household_id) ON DELETE CASCADE,
    FOREIGN KEY (appliance_id) REFERENCES Appliance(appliance_id) ON DELETE SET NULL
);

-- ------------------------------------------------------------
-- Indexes on foreign keys (SQLite doesn't add these automatically)
-- ------------------------------------------------------------
CREATE INDEX idx_household_user        ON Household(user_id);
CREATE INDEX idx_household_tariff      ON Household(tariff_id);
CREATE INDEX idx_appliance_household   ON Appliance(household_id);
CREATE INDEX idx_usage_appliance       ON UsageRecord(appliance_id);
CREATE INDEX idx_usage_week            ON UsageRecord(week_start);
CREATE INDEX idx_bill_household        ON BillRecord(household_id);
CREATE INDEX idx_prediction_household  ON Prediction(household_id);
CREATE INDEX idx_recommendation_household ON Recommendation(household_id);
CREATE INDEX idx_recommendation_appliance ON Recommendation(appliance_id);
