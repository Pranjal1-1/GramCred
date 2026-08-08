# 23 — Environment & Setup

## Development target

Windows 10/11 x64.

## Suggested tooling

- Git
- Python 3.12+
- VS Code or another capable IDE
- PostgreSQL for cloud/server development
- Docker for reproducible server-side development where useful

## Python

Use a lockable dependency strategy.
Do not install random packages globally.

## Configuration

Use environment-specific configuration.

Never commit:
- passwords;
- API keys;
- private keys;
- recovery keys;
- cloud credentials.

## Local development

The app should support a local-only mode so core features can be developed without cloud infrastructure.

## External data

Connectors must be configurable and testable using fixtures/mocks.

## Packaging

Use PyInstaller or another tested Windows packaging system.
Installer should be reproducible in CI where practical.
