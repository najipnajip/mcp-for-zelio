"""Structured Pydantic response models for Zelio MCP tools."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ToolErrorDetail(BaseModel):
    """Structured error information returned inside tool payloads."""

    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class AppStatusResult(BaseModel):
    """Result payload for `zelio_get_status`."""

    ok: bool = True
    installed: bool
    app_path: str | None = None
    running: bool
    pids: list[int] = Field(default_factory=list)
    window_titles: list[str] = Field(default_factory=list)
    message: str
    error: ToolErrorDetail | None = None


class AppVersionResult(BaseModel):
    """Result payload for `zelio_get_version`."""

    ok: bool = True
    version: str | None = None
    source: str | None = None
    app_path: str | None = None
    raw_details: dict[str, str] = Field(default_factory=dict)
    message: str
    error: ToolErrorDetail | None = None


class LaunchResult(BaseModel):
    """Result payload for `zelio_launch`."""

    ok: bool = True
    launched: bool
    already_running: bool = False
    dry_run: bool = False
    app_path: str | None = None
    pid: int | None = None
    window_title: str | None = None
    message: str
    error: ToolErrorDetail | None = None


class UiElementInfo(BaseModel):
    """Metadata describing an inspected Windows UI control."""

    name: str | None = None
    control_type: str | None = None
    automation_id: str | None = None
    class_name: str | None = None
    rectangle: dict[str, int] | None = None
    is_enabled: bool | None = None
    is_visible: bool | None = None
    depth: int = 0
    accessible: bool = True
    inaccessible_reason: str | None = None


class InspectUiResult(BaseModel):
    """Result payload for `zelio_inspect_ui`."""

    ok: bool = True
    running: bool
    backend_used: str | None = None
    window_title: str | None = None
    elements: list[UiElementInfo] = Field(default_factory=list)
    total_inspected: int = 0
    inaccessible_count: int = 0
    truncated: bool = False
    warnings: list[str] = Field(default_factory=list)
    message: str
    error: ToolErrorDetail | None = None


class ProjectFileEntry(BaseModel):
    """Read-only metadata for a file inside the configured project workspace."""

    name: str
    relative_path: str
    extension: str
    size_bytes: int
    modified_at: datetime
    is_known_zelio_format: bool = False
    format_note: str | None = None


class ListProjectsResult(BaseModel):
    """Result payload for `zelio_list_projects`."""

    ok: bool = True
    workspace_dir: str
    exists: bool
    total_files: int = 0
    files: list[ProjectFileEntry] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    message: str
    error: ToolErrorDetail | None = None


class ScreenshotResult(BaseModel):
    """Result payload for `zelio_take_screenshot`."""

    ok: bool = True
    captured: bool
    running: bool
    file_path: str | None = None
    width: int | None = None
    height: int | None = None
    window_title: str | None = None
    capture_method: str | None = None
    warnings: list[str] = Field(default_factory=list)
    message: str
    error: ToolErrorDetail | None = None


class FocusWindowResult(BaseModel):
    """Result payload for `zelio_focus_window`."""

    ok: bool = True
    focused: bool
    running: bool
    window_title: str | None = None
    backend_used: str | None = None
    message: str
    error: ToolErrorDetail | None = None


class GuiActionResult(BaseModel):
    """Result payload for `zelio_invoke_control`."""

    ok: bool = True
    executed: bool = False
    dry_run: bool = False
    confirmation_required: bool = False
    running: bool = True
    window_title: str | None = None
    backend_used: str | None = None
    action: str | None = None
    matched_control: UiElementInfo | None = None
    warnings: list[str] = Field(default_factory=list)
    message: str
    error: ToolErrorDetail | None = None


class ProjectInfoResult(BaseModel):
    """Result payload for `zelio_get_project_info`."""

    ok: bool = True
    relative_path: str
    absolute_path: str | None = None
    exists: bool = False
    extension: str = ""
    size_bytes: int | None = None
    created_at: datetime | None = None
    modified_at: datetime | None = None
    sha256: str | None = None
    format_category: str | None = None
    is_modifiable_by_mcp: bool = False
    container_hint: str | None = None
    json_summary: dict[str, Any] | None = None
    limitations: list[str] = Field(default_factory=list)
    message: str
    error: ToolErrorDetail | None = None


class CreateBackupResult(BaseModel):
    """Result payload for `zelio_create_backup`."""

    ok: bool = True
    backed_up: bool = False
    dry_run: bool = False
    source_path: str
    backup_path: str | None = None
    size_bytes: int | None = None
    source_sha256: str | None = None
    backup_sha256: str | None = None
    integrity_verified: bool = False
    message: str
    error: ToolErrorDetail | None = None


class PlannedProjectMove(BaseModel):
    """Single planned or executed workspace file move inside `zelio_organize_projects`."""

    source_relative_path: str
    destination_relative_path: str
    size_bytes: int
    sha256: str
    backup_path: str | None = None
    already_in_target: bool = False


class OrganizeProjectsResult(BaseModel):
    """Result payload for `zelio_organize_projects`."""

    ok: bool = True
    moved: bool = False
    dry_run: bool = False
    confirmation_required: bool = False
    target_subdirectory: str
    moved_count: int = 0
    moves: list[PlannedProjectMove] = Field(default_factory=list)
    backup_paths: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    message: str
    error: ToolErrorDetail | None = None
