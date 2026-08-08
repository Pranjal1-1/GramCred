# 17 — Data Ingestion & Feature Engineering

## Pipeline stages

1. Acquire
2. Store raw
3. Validate
4. Normalize
5. Deduplicate
6. Enrich
7. Feature engineer
8. Quality score
9. Version
10. Publish to model layer

## Sources

Initial:
- synthetic UPI-style transaction data;
- approved public datasets;
- weather API;
- commodity/mandi data;
- crop production data.

External connectors must be replaceable.

## Raw data principle

Never overwrite raw source data after ingestion.

Keep:
- source;
- retrieval time;
- source version if available;
- raw artifact reference;
- checksum;
- parser version.

## Data quality

Detect:
- missing values;
- duplicates;
- invalid dates;
- impossible values;
- inconsistent units;
- outliers;
- stale data.

## Feature versioning

A feature definition change creates a new feature schema/version.

Never silently reinterpret old features.

## Synthetic data

Synthetic data must be explicitly labeled as synthetic and never presented as real customer data.
