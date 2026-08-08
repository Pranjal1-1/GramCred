# 06 — AI/ML Architecture

## Pipeline

```text
Raw Sources
  ↓
Validation
  ↓
Normalization
  ↓
Data Quality
  ↓
Feature Engineering
  ↓
Versioned Dataset
  ↓
Forecasting / Risk
  ↓
Explainability
  ↓
Recommendations
  ↓
User Feedback
```

## Forecasting

Initial candidates:
- Prophet
- SARIMA/statsmodels

The system must use a model interface:

```text
ForecastModel
  train()
  predict()
  evaluate()
  explain_metadata()
```

A model must never directly own UI logic.

## Risk

Two layers:

1. Explainable deterministic rules.
2. ML classifier.

Initial candidates:
- Logistic Regression
- Random Forest

Store:
- model version;
- feature schema version;
- training dataset version;
- metrics;
- threshold;
- generated prediction;
- explanation.

## Explainability

For rules:
- show exact rule and observed values.

For linear models:
- coefficient contribution where valid.

For tree models:
- feature importance and preferably local explanation methods such as SHAP after validation.

Never fabricate explanations.

## Data quality

Every model run should record:
- missingness;
- freshness;
- outliers;
- feature coverage;
- source quality;
- warnings.

Low-quality data should reduce confidence and be visible.

## Model evaluation

Do not optimize only for accuracy.

Track:
- MAE/RMSE/MAPE where appropriate;
- calibration;
- precision/recall/F1 for risk;
- false-positive cost;
- false-negative cost;
- stability across time/segments.

Use time-aware validation for forecasting.

## Model safety

AI outputs are decision support, not automatic lending decisions unless a future explicitly approved product policy says otherwise.

Human review is required for material decisions.
