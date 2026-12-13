"""Logging configuration that keeps stdout clean for MCP STDIO transport."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"


def configure_logging(level: str = "INFO", log_file: Path | None = None) -> logging.Logger:
    """Configure zelio_mcp logging strictly to stderr (and optional log file).

    MCP STDIO transport uses stdout for JSON-RPC messages, so all application logs
    must write to stderr or a file.
    """
    logger = logging.getLogger("zelio_mcp")
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    logger.setLevel(numeric_level)
    logger.propagate = False

    # Replace handlers idempotently so repeated initialization never duplicates lines.
    logger.handlers.clear()

    formatter = logging.Formatter(LOG_FORMAT)
    stderr_handler = logging.StreamHandler(stream=sys.stderr)
    stderr_handler.setLevel(numeric_level)
    stderr_handler.setFormatter(formatter)
    logger.addHandler(stderr_handler)

    if log_file is not None:
        resolved = log_file.expanduser().resolve()
        resolved.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(resolved, encoding="utf-8")
        file_handler.setLevel(numeric_level)
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    return logger
