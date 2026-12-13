"""Runtime configuration for Zelio MCP."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_workspace_dir() -> Path:
    return (Path.home() / "Documents" / "ZelioProjects").resolve()


def _default_screenshot_dir() -> Path:
    return (Path.home() / "Documents" / "ZelioProjects" / "screenshots").resolve()


def discover_zelio_executable() -> Path | None:
    """Search common Windows installation directories for Zelio2.exe."""
    roots: list[Path] = []
    seen_roots: set[Path] = set()
    sys_drive = os.environ.get("SYSTEMDRIVE", "C:") + "\\"
    raw_candidates = [
        os.environ.get("PROGRAMFILES(X86)"),
        os.environ.get("PROGRAMFILES"),
        str(Path(sys_drive) / "Program Files (x86)"),
        str(Path(sys_drive) / "Program Files"),
    ]
    for raw in raw_candidates:
        if not raw:
            continue
        p = Path(raw)
        if p not in seen_roots:
            seen_roots.add(p)
            roots.append(p)

    candidates: list[Path] = []
    for root in roots:
        zelio_base = root / "Schneider Electric" / "Zelio2"
        if zelio_base.is_dir():
            for child in sorted(zelio_base.iterdir(), reverse=True):
                exe = child / "Zelio2.exe"
                if exe.is_file():
                    candidates.append(exe)
        direct_exe = root / "Schneider Electric" / "Zelio Soft 2" / "Zelio2.exe"
        if direct_exe.is_file():
            candidates.append(direct_exe)

    return candidates[0] if candidates else None


class ZelioMcpSettings(BaseSettings):
    """Environment-driven settings for Zelio MCP."""

    model_config = SettingsConfigDict(
        env_prefix="ZELIO_MCP_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_path: Path | None = Field(
        default=None,
        description="Explicit path to Zelio2.exe. Auto-discovered if unset.",
    )
    workspace_dir: Path = Field(
        default_factory=_default_workspace_dir,
        description="Configured local directory for PLC project files.",
    )
    screenshot_dir: Path = Field(
        default_factory=_default_screenshot_dir,
        description="Directory where application screenshots are saved.",
    )
    backup_dir: Path | None = Field(
        default=None,
        description=(
            "Optional directory for project backups "
            "(defaults to <workspace>/.zelio_backups)."
        ),
    )
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field(
        default="INFO",
        description="Logging verbosity level (logged to stderr).",
    )
    log_file: Path | None = Field(
        default=None,
        description="Optional file path for persistent logs.",
    )
    launch_timeout_seconds: float = Field(
        default=15.0,
        ge=1.0,
        le=120.0,
        description="Maximum time to wait for Zelio Soft 2 window startup.",
    )
    ui_inspect_max_depth: int = Field(
        default=3,
        ge=0,
        le=10,
        description="Default maximum depth for Windows UI tree inspection.",
    )
    ui_inspect_max_elements: int = Field(
        default=100,
        ge=1,
        le=500,
        description="Maximum UI elements returned per inspection call.",
    )
    process_names: list[str] = Field(
        default_factory=lambda: ["Zelio2.exe"],
        description="Process executable names associated with Zelio Soft 2.",
    )

    def resolve_app_path(self) -> Path | None:
        """Return explicit app_path if valid, or fall back to auto-discovery."""
        if self.app_path is not None:
            expanded = self.app_path.expanduser()
            return expanded if expanded.is_file() else None
        return discover_zelio_executable()

    def configured_app_path_str(self) -> str | None:
        """Return resolved path or raw configured path string for diagnostics."""
        resolved = self.resolve_app_path()
        if resolved is not None:
            return str(resolved)
        if self.app_path is not None:
            return str(self.app_path.expanduser())
        return None

    def resolve_backup_dir(self) -> Path:
        """Return resolved directory used to store project backups."""
        if self.backup_dir is not None:
            return self.backup_dir.expanduser().resolve()
        return (self.workspace_dir.expanduser().resolve() / ".zelio_backups").resolve()
