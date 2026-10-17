"""Calculations and supervised ML utilities for the EyeWatt project.

This module supports two related parts of EyeWatt:

1. Household calculations used by the existing Flask routes in app.py.
   These use appliance wattage and usage assumptions to estimate energy use
   and cost. They are rule-based calculations, not machine-learning outputs.

2. Supervised models trained from the supplied Statistics South Africa (Stats SA)
   monthly electricity datasets. These models forecast public electricity
   statistics; they do not directly predict one household's actual meter reading.

The ML models are only trained when `train_ml_models()` is called explicitly,
for example by running `python calculations.py --train-ml`. Starting Flask does
not train models or overwrite existing model files.

Required Python packages for the ML functions:
    pandas, numpy, scikit-learn, joblib

Expected project structure:
    project_folder/
        app.py
        calculations.py
        data/
            electricity_distribution_by_geography_monthly.csv
            south_africa_electricity_monthly.csv
            series_dictionary.csv
        models/                 # generated when training runs
"""

from __future__ import annotations

import argparse
import json
import math
import warnings
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Project paths and constants
# ---------------------------------------------------------------------------

# Resolve folders relative to this file instead of the terminal's working
# directory. This lets the project run when launched from VS Code or a shell.
PROJECT_ROOT = Path(__file__).resolve().parent
DEFAULT_DATA_DIR = PROJECT_ROOT / "archive"
DEFAULT_MODEL_DIR = PROJECT_ROOT / "models"

# ---------------------------------------------------------------------------
# Gauteng residential electricity tariffs
# ---------------------------------------------------------------------------
# Each tariff has:
#   structure     - a label for how the energy charge is built up
#   blocks        - (upper limit in kWh, rand per kWh) pairs. The limits are
#                   cumulative monthly kWh, so Johannesburg's (350, 3.34) and
#                   (500, 3.83) mean the first 350 kWh cost R3.34 and the next
#                   150 kWh (351-500) cost R3.83. None means "no upper limit".
#                   A flat-rate tariff is simply one block with no limit.
#   fixed_charge  - rand per month, payable whatever the usage
# The figures are entered exactly as supplied. The source table doesn't say
# whether they include VAT, so none has been added or taken off.
GAUTENG_TARIFFS: dict[str, dict[str, Any]] = {
    "City of Johannesburg": {
        "structure": "Inclining Block",
        "blocks": [(350, 3.34), (500, 3.83), (None, 4.37)],
        "fixed_charge": 241.50,  # R80.50 service + R161.00 capacity
    },
    "City of Ekurhuleni": {
        "structure": "Flat Rate",  # Tariff B Residential
        "blocks": [(None, 4.23)],
        "fixed_charge": 137.62,  # single-phase
        "fixed_charge_three_phase": 255.60,
    },
    "City of Tshwane": {
        "structure": "Inclining Block",
        "blocks": [(100, 3.24), (400, 3.79), (650, 4.13), (None, 4.46)],
        "fixed_charge": 163.88,  # single-phase prepaid supply
    },
    "Eskom Direct Supply": {
        "structure": "Flat / Low Block",  # Homelight 60A (Gauteng rural/pockets)
        "blocks": [(None, 3.44)],
        "fixed_charge": 0.00,  # varies with the supply connection type
    },
}

# The municipality the starter tariff below is taken from.
DEFAULT_MUNICIPALITY = "City of Johannesburg"

# This is the starter tariff used when a household has not configured its own:
# the first-block rate of the default municipality above. A real household's
# saved tariff should take priority over this default.
DEFAULT_TARIFF_RATE = GAUTENG_TARIFFS[DEFAULT_MUNICIPALITY]["blocks"][0][1]

# Average calendar month converted to weeks. Using an annual average is a little
# more accurate than assuming every month contains exactly four weeks.
AVERAGE_WEEKS_PER_MONTH = 365.2425 / 7 / 12

# The regional ML data is narrowed to one province and a recent window. The
# window is counted back from the latest published month in the data.
TARGET_GEOGRAPHY = "Gauteng"
DATA_WINDOW_MONTHS = 24

DISTRIBUTION_FILE = "electricity_distribution_by_geography_monthly.csv"
PRODUCTION_FILE = "south_africa_electricity_monthly.csv"
DISTRIBUTION_MODEL_FILE = "distribution_regressor.joblib"
PRODUCTION_MODEL_FILE = "production_index_regressor.joblib"
CLASSIFIER_MODEL_FILE = "high_demand_classifier.joblib"
METRICS_FILE = "metrics.json"

# These are the historical features shared by the time-series models. All lags
# and rolling averages are shifted so a row for a month never uses that month's
# target value to predict itself.
LAG_COLUMNS = ["lag_1", "lag_3", "lag_12", "rolling_mean_3", "rolling_mean_12"]
DISTRIBUTION_FEATURE_COLUMNS = [
    "geography",
    "month",
    "year",
    *LAG_COLUMNS,
]
PRODUCTION_FEATURE_COLUMNS = [
    "month",
    "year",
    *LAG_COLUMNS,
]
NUMERIC_TIME_FEATURES = ["month", "year", *LAG_COLUMNS]


# ---------------------------------------------------------------------------
# Household energy calculations (used by app.py)
# ---------------------------------------------------------------------------

def _as_number(value: Any, field_name: str) -> float:
    """Convert a supplied value to a finite number or raise a clear error."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field_name} must be a number.") from None

    # NaN and infinity can break totals and JSON output, so reject them early.
    if not math.isfinite(number):
        raise ValueError(f"{field_name} must be a finite number.")

    return number


def parse_appliance_data(data: dict[str, Any] | None) -> tuple[dict[str, Any] | None, str | None]:
    """Validate and normalise an appliance payload from a Flask request.

    The current frontend and older payloads may use slightly different names,
    so this function accepts `wattage` or `watts`, `hours` or `hours_per_day`,
    and `days` or `days_per_week`. The returned keys match app.py's expectations.

    Returns:
        (normalised_appliance, None) when valid, or (None, error_message).
    """
    if not isinstance(data, dict):
        return None, "Appliance data must be a JSON object."

    name = str(data.get("name") or "").strip()
    if not name:
        return None, "Appliance name is required."
    if len(name) > 100:
        return None, "Appliance name must be 100 characters or fewer."

    # Accept both the backend names and common frontend aliases.
    raw_wattage = data.get("wattage", data.get("watts"))
    raw_hours = data.get("hours", data.get("hours_per_day"))
    raw_days = data.get("days", data.get("days_per_week"))

    try:
        wattage = _as_number(raw_wattage, "Wattage")
        hours = _as_number(raw_hours, "Hours per day")
        days = _as_number(raw_days, "Days per week")
    except ValueError as error:
        return None, str(error)

    # Appliance power must be positive. Zero use is allowed, for example when
    # a user has added an appliance but has not started tracking its usage.
    if wattage <= 0:
        return None, "Wattage must be greater than zero."
    if not 0 <= hours <= 24:
        return None, "Hours per day must be between 0 and 24."
    if not 0 <= days <= 7:
        return None, "Days per week must be between 0 and 7."

    return {
        "name": name,
        "wattage": wattage,
        "hours": hours,
        "days": days,
    }, None


def calculate_metrics(
    wattage: float,
    hours: float,
    days: float,
    tariff_rate: float = DEFAULT_TARIFF_RATE,
) -> dict[str, float]:
    """Estimate daily, weekly, monthly and annual energy use and cost.

    Energy formula:
        kWh = (watts x hours used) / 1000

    This calculation assumes the appliance uses its listed wattage throughout
    the entered hours. It is an estimate, not a measured meter reading.

    Args:
        wattage: Appliance power rating in watts.
        hours: Hours used per day (0 to 24).
        days: Days used per week (0 to 7).
        tariff_rate: Price per kWh in the household's currency, normally rand.

    Returns:
        Rounded values suitable for inclusion in a JSON API response.
    """
    wattage = _as_number(wattage, "Wattage")
    hours = _as_number(hours, "Hours per day")
    days = _as_number(days, "Days per week")
    tariff_rate = _as_number(tariff_rate, "Tariff rate")

    if wattage <= 0:
        raise ValueError("Wattage must be greater than zero.")
    if not 0 <= hours <= 24:
        raise ValueError("Hours per day must be between 0 and 24.")
    if not 0 <= days <= 7:
        raise ValueError("Days per week must be between 0 and 7.")
    if tariff_rate < 0:
        raise ValueError("Tariff rate must be non-negative.")

    daily_kwh = wattage * hours / 1000
    weekly_kwh = daily_kwh * days
    monthly_kwh = weekly_kwh * AVERAGE_WEEKS_PER_MONTH
    annual_kwh = weekly_kwh * (365.2425 / 7)

    return {
        "daily_kwh": round(daily_kwh, 3),
        "weekly_kwh": round(weekly_kwh, 3),
        "monthly_kwh": round(monthly_kwh, 2),
        "annual_kwh": round(annual_kwh, 2),
        "weekly_cost": round(weekly_kwh * tariff_rate, 2),
        "monthly_cost": round(monthly_kwh * tariff_rate, 2),
        "annual_cost": round(annual_kwh * tariff_rate, 2),
    }


def calculate_tariff_cost(
    monthly_kwh: float,
    municipality: str,
    three_phase: bool = False,
) -> dict[str, Any]:
    """Work out one month's electricity bill under a Gauteng tariff.

    Block tariffs charge each slice of the month's kWh at that block's rate and
    then add the fixed monthly charge. For example, 400 kWh in Johannesburg is
    350 x R3.34 + 50 x R3.83 + R241.50 fixed = R1,602.00.

    Args:
        monthly_kwh: Total household use for the month.
        municipality: A key of GAUTENG_TARIFFS (matched ignoring capitals).
        three_phase: Only matters where a tariff lists a separate three-phase
            fixed charge (currently Ekurhuleni).

    Returns:
        The energy charge, fixed charge, total and blended rand-per-kWh rate,
        rounded for a JSON API response.
    """
    monthly_kwh = _as_number(monthly_kwh, "Monthly kWh")
    if monthly_kwh < 0:
        raise ValueError("Monthly kWh must be non-negative.")

    # Match the name loosely so "city of tshwane" works as well as the exact key.
    names = {name.lower(): name for name in GAUTENG_TARIFFS}
    name = names.get(str(municipality or "").strip().lower())
    if name is None:
        raise ValueError(
            f"Unknown municipality {municipality!r}. Choose one of: {', '.join(GAUTENG_TARIFFS)}."
        )
    tariff = GAUTENG_TARIFFS[name]

    # Walk up the blocks, charging only the kWh that fall inside each one.
    energy_cost = 0.0
    lower_limit = 0.0
    for upper_limit, rate in tariff["blocks"]:
        block_top = monthly_kwh if upper_limit is None else min(monthly_kwh, upper_limit)
        if block_top > lower_limit:
            energy_cost += (block_top - lower_limit) * rate
        if upper_limit is not None:
            lower_limit = upper_limit

    fixed_charge = tariff["fixed_charge"]
    if three_phase and "fixed_charge_three_phase" in tariff:
        fixed_charge = tariff["fixed_charge_three_phase"]

    total_cost = energy_cost + fixed_charge
    return {
        "municipality": name,
        "structure": tariff["structure"],
        "monthly_kwh": round(monthly_kwh, 2),
        "energy_cost": round(energy_cost, 2),
        "fixed_charge": round(fixed_charge, 2),
        "total_cost": round(total_cost, 2),
        # Blended price per kWh once the fixed charge is spread over the usage.
        "effective_rate": round(total_cost / monthly_kwh, 2) if monthly_kwh > 0 else None,
    }


def generate_recommendations(top_consumers: list[dict[str, Any]] | None) -> list[str]:
    """Create simple, explainable saving suggestions from the largest users.

    Recommendations are intentionally rule-based. They are not generated by
    the Stats SA forecasting models because national GWh statistics cannot
    tell us the exact behaviour of an individual household.
    """
    if not top_consumers:
        return ["Add an appliance and its typical usage to receive tailored tips."]

    recommendations: list[str] = []
    for appliance in top_consumers[:3]:
        name = str(appliance.get("name") or "This appliance").strip()
        monthly_kwh = appliance.get("monthly_kwh", 0)
        hours = appliance.get("hours_per_day", appliance.get("hours", 0))
        days = appliance.get("days_per_week", appliance.get("days", 0))
        wattage = appliance.get("wattage", appliance.get("watts", 0))

        try:
            monthly_kwh = max(0.0, float(monthly_kwh))
            hours = max(0.0, float(hours))
            days = max(0.0, float(days))
            wattage = max(0.0, float(wattage))
        except (TypeError, ValueError):
            # Malformed optional fields should not make the dashboard fail.
            recommendations.append(
                f"Review how often you use {name} and switch it off when it is not needed."
            )
            continue

        # Estimate the effect of trimming up to one hour of daily use. This is
        # an illustration based on the entered wattage, not a guaranteed saving.
        hours_reduced = min(hours, 1.0)
        possible_monthly_saving = (
            wattage * hours_reduced * days * AVERAGE_WEEKS_PER_MONTH / 1000
        )

        if hours > 0 and days > 0 and wattage > 0:
            recommendations.append(
                f"{name} is one of your larger estimated electricity users "
                f"({monthly_kwh:.1f} kWh/month). If practical, reducing its use "
                f"by {hours_reduced:g} hour(s) on each usage day could save about "
                f"{possible_monthly_saving:.1f} kWh per month."
            )
        else:
            recommendations.append(
                f"Check the usage settings for {name} and keep its hours and days "
                "up to date so the estimate remains useful."
            )

    return recommendations


# ---------------------------------------------------------------------------
# Data loading and validation for the Stats SA ML datasets
# ---------------------------------------------------------------------------

def _require_ml_dependencies() -> None:
    """Check for the optional data-science packages and explain how to install them."""
    try:
        import numpy  # noqa: F401
        import pandas  # noqa: F401
        import sklearn  # noqa: F401
        import joblib  # noqa: F401
    except ImportError as error:
        raise ImportError(
            "The ML functions need pandas, numpy, scikit-learn and joblib. "
            "Install them with: python -m pip install pandas numpy scikit-learn joblib"
        ) from error


def _check_monthly_continuity(data: Any, group_column: str | None = None) -> None:
    """Raise an error if a source series has duplicate or missing months."""
    import pandas as pd

    groups = data.groupby(group_column) if group_column else [("all observations", data)]
    problems: list[str] = []

    for group_name, group in groups:
        # Period values allow us to check month-by-month continuity regardless
        # of the number of days in each calendar month.
        periods = group["date"].dt.to_period("M").sort_values().reset_index(drop=True)
        if periods.duplicated().any():
            problems.append(f"{group_name}: duplicate month(s)")
            continue

        expected = pd.period_range(periods.min(), periods.max(), freq="M")
        actual = pd.PeriodIndex(periods)
        missing = expected.difference(actual)
        if len(missing):
            preview = ", ".join(str(item) for item in missing[:5])
            problems.append(f"{group_name}: missing month(s) {preview}")

    if problems:
        raise ValueError("Monthly continuity check failed: " + "; ".join(problems))


def load_distribution_data(data_dir: str | Path | None = None):
    """Load and validate monthly electricity distribution by geography.

    By default, expects the CSV under `data/` next to this file. A custom
    directory may be passed during development or testing.

    Only Gauteng's most recent 24 months are kept (see TARGET_GEOGRAPHY and
    DATA_WINDOW_MONTHS), so every model and forecast built from this loader
    works on that slice. The window is counted back from Gauteng's latest
    published month, not from today's date.
    """
    _require_ml_dependencies()
    import pandas as pd

    folder = Path(data_dir) if data_dir is not None else DEFAULT_DATA_DIR
    file_path = folder if folder.is_file() else folder / DISTRIBUTION_FILE
    if not file_path.exists():
        raise FileNotFoundError(
            f"Could not find {DISTRIBUTION_FILE} at {file_path}. "
            "Place the supplied Stats SA CSV in the project's data/ folder, "
            "or pass its folder to load_distribution_data()."
        )

    data = pd.read_csv(file_path)
    required = {"date", "geography", "value", "unit"}
    missing_columns = sorted(required - set(data.columns))
    if missing_columns:
        raise ValueError(
            f"Distribution dataset is missing required columns: {missing_columns}"
        )

    data["date"] = pd.to_datetime(data["date"], errors="coerce")
    data["value"] = pd.to_numeric(data["value"], errors="coerce")
    data["geography"] = data["geography"].astype("string").str.strip()
    invalid = data[["date", "geography", "value", "unit"]].isna().any(axis=1)
    if invalid.any():
        raise ValueError(
            f"Distribution dataset has {int(invalid.sum())} row(s) with missing or invalid required values. "
            "Inspect the source instead of filling in unreported observations."
        )

    # Narrow the data to Gauteng and its most recent 24 months, counted back from
    # Gauteng's latest published month. Doing it here means the checks below, the
    # features and every model all see the same slice.
    data = data.loc[data["geography"] == TARGET_GEOGRAPHY].copy()
    if data.empty:
        raise ValueError(f"No {TARGET_GEOGRAPHY} rows were found in the distribution dataset.")
    window_start = (data["date"].max().to_period("M") - (DATA_WINDOW_MONTHS - 1)).to_timestamp()
    data = data.loc[data["date"] >= window_start].copy()

    if (data["value"] < 0).any():
        raise ValueError("Distribution dataset contains negative electricity values.")

    # The target for this model must be the published monthly GWh distribution
    # statistic, not an index or another measure with different units.
    unexpected_units = sorted(set(data["unit"].astype(str)) - {"Gigawatt-hours"})
    if unexpected_units:
        raise ValueError(f"Unexpected distribution unit(s): {unexpected_units}")

    # The dataset uses one observation per geography and month. Fail loudly if
    # duplicated rows appear, rather than silently picking one of the values.
    duplicate_mask = data.duplicated(["date", "geography"], keep=False)
    if duplicate_mask.any():
        examples = data.loc[duplicate_mask, ["date", "geography"]].head(5)
        raise ValueError(
            "Duplicate date/geography observations were found. Examples: "
            + examples.to_dict(orient="records").__repr__()
        )

    data = data.sort_values(["geography", "date"]).reset_index(drop=True)
    _check_monthly_continuity(data, group_column="geography")

    # Derive calendar fields from the parsed date so the date remains the
    # authoritative source even if a supplied year/month field is inconsistent.
    data["year"] = data["date"].dt.year
    data["month"] = data["date"].dt.month
    return data


def load_production_index_data(data_dir: str | Path | None = None, series_code: str = "ELEKIN11"):
    """Load one national electricity production index series.

    ELEKIN11 is the non-seasonally-adjusted physical volume of electricity
    production index (base period 2019 = 100). It is an index, not GWh or kWh.
    """
    _require_ml_dependencies()
    import pandas as pd

    folder = Path(data_dir) if data_dir is not None else DEFAULT_DATA_DIR
    file_path = folder if folder.is_file() else folder / PRODUCTION_FILE
    if not file_path.exists():
        raise FileNotFoundError(
            f"Could not find {PRODUCTION_FILE} at {file_path}. "
            "Place the supplied Stats SA CSV in the project's data/ folder."
        )

    source = pd.read_csv(file_path)
    required = {"date", "series_code", "value", "unit", "base_period"}
    missing_columns = sorted(required - set(source.columns))
    if missing_columns:
        raise ValueError(f"Production dataset is missing required columns: {missing_columns}")

    # Filter first: the national data contains multiple statistical series, and
    # mixing different metrics into a single time series would be invalid.
    data = source.loc[source["series_code"] == series_code].copy()
    if data.empty:
        raise ValueError(f"Series code {series_code!r} was not found in the production dataset.")

    data["date"] = pd.to_datetime(data["date"], errors="coerce")
    data["value"] = pd.to_numeric(data["value"], errors="coerce")
    invalid = data[["date", "value"]].isna().any(axis=1)
    if invalid.any():
        raise ValueError(f"Production series {series_code} contains invalid dates or values.")
    if (data["value"] < 0).any():
        raise ValueError("Production index contains negative values.")

    units = set(data["unit"].astype(str))
    base_periods = set(data["base_period"].dropna().astype(str))
    if units != {"Index"} or base_periods != {"2019=100"}:
        raise ValueError(
            f"Series {series_code} did not match the expected Index (2019=100) definition. "
            f"Found units={sorted(units)} and base_periods={sorted(base_periods)}."
        )

    data = data.sort_values("date").reset_index(drop=True)
    _check_monthly_continuity(data)
    data["year"] = data["date"].dt.year
    data["month"] = data["date"].dt.month
    return data


# ---------------------------------------------------------------------------
# Historical feature engineering
# ---------------------------------------------------------------------------

def add_monthly_lag_features(data: Any, group_column: str | None = None):
    """Add past-value lags and past-only rolling means to a monthly dataset.

    `value` is the target column. If `group_column` is provided, lags restart
    for each group so, for example, Gauteng's history never leaks into Limpopo.
    The current row's target is not included in any rolling average.
    """
    _require_ml_dependencies()
    import pandas as pd

    if "date" not in data.columns or "value" not in data.columns:
        raise ValueError("Feature engineering requires 'date' and 'value' columns.")

    result = data.copy()
    sort_columns = [group_column, "date"] if group_column else ["date"]
    result = result.sort_values(sort_columns).reset_index(drop=True)
    result["date"] = pd.to_datetime(result["date"], errors="raise")
    result["year"] = result["date"].dt.year
    result["month"] = result["date"].dt.month

    # Create the earlier value features. Shift is essential: without it, the
    # model could accidentally use the answer it is meant to predict.
    if group_column:
        values = result.groupby(group_column, sort=False)["value"]
        for lag in (1, 3, 12):
            result[f"lag_{lag}"] = values.transform(lambda series, n=lag: series.shift(n))
        for window in (3, 12):
            result[f"rolling_mean_{window}"] = values.transform(
                lambda series, width=window: series.shift(1).rolling(width, min_periods=width).mean()
            )
    else:
        values = result["value"]
        for lag in (1, 3, 12):
            result[f"lag_{lag}"] = values.shift(lag)
        for window in (3, 12):
            result[f"rolling_mean_{window}"] = values.shift(1).rolling(
                window, min_periods=window
            ).mean()

    # Do not drop rows here. Training code removes incomplete historical rows,
    # while forecasting uses an added future row whose target is intentionally
    # blank but whose historical lag features are complete.
    return result


def prepare_distribution_features(data: Any):
    """Create historical features for the regional distribution model."""
    return add_monthly_lag_features(data, group_column="geography")


def prepare_production_features(data: Any):
    """Create historical features for the production index model."""
    return add_monthly_lag_features(data, group_column=None)


# ---------------------------------------------------------------------------
# Model construction, evaluation and training
# ---------------------------------------------------------------------------

def _make_regression_pipeline(model_name: str, feature_columns: list[str], categorical_columns: list[str]):
    """Build a reproducible preprocessing + regression pipeline."""
    _require_ml_dependencies()
    from sklearn.compose import ColumnTransformer
    from sklearn.ensemble import RandomForestRegressor
    from sklearn.linear_model import Ridge
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler

    numeric_columns = [column for column in feature_columns if column not in categorical_columns]
    transformers = []

    # Geography is text, so encode it into model-readable indicator columns.
    if categorical_columns:
        transformers.append((
            "geography",
            OneHotEncoder(handle_unknown="ignore"),
            categorical_columns,
        ))

    # Scaling is useful for Ridge Regression and harmless for the tree model.
    transformers.append(("numeric", StandardScaler(), numeric_columns))
    preprocessor = ColumnTransformer(transformers=transformers, remainder="drop")

    if model_name == "ridge":
        estimator = Ridge(alpha=10.0)
    elif model_name == "random_forest":
        estimator = RandomForestRegressor(
            n_estimators=250,
            min_samples_leaf=3,
            random_state=42,
            n_jobs=-1,
        )
    else:
        raise ValueError(f"Unknown regression model: {model_name}")

    return Pipeline([
        ("preprocessor", preprocessor),
        ("model", estimator),
    ])


def _make_classifier_pipeline(feature_columns: list[str]):
    """Build a random-forest classifier for higher-than-usual distribution."""
    _require_ml_dependencies()
    from sklearn.compose import ColumnTransformer
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler

    categorical_columns = ["geography"]
    numeric_columns = [column for column in feature_columns if column not in categorical_columns]
    preprocessor = ColumnTransformer([
        ("geography", OneHotEncoder(handle_unknown="ignore"), categorical_columns),
        ("numeric", StandardScaler(), numeric_columns),
    ])
    classifier = RandomForestClassifier(
        n_estimators=300,
        min_samples_leaf=3,
        class_weight="balanced_subsample",
        random_state=42,
        n_jobs=-1,
    )
    return Pipeline([
        ("preprocessor", preprocessor),
        ("model", classifier),
    ])


def _regression_metrics(actual: Any, predicted: Any) -> dict[str, float]:
    """Return common regression metrics for model reporting."""
    import numpy as np
    from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

    actual_array = np.asarray(actual, dtype=float)
    predicted_array = np.asarray(predicted, dtype=float)
    return {
        "mae": round(float(mean_absolute_error(actual_array, predicted_array)), 4),
        "rmse": round(float(np.sqrt(mean_squared_error(actual_array, predicted_array))), 4),
        "r2": round(float(r2_score(actual_array, predicted_array)), 4),
    }


def _classification_metrics(actual: Any, probabilities: Any) -> dict[str, float | None]:
    """Return classification scores based on a 0.5 probability cutoff."""
    import numpy as np
    from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score, roc_auc_score

    actual_array = np.asarray(actual, dtype=int)
    probability_array = np.asarray(probabilities, dtype=float)
    predicted_labels = (probability_array >= 0.5).astype(int)

    # ROC-AUC is undefined when the holdout contains just one class. Return None
    # in that situation rather than writing a misleading score into metrics.json.
    try:
        auc: float | None = round(float(roc_auc_score(actual_array, probability_array)), 4)
    except ValueError:
        auc = None

    return {
        "accuracy": round(float(accuracy_score(actual_array, predicted_labels)), 4),
        "precision": round(float(precision_score(actual_array, predicted_labels, zero_division=0)), 4),
        "recall": round(float(recall_score(actual_array, predicted_labels, zero_division=0)), 4),
        "f1": round(float(f1_score(actual_array, predicted_labels, zero_division=0)), 4),
        "roc_auc": auc,
    }


def _save_model_bundle(model: Any, destination: Path, metadata: dict[str, Any]) -> None:
    """Save a pipeline alongside the details needed to interpret its output."""
    _require_ml_dependencies()
    import joblib

    destination.parent.mkdir(parents=True, exist_ok=True)
    bundle = {"model": model, **metadata}
    joblib.dump(bundle, destination)


def _fit_and_evaluate_regressor(
    data: Any,
    feature_columns: list[str],
    categorical_columns: list[str],
    validation_start: str,
    test_start: str,
    target_name: str,
    target_units: str,
) -> tuple[Any, dict[str, Any]]:
    """Select a model on a validation period, then test it on later unseen data."""
    import pandas as pd

    usable = data.dropna(subset=[*feature_columns, "value"]).copy()
    validation_date = pd.Timestamp(validation_start)
    test_date = pd.Timestamp(test_start)

    train = usable.loc[usable["date"] < validation_date]
    validation = usable.loc[
        (usable["date"] >= validation_date) & (usable["date"] < test_date)
    ]
    test = usable.loc[usable["date"] >= test_date]

    if train.empty or validation.empty or test.empty:
        raise ValueError(
            f"Not enough data to split {target_name} into train, validation and test periods."
        )

    candidate_scores: dict[str, dict[str, float]] = {}
    best_name: str | None = None
    best_validation_mae = float("inf")

    # Candidate selection uses only the validation period. The final test set is
    # held back until after a candidate has been selected.
    for candidate_name in ("ridge", "random_forest"):
        candidate = _make_regression_pipeline(candidate_name, feature_columns, categorical_columns)
        candidate.fit(train[feature_columns], train["value"])
        validation_predictions = candidate.predict(validation[feature_columns])
        scores = _regression_metrics(validation["value"], validation_predictions)
        candidate_scores[candidate_name] = scores

        if scores["mae"] < best_validation_mae:
            best_name = candidate_name
            best_validation_mae = scores["mae"]

    assert best_name is not None  # guaranteed when both models train successfully

    # Fit a fresh version of the selected model on all data before the final
    # test period. This may include the earlier validation period, but never
    # observations from the held-out test period.
    development = usable.loc[usable["date"] < test_date]
    evaluation_model = _make_regression_pipeline(best_name, feature_columns, categorical_columns)
    evaluation_model.fit(development[feature_columns], development["value"])
    test_predictions = evaluation_model.predict(test[feature_columns])
    test_metrics = _regression_metrics(test["value"], test_predictions)

    # The seasonal-naive baseline predicts the value from twelve months earlier.
    # It gives us a simple reference point for judging whether ML adds value.
    baseline_metrics = _regression_metrics(test["value"], test["lag_12"])

    # Train the saved prediction model on all available eligible rows, after
    # evaluation is complete. Its saved metrics still refer only to the holdout.
    final_model = _make_regression_pipeline(best_name, feature_columns, categorical_columns)
    final_model.fit(usable[feature_columns], usable["value"])

    # Per-geography errors help identify whether the combined model performs
    # very differently across provinces or the national series.
    per_group: dict[str, dict[str, float]] = {}
    if "geography" in test.columns:
        for geography, group in test.assign(_prediction=test_predictions).groupby("geography"):
            per_group[str(geography)] = _regression_metrics(group["value"], group["_prediction"])

    report = {
        "target": target_name,
        "units": target_units,
        "selected_model": best_name,
        "validation_period": {
            "start": validation["date"].min().strftime("%Y-%m"),
            "end": validation["date"].max().strftime("%Y-%m"),
        },
        "test_period": {
            "start": test["date"].min().strftime("%Y-%m"),
            "end": test["date"].max().strftime("%Y-%m"),
        },
        "candidate_validation_metrics": candidate_scores,
        "test_metrics": test_metrics,
        "seasonal_naive_baseline_test_metrics": baseline_metrics,
        "per_geography_test_metrics": per_group,
        "test_observations": int(len(test)),
    }
    return final_model, report


def _threshold_map(data: Any) -> dict[str, float]:
    """Calculate each geography's high-demand threshold from supplied rows."""
    # The caller controls which rows are passed here. During evaluation, it
    # passes training-period rows only, so no future values leak into labels.
    thresholds = data.groupby("geography")["value"].quantile(0.75)
    return {str(key): float(value) for key, value in thresholds.items()}


def _add_high_demand_labels(data: Any, thresholds: dict[str, float]):
    """Mark observations above each geography's training-period 75th percentile."""
    result = data.copy()
    result["high_demand"] = (
        result["value"] > result["geography"].map(thresholds)
    ).astype("int8")
    return result


def train_ml_models(
    data_dir: str | Path | None = None,
    model_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Train and save the three supervised models using the supplied Stats SA data.

    Models saved:
        * `distribution_regressor.joblib` - next-month geographic distribution in GWh.
        * `production_index_regressor.joblib` - next-month ELEKIN11 index value.
        * `high_demand_classifier.joblib` - probability of exceeding a historical threshold.
        * `metrics.json` - validation/test metrics and dataset cutoffs.

    Model selection uses a validation period. Final test-period metrics are
    computed on later observations not used in candidate selection. Saved models
    are then refitted on all available eligible observations for future forecasts.
    """
    _require_ml_dependencies()
    import pandas as pd

    folder = Path(data_dir) if data_dir is not None else DEFAULT_DATA_DIR
    output_folder = Path(model_dir) if model_dir is not None else DEFAULT_MODEL_DIR
    output_folder.mkdir(parents=True, exist_ok=True)

    # ----- Model A: distribution by geography (GWh) ----------------------
    distribution_raw = load_distribution_data(folder)
    distribution_features = prepare_distribution_features(distribution_raw)

    # The data is cut to Gauteng's last 24 months, and the lag_12 and
    # rolling_mean_12 features use up the first 12 of them, so 12 modelling
    # months remain. Fixed calendar dates no longer fit, so the split is counted
    # back from the latest month instead: the last 3 months are the held-back
    # test set, the 3 before them are validation, and the earlier months train.
    latest_month = distribution_raw["date"].max().to_period("M")
    distribution_test_start = (latest_month - 2).to_timestamp().strftime("%Y-%m-%d")
    distribution_validation_start = (latest_month - 5).to_timestamp().strftime("%Y-%m-%d")

    distribution_model, distribution_report = _fit_and_evaluate_regressor(
        data=distribution_features,
        feature_columns=DISTRIBUTION_FEATURE_COLUMNS,
        categorical_columns=["geography"],
        validation_start=distribution_validation_start,
        test_start=distribution_test_start,
        target_name="Monthly electricity distribution",
        target_units="Gigawatt-hours (GWh)",
    )
    distribution_cutoff = distribution_raw["date"].max().strftime("%Y-%m")
    _save_model_bundle(
        distribution_model,
        output_folder / DISTRIBUTION_MODEL_FILE,
        {
            "model_name": distribution_report["selected_model"],
            "feature_columns": DISTRIBUTION_FEATURE_COLUMNS,
            "target_units": "Gigawatt-hours (GWh)",
            "data_cutoff": distribution_cutoff,
            "evaluation": distribution_report,
        },
    )

    # ----- Model B: national production index (2019 = 100) ---------------
    production_raw = load_production_index_data(folder, series_code="ELEKIN11")
    production_features = prepare_production_features(production_raw)
    production_model, production_report = _fit_and_evaluate_regressor(
        data=production_features,
        feature_columns=PRODUCTION_FEATURE_COLUMNS,
        categorical_columns=[],
        validation_start="2018-01-01",
        test_start="2022-01-01",
        target_name="National physical volume of electricity production index (ELEKIN11)",
        target_units="Index points (base period 2019 = 100)",
    )
    production_cutoff = production_raw["date"].max().strftime("%Y-%m")
    _save_model_bundle(
        production_model,
        output_folder / PRODUCTION_MODEL_FILE,
        {
            "model_name": production_report["selected_model"],
            "feature_columns": PRODUCTION_FEATURE_COLUMNS,
            "target_units": "Index points (base period 2019 = 100)",
            "series_code": "ELEKIN11",
            "data_cutoff": production_cutoff,
            "evaluation": production_report,
        },
    )

    # ----- Model C: high-demand classification ---------------------------
    # The initial evaluation threshold is computed only from the months before
    # the validation period. We evaluate on the final 3 months, deliberately
    # leaving the validation months out of both classifier fitting and the
    # final test, giving a clear temporal gap.
    distribution_usable = distribution_features.dropna(
        subset=[*DISTRIBUTION_FEATURE_COLUMNS, "value"]
    ).copy()
    classifier_train_start = pd.Timestamp(distribution_validation_start)
    classifier_test_start = pd.Timestamp(distribution_test_start)
    classifier_train = distribution_usable.loc[
        distribution_usable["date"] < classifier_train_start
    ].copy()
    classifier_test = distribution_usable.loc[
        distribution_usable["date"] >= classifier_test_start
    ].copy()
    if classifier_train.empty or classifier_test.empty:
        raise ValueError("Not enough observations to train and test the high-demand classifier.")

    evaluation_thresholds = _threshold_map(classifier_train)
    classifier_train = _add_high_demand_labels(classifier_train, evaluation_thresholds)
    classifier_test = _add_high_demand_labels(classifier_test, evaluation_thresholds)

    # Each geography must have both classes in the overall training set. With
    # a 75th-percentile threshold and multiple years this should normally hold.
    if classifier_train["high_demand"].nunique() < 2:
        raise ValueError("The high-demand training data contains only one class.")

    classifier_evaluation_model = _make_classifier_pipeline(DISTRIBUTION_FEATURE_COLUMNS)
    classifier_evaluation_model.fit(
        classifier_train[DISTRIBUTION_FEATURE_COLUMNS],
        classifier_train["high_demand"],
    )
    probabilities = classifier_evaluation_model.predict_proba(
        classifier_test[DISTRIBUTION_FEATURE_COLUMNS]
    )
    class_values = list(classifier_evaluation_model.named_steps["model"].classes_)
    positive_index = class_values.index(1)
    test_probabilities = probabilities[:, positive_index]
    classifier_report = {
        "target": "Monthly distribution above the geography's training-period 75th percentile",
        "units": "Class (0 = usual range, 1 = higher than usual)",
        "model": "random_forest_classifier",
        "threshold_definition": "Value strictly above each geography's 75th percentile, computed on training rows only",
        "thresholds_used_for_evaluation": evaluation_thresholds,
        "train_end": classifier_train["date"].max().strftime("%Y-%m"),
        "test_period": {
            "start": classifier_test["date"].min().strftime("%Y-%m"),
            "end": classifier_test["date"].max().strftime("%Y-%m"),
        },
        "test_metrics": _classification_metrics(
            classifier_test["high_demand"], test_probabilities
        ),
        "test_observations": int(len(classifier_test)),
        "test_positive_rate": round(float(classifier_test["high_demand"].mean()), 4),
    }

    # For deployment, recompute thresholds from all observations now available
    # and fit the saved classifier to all eligible history. The test scores above
    # are not changed; they remain a report of historical out-of-sample results.
    deployment_thresholds = _threshold_map(
        distribution_usable.loc[distribution_usable["value"].notna()]
    )
    deployment_data = _add_high_demand_labels(distribution_usable, deployment_thresholds)
    deployment_classifier = _make_classifier_pipeline(DISTRIBUTION_FEATURE_COLUMNS)
    deployment_classifier.fit(
        deployment_data[DISTRIBUTION_FEATURE_COLUMNS],
        deployment_data["high_demand"],
    )
    _save_model_bundle(
        deployment_classifier,
        output_folder / CLASSIFIER_MODEL_FILE,
        {
            "model_name": "random_forest_classifier",
            "feature_columns": DISTRIBUTION_FEATURE_COLUMNS,
            "target_units": "Probability of class 1",
            "thresholds": deployment_thresholds,
            "threshold_definition": "Full-history geography-specific 75th percentile",
            "data_cutoff": distribution_cutoff,
            "evaluation": classifier_report,
        },
    )

    # Save one human-readable report so the project can show real metrics in
    # its dashboard or final-year report instead of hard-coding performance.
    report = {
        "source": "Statistics South Africa, publication P4141",
        "distribution_data_cutoff": distribution_cutoff,
        "production_data_cutoff": production_cutoff,
        "models": {
            "distribution_regression": distribution_report,
            "production_index_regression": production_report,
            "high_demand_classification": classifier_report,
        },
        "notes": [
            "The regional distribution target is measured in GWh.",
            "ELEKIN11 is an index with base period 2019=100, not GWh or household kWh.",
            "The high-demand classifier is not a load-shedding or outage predictor.",
            "The household appliance calculator remains a rule-based estimate.",
            "Final test metrics are calculated on later observations not used to select a regressor.",
        ],
    }
    metrics_path = output_folder / METRICS_FILE
    with metrics_path.open("w", encoding="utf-8") as metrics_file:
        json.dump(report, metrics_file, indent=2, ensure_ascii=False)

    return report


# ---------------------------------------------------------------------------
# Forecast functions for a future Flask API route
# ---------------------------------------------------------------------------

def _load_model_bundle(model_path: Path) -> dict[str, Any]:
    """Load a trained model bundle or give a useful setup instruction."""
    _require_ml_dependencies()
    import joblib

    if not model_path.exists():
        raise FileNotFoundError(
            f"Trained model not found: {model_path}. Run `python calculations.py --train-ml` first."
        )
    return joblib.load(model_path)


def _next_month_row(history: Any, group_column: str | None = None, group_value: str | None = None):
    """Append a blank target row for the month after the latest observation."""
    import pandas as pd

    if group_column and group_value is not None:
        history = history.loc[history[group_column] == group_value].copy()
    if history.empty:
        raise ValueError("No historical observations were found for the requested series.")

    latest_date = history["date"].max()
    next_date = latest_date + pd.offsets.MonthBegin(1)

    # The placeholder keeps the same columns as the raw dataset. Its value is
    # deliberately NaN because the future target is what the model will predict.
    future_row = history.iloc[-1:].copy()
    future_row.loc[:, "date"] = next_date
    future_row.loc[:, "value"] = float("nan")
    if "year" in future_row.columns:
        future_row.loc[:, "year"] = next_date.year
    if "month" in future_row.columns:
        future_row.loc[:, "month"] = next_date.month
    if "month_name" in future_row.columns:
        future_row.loc[:, "month_name"] = next_date.strftime("%B")

    if group_column and group_value is not None:
        combined = pd.concat([history, future_row], ignore_index=True)
    else:
        combined = pd.concat([history, future_row], ignore_index=True)
    return combined, next_date


def predict_distribution_next_month(
    geography: str,
    data_dir: str | Path | None = None,
    model_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Predict the next month's published electricity distribution for a geography."""
    import pandas as pd

    folder = Path(data_dir) if data_dir is not None else DEFAULT_DATA_DIR
    output_folder = Path(model_dir) if model_dir is not None else DEFAULT_MODEL_DIR
    raw = load_distribution_data(folder)

    geography = str(geography or "").strip()
    available_geographies = sorted(raw["geography"].unique().tolist())
    if geography not in available_geographies:
        raise ValueError(
            f"Unknown geography {geography!r}. Choose one of: {', '.join(available_geographies)}."
        )

    bundle = _load_model_bundle(output_folder / DISTRIBUTION_MODEL_FILE)
    combined, next_date = _next_month_row(raw, "geography", geography)
    featured = prepare_distribution_features(combined)
    future_record = featured.loc[
        (featured["geography"] == geography) & (featured["date"] == next_date)
    ]
    if future_record.empty:
        raise ValueError("Could not create the next-month feature row for this geography.")

    features = future_record[bundle["feature_columns"]]
    prediction = float(bundle["model"].predict(features)[0])
    latest_date = raw.loc[raw["geography"] == geography, "date"].max()

    return {
        "geography": geography,
        "latest_observation": latest_date.strftime("%Y-%m"),
        "forecast_month": next_date.strftime("%Y-%m"),
        "predicted_gwh": round(prediction, 2),
        "units": "GWh",
        "model_name": bundle["model_name"],
        "data_cutoff": bundle["data_cutoff"],
        "evaluation": bundle["evaluation"].get("test_metrics", {}),
    }


def predict_production_index_next_month(
    data_dir: str | Path | None = None,
    model_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Predict the next monthly ELEKIN11 production index value."""
    folder = Path(data_dir) if data_dir is not None else DEFAULT_DATA_DIR
    output_folder = Path(model_dir) if model_dir is not None else DEFAULT_MODEL_DIR
    raw = load_production_index_data(folder, series_code="ELEKIN11")
    bundle = _load_model_bundle(output_folder / PRODUCTION_MODEL_FILE)

    combined, next_date = _next_month_row(raw)
    featured = prepare_production_features(combined)
    future_record = featured.loc[featured["date"] == next_date]
    if future_record.empty:
        raise ValueError("Could not create the next-month feature row for ELEKIN11.")

    prediction = float(bundle["model"].predict(future_record[bundle["feature_columns"]])[0])
    latest_date = raw["date"].max()
    return {
        "series_code": "ELEKIN11",
        "series_name": "Physical volume of electricity production index",
        "latest_observation": latest_date.strftime("%Y-%m"),
        "forecast_month": next_date.strftime("%Y-%m"),
        "predicted_index": round(prediction, 2),
        "units": "Index points (base period 2019 = 100)",
        "model_name": bundle["model_name"],
        "data_cutoff": bundle["data_cutoff"],
        "evaluation": bundle["evaluation"].get("test_metrics", {}),
    }


def predict_high_demand_probability(
    geography: str,
    data_dir: str | Path | None = None,
    model_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Estimate the probability the next month exceeds the historical threshold.

    This means higher-than-usual published electricity distribution. It does
    not indicate a forecast power shortage, load-shedding event or outage.
    """
    folder = Path(data_dir) if data_dir is not None else DEFAULT_DATA_DIR
    output_folder = Path(model_dir) if model_dir is not None else DEFAULT_MODEL_DIR
    raw = load_distribution_data(folder)

    geography = str(geography or "").strip()
    available_geographies = sorted(raw["geography"].unique().tolist())
    if geography not in available_geographies:
        raise ValueError(
            f"Unknown geography {geography!r}. Choose one of: {', '.join(available_geographies)}."
        )

    bundle = _load_model_bundle(output_folder / CLASSIFIER_MODEL_FILE)
    combined, next_date = _next_month_row(raw, "geography", geography)
    featured = prepare_distribution_features(combined)
    future_record = featured.loc[
        (featured["geography"] == geography) & (featured["date"] == next_date)
    ]
    if future_record.empty:
        raise ValueError("Could not create the next-month classifier feature row.")

    probabilities = bundle["model"].predict_proba(future_record[bundle["feature_columns"]])[0]
    class_values = list(bundle["model"].named_steps["model"].classes_)
    positive_index = class_values.index(1)
    probability = float(probabilities[positive_index])
    threshold = float(bundle["thresholds"][geography])

    return {
        "geography": geography,
        "latest_observation": raw.loc[raw["geography"] == geography, "date"].max().strftime("%Y-%m"),
        "forecast_month": next_date.strftime("%Y-%m"),
        "estimated_probability": round(probability, 4),
        "classification": "higher-than-usual" if probability >= 0.5 else "usual-range",
        "historical_75th_percentile_gwh": round(threshold, 2),
        "units": "GWh threshold; probability is between 0 and 1",
        "model_name": bundle["model_name"],
        "data_cutoff": bundle["data_cutoff"],
        "meaning": "Higher-than-usual electricity distribution, not a load-shedding or outage prediction.",
        "evaluation": bundle["evaluation"].get("test_metrics", {}),
    }


def main() -> None:
    """Command-line entry point for explicitly training the ML models."""
    parser = argparse.ArgumentParser(description="EyeWatt household calculations and Stats SA ML models")
    parser.add_argument(
        "--train-ml",
        action="store_true",
        help="Train and save the three supervised ML models from the supplied CSV files.",
    )
    parser.add_argument(
        "--data-dir",
        default=str(DEFAULT_DATA_DIR),
        help="Folder containing the supplied CSV files (default: project_folder/data).",
    )
    parser.add_argument(
        "--model-dir",
        default=str(DEFAULT_MODEL_DIR),
        help="Folder in which trained model bundles and metrics should be saved.",
    )
    args = parser.parse_args()

    if not args.train_ml:
        parser.print_help()
        return

    report = train_ml_models(data_dir=args.data_dir, model_dir=args.model_dir)
    print("\nML training completed. Evaluation results:")
    print(json.dumps(report["models"], indent=2, ensure_ascii=False))
    print(f"\nSaved models and metrics to: {Path(args.model_dir).resolve()}")


if __name__ == "__main__":
    main()