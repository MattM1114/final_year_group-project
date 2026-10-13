# South Africa Electricity 1985-2026

A cleaned, analysis-ready collection of monthly South African electricity statistics derived from Statistics South Africa (Stats SA) publication P4141, *Electricity generated and available for distribution*.

## Coverage

- January 1985 to June 2026
- 29 official statistical series
- 12,402 published monthly observations
- National electricity generation and availability
- Electricity imports and exports
- Power-station and auxiliary consumption
- Seasonally adjusted and trend series
- Physical volume of electricity production index
- Electricity distributed across all nine South African provinces

Provincial and geographic electricity-distribution series begin in January 2002.

## Files

### `south_africa_electricity_monthly.csv`

The primary long-format dataset. This is the recommended file for most analysis, visualization and machine-learning workflows.

### `south_africa_electricity_monthly.parquet`

Equivalent to the main CSV, stored in Parquet format for faster and more storage-efficient analytical workloads.

### `electricity_distribution_by_geography_monthly.csv`

A convenient geographic subset containing electricity distributed across:

- Eastern Cape
- Free State
- Gauteng
- KwaZulu-Natal
- Limpopo
- Mpumalanga
- North West
- Northern Cape
- Western Cape
- South Africa

### `series_dictionary.csv`

A compact reference table describing each of the 29 statistical series, including metric, geographic scope, statistical adjustment, measurement unit and coverage period.

## Data preparation

The original Stats SA data is published as SAS-style JSON statistical exports split across three historical periods:

- 1985-1989
- 1990-1999
- 2000 onward

The source data was:

1. downloaded from the official Stats SA ISIbalo Data Portal;
2. preserved without modification as raw source files;
3. converted from wide monthly fields into long-format observations;
4. combined across the three historical periods;
5. enriched with readable dates, geography and series labels;
6. checked for duplicate series/month observations;
7. checked for monthly continuity within each series;
8. validated between CSV and Parquet representations.

No electricity values were imputed or synthetically generated.

The provincial distribution series were not available before January 2002. Those non-published periods are therefore not represented as observations in the public analysis-ready tables.

## Units

Most electricity series are measured in **gigawatt-hours (GWh)**.

The physical volume of electricity production index is expressed as an **index with base 2019=100**.

## Source and attribution

Basic data source:

**Statistics South Africa (Stats SA)**  
Publication **P4141 — Electricity generated and available for distribution**

The underlying statistics remain attributable to Statistics South Africa.

The restructuring, cleaning, normalization, validation, analyst-friendly schema and Kaggle packaging in this dataset are the author's own processing of the source data.

## License and usage

Statistics South Africa retains copyright in its products. Stats SA permits users to process, apply, use, publish and distribute its information provided Statistics South Africa is acknowledged as the source of the basic data and users identify their own processing and analysis as such.

Users should consult the current Stats SA copyright and disclaimer terms when redistributing or republishing the underlying statistics.

## Update policy

This dataset is intended to be updated as new monthly P4141 observations become available from Statistics South Africa.

## Suggested uses

The dataset can support:

- time-series analysis;
- electricity-demand and production research;
- forecasting experiments;
- energy-market analysis;
- provincial comparisons;
- import/export analysis;
- anomaly detection;
- economic research;
- Power BI and Microsoft Fabric demonstrations;
- educational and portfolio projects.