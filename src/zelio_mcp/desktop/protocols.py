"""Protocol definitions for testable Windows desktop backends."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Protocol

from zelio_mcp.core.models import UiElementInfo


@dataclass(frozen=True)
class ProcessInfo:
    """Running OS process summary."""

    pid: int
    name: str
    exe_path: str | None = None


@dataclass
class UiInspectionPayload:
    """Result returned by a DesktopBackend UI inspection call."""

    backend_used: str | None
    window_title: str | None
    elements: list[UiElementInfo]
    inaccessible_count: int = 0
    truncated: bool = False
    warnings: list[str] | None = None


@dataclass
class ScreenshotPayload:
    """Result returned by capturing a window screenshot."""

    file_path: Path
    width: int
    height: int
    window_title: str | None
    capture_method: str
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ControlSelector:
    """Structured selector for identifying a UI control without raw coordinates."""

    name: str | None = None
    automation_id: str | None = None
    control_type: str | None = None
    class_name: str | None = None
    menu_path: str | None = None
    index: int = 0


@dataclass
class GuiActionPayload:
    """Result returned by invoking or previewing a UI control action."""

    executed: bool
    backend_used: str | None
    window_title: str | None
    matched_control: UiElementInfo | None = None
    warnings: list[str] = field(default_factory=list)


class DesktopBackend(Protocol):
    """Abstraction over OS process, window, and UI Automation operations."""

    def find_processes(self, process_names: list[str]) -> list[ProcessInfo]:
        """Return matching running processes."""

    def get_window_titles(self, pids: list[int]) -> list[str]:
        """Return visible top-level window titles owned by the given PIDs."""

    def get_file_version_info(self, exe_path: Path) -> dict[str, str]:
        """Return available executable version metadata strings."""

    def launch_executable(self, exe_path: Path) -> int:
        """Launch the executable directly (without a shell) and return its PID."""

    def inspect_windows(
        self,
        pids: list[int],
        *,
        max_depth: int,
        max_elements: int,
    ) -> UiInspectionPayload:
        """Inspect accessible UI controls for the given process IDs."""

    def capture_window_screenshot(
        self,
        pids: list[int],
        output_path: Path,
        *,
        focus_first: bool = True,
    ) -> ScreenshotPayload:
        """Capture a screenshot of the application's main window to output_path."""

    def focus_window(self, pids: list[int]) -> tuple[str, str | None]:
        """Bring the application's main window to foreground, returning (backend, title)."""

    def invoke_control(
        self,
        pids: list[int],
        selector: ControlSelector,
        *,
        action: Literal["click", "invoke", "menu_select"] = "click",
        dry_run: bool = False,
    ) -> GuiActionPayload:
        """Match and optionally invoke a control or menu item on the verified target window."""
