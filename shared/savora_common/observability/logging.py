"""Structured logging: JSON in every deployed environment (so log lines are
directly queryable in CloudWatch/Loki), pretty console output for local dev.
"""

from __future__ import annotations

import logging
import sys

import structlog

from savora_common.config import Settings
from savora_common.config import settings as default_settings


def configure_logging(service_name: str, settings: Settings | None = None) -> None:
    settings = settings or default_settings
    is_local = settings.savora_env == "local"

    shared_processors = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
    ]

    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=logging.INFO)

    structlog.configure(
        processors=shared_processors
        + [
            structlog.processors.CallsiteParameterAdder([structlog.processors.CallsiteParameter.FUNC_NAME]),
            structlog.dev.ConsoleRenderer() if is_local else structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )

    structlog.contextvars.bind_contextvars(service=service_name, env=settings.savora_env)
