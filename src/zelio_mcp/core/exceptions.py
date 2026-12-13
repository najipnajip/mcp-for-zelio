"""Domain exceptions for Zelio MCP."""

from __future__ import annotations

from typing import Any


class ZelioMcpError(Exception):
    """Base exception for all structured Zelio MCP errors."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "zelio_mcp_error",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.details = details or {}


class ConfigurationError(ZelioMcpError):
    """Raised when configuration values are invalid."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="configuration_error", details=details)


class ApplicationNotFoundError(ZelioMcpError):
    """Raised when the Zelio Soft 2 executable cannot be found."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="application_not_found", details=details)


class ApplicationNotRunningError(ZelioMcpError):
    """Raised when an operation requires Zelio Soft 2 to be running."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="application_not_running", details=details)


class DesktopInspectionError(ZelioMcpError):
    """Raised when Windows desktop or UI inspection fails."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="desktop_inspection_error", details=details)


class ProjectAccessError(ZelioMcpError):
    """Raised when project workspace access violates policy or fails."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="project_access_error", details=details)


class SafetyPolicyError(ZelioMcpError):
    """Raised when an operation is blocked by safety rules."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="safety_policy_error", details=details)
