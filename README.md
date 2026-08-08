# GramCred

**Offline-first financial intelligence platform for rural micro-enterprises.**

GramCred connects enterprise data, financial records, market prices, weather,
and crop information into forecasts, risk signals, explanations, and actionable
analytics — all working without internet connectivity.

## Quick Start

```bash
# Create and activate virtual environment
python -m venv .venv
.venv\Scripts\activate

# Install dependencies
pip install -e ".[dev]"

# Run the application
python -m gramcred

# Run tests
pytest

# Lint and format
ruff check src/ tests/
ruff format src/ tests/
```

## Architecture

GramCred uses a modular monolith with hexagonal (ports & adapters) architecture:

```
Presentation (PySide6)
    ↓
Application Services / Use Cases
    ↓
Domain (business rules — no framework dependencies)
    ↓
Ports / Interfaces
    ↓
Infrastructure Adapters (SQLite, filesystem, ML, sync)
```

## Documentation

See the `docs/` directory for the full engineering specification.

## Version

0.1.0-dev (Milestone 1: First Runnable Build)
