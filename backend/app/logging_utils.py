"""Structured JSON logging for BugForge Plane A & Plane B services."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import Any


class JsonFormatter(logging.Formatter):
    """Emits structured JSON logs with session_id, plane, component, and trace_id."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "component": getattr(record, "component", record.name),
            "plane": getattr(record, "plane", "PLANE_A"),
            "session_id": getattr(record, "session_id", None),
            "trace_id": getattr(record, "trace_id", None),
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def get_logger(component: str, plane: str = "PLANE_A") -> logging.LoggerAdapter[logging.Logger]:
    """Return a component-scoped structured logger."""
    logger = logging.getLogger(f"bugforge.{component}")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logging.LoggerAdapter(logger, {"component": component, "plane": plane})
