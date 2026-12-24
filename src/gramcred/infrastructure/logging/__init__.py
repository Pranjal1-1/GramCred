"""GramCred structured logging.

Uses structlog for JSON-formatted, correlation-ID-aware logging.
Follows ADR-009.
"""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from typing import TYPE_CHECKING, Any

import structlog

if TYPE_CHECKING:
    from gramcred.infrastructure.config import AppConfig

_REDACTED = "[REDACTED]"
_SENSITIVE_KEY_TOKENS: tuple[str, ...] = (
    "password",
    "token",
    "secret",
    "private_key",
    "recovery_key",
    "root_key",
    "dek",
    "kek",
    "amount",
    "balance",
    "payload",
    "plaintext",
    "ciphertext",
    "mfa_code",
)


def _redact_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            k: (_REDACTED if _is_sensitive_key(str(k)) else _redact_value(v))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_redact_value(item) for item in value)
    return value


def _is_sensitive_key(key: str) -> bool:
    lower = key.lower()
    return any(tok in lower for tok in _SENSITIVE_KEY_TOKENS)


def redact_sensitive_fields(
    _logger: Any,
    _method_name: str,
    event_dict: structlog.types.EventDict,
) -> structlog.types.EventDict:
    """Structlog processor stripping secrets and financial payloads before emission."""
    for key in list(event_dict.keys()):
        if key in {"event", "level", "logger", "timestamp"}:
            continue
        if _is_sensitive_key(key):
            event_dict[key] = _REDACTED
        else:
            event_dict[key] = _redact_value(event_dict[key])
    return event_dict


def setup_logging(config: AppConfig) -> structlog.stdlib.BoundLogger:
    """Configure structured logging for the application.

    Sets up:
    - Console handler (human-readable for development)
    - File handler (JSON-formatted, rotated)
    - structlog processors for timestamps, log level, caller info

    Returns a bound logger instance for the application root.
    """
    log_level = getattr(logging, config.logging.level)

    # --- Standard library logging setup ---
    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)

    # Clear any existing handlers to avoid duplicates on re-init
    root_logger.handlers.clear()

    # Console handler — only attach when stderr exists (windowed GUI builds set it to None)
    if sys.stderr is not None:
        console_handler = logging.StreamHandler(sys.stderr)
        console_handler.setLevel(log_level)
        root_logger.addHandler(console_handler)

    # File handler — JSON-formatted, rotated
    if config.logging.log_to_file:
        log_path = config.log_path
        log_path.parent.mkdir(parents=True, exist_ok=True)

        file_handler = RotatingFileHandler(
            filename=str(log_path),
            maxBytes=config.logging.max_bytes,
            backupCount=config.logging.backup_count,
            encoding="utf-8",
        )
        file_handler.setLevel(log_level)
        root_logger.addHandler(file_handler)

    # --- structlog configuration ---
    shared_processors: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        redact_sensitive_fields,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.UnicodeDecoder(),
    ]

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    # Configure the formatter for file output (JSON or console based on config)
    if config.logging.log_to_file and root_logger.handlers:
        file_renderer: structlog.types.Processor = (
            structlog.processors.JSONRenderer()
            if config.logging.json_format
            else structlog.dev.ConsoleRenderer(colors=False)
        )
        for handler in root_logger.handlers:
            if isinstance(handler, RotatingFileHandler):
                file_formatter = structlog.stdlib.ProcessorFormatter(
                    processors=[
                        structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                        file_renderer,
                    ],
                    foreign_pre_chain=shared_processors,
                )
                handler.setFormatter(file_formatter)

    # Configure console formatter (human-readable)
    for handler in root_logger.handlers:
        if isinstance(handler, logging.StreamHandler) and not isinstance(
            handler, RotatingFileHandler
        ):
            console_fmt = structlog.stdlib.ProcessorFormatter(
                processors=[
                    structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                    structlog.dev.ConsoleRenderer(
                        colors=bool(sys.stderr is not None and sys.stderr.isatty())
                    ),
                ],
                foreign_pre_chain=shared_processors,
            )
            handler.setFormatter(console_fmt)

    logger: structlog.stdlib.BoundLogger = structlog.get_logger("gramcred")
    return logger


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    """Get a named logger instance.

    Args:
        name: Logger name. Defaults to 'gramcred'.
    """
    logger: structlog.stdlib.BoundLogger = structlog.get_logger(name or "gramcred")
    return logger
