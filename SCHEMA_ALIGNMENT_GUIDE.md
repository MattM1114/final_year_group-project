# EyeWatt schema alignment

`schema.sql` has been updated to match the current SQLAlchemy models in `database.py`:

- `users`
- `households`
- `appliances`
- `weekly_logs`
- `bill_records`
- `prediction_records`

## How the schema is used

The Flask application currently calls `init_db(app)`, and `database.py` uses `db.create_all()` to create missing tables from the SQLAlchemy models. It does not run `schema.sql` automatically. The updated SQL file is a matching reference and can also initialize a fresh SQLite database manually.

## Fresh database

From the project folder, use either of these approaches:

1. Recommended: let the app create the tables by starting it with the dependencies installed.
2. Alternatively, initialize a new SQLite database with the SQL script before starting the app:

```powershell
sqlite3 household_energy.db ".read schema.sql"
```

Do not run the script over an existing database as a migration. It uses `CREATE TABLE IF NOT EXISTS`, which does not add or rename columns in existing tables.

## Existing database warning

If an old `household_energy.db` was created from the previous schema (with `User`, `Tariff`, `UsageRecord`, etc.), make a backup and create a migration or a fresh development database. `db.create_all()` only creates missing tables; it does not change existing table structures or migrate old records.

## Current design notes

- One primary household is enforced per user.
- Appliances are linked to users, matching the current API queries.
- Bills contain optional actual kWh, actual cost, and prepaid top-up values.
- Weekly records support an unusual-week flag and optional kWh.
- Prediction records can store public forecasts with no user owner, or user-specific predictions.
- The SQL file matches the current Python model names. It intentionally does not retain the older separate `Tariff`, `UsageRecord`, or `Recommendation` tables because those tables are not currently represented by `database.py` models.
