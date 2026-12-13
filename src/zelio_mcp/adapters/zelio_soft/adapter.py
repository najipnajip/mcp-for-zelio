"""Zelio Soft 2 application adapter for status, version, launch, and UI inspection."""

from __future__ import annotations

import logging
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from zelio_mcp.config import ZelioMcpSettings
from zelio_mcp.core.exceptions import SafetyPolicyError, ZelioMcpError
from zelio_mcp.core.models import (
    AppStatusResult,
    AppVersionResult,
    FocusWindowResult,
    GuiActionResult,
    InspectUiResult,
    LaunchResult,
    ScreenshotResult,
    ToolErrorDetail,
)
from zelio_mcp.desktop.protocols import ControlSelector, DesktopBackend, ProcessInfo

logger = logging.getLogger("zelio_mcp.adapters.zelio_soft")

_VERSION_PATTERN = re.compile(r"V?(\d+\.\d+(?:\.\d+){0,2})", re.IGNORECASE)
_DESTRUCTIVE_KEYWORDS = (
    "save",
    "delete",
    "remove",
    "overwrite",
    "exit",
    "quit",
    "close",
    "transfer",
    "write to module",
    "clear",
    "reset",
)


class ZelioSoftAdapter:
    """Adapter encapsulating Zelio Soft 2 desktop detection and inspection."""

    def __init__(self, settings: ZelioMcpSettings, backend: DesktopBackend) -> None:
        self._settings = settings
        self._backend = backend

    @property
    def settings(self) -> ZelioMcpSettings:
        return self._settings

    def get_status(self) -> AppStatusResult:
        """Report installation and running process status for Zelio Soft 2."""
        resolved_exe = self._settings.resolve_app_path()
        processes = self._find_running_processes()
        pids = [p.pid for p in processes]
        window_titles = self._backend.get_window_titles(pids) if pids else []

        installed = resolved_exe is not None
        app_path_str = (
            str(resolved_exe)
            if resolved_exe is not None
            else (processes[0].exe_path if processes and processes[0].exe_path else None)
        )
        running = len(pids) > 0

        if running:
            msg = f"Zelio Soft 2 is running (PIDs: {', '.join(map(str, pids))})."
        elif installed:
            msg = f"Zelio Soft 2 is installed at '{app_path_str}' and is not currently running."
        else:
            msg = "Zelio Soft 2 executable was not found in configured or default locations."

        return AppStatusResult(
            ok=True,
            installed=installed or running,
            app_path=app_path_str,
            running=running,
            pids=pids,
            window_titles=window_titles,
            message=msg,
        )

    def get_version(self) -> AppVersionResult:
        """Determine Zelio Soft 2 version from PE metadata, window title, or install folder."""
        resolved_exe = self._settings.resolve_app_path()
        processes = self._find_running_processes()
        if resolved_exe is None and processes and processes[0].exe_path:
            candidate = Path(processes[0].exe_path)
            if candidate.is_file():
                resolved_exe = candidate

        raw_details: dict[str, str] = {}
        if resolved_exe is not None:
            raw_details = self._backend.get_file_version_info(resolved_exe)
            for key in ("ProductVersion", "FileVersion"):
                val = raw_details.get(key)
                if val:
                    return AppVersionResult(
                        ok=True,
                        version=val,
                        source=f"pe_{key.lower()}",
                        app_path=str(resolved_exe),
                        raw_details=raw_details,
                        message=(
                            f"Detected Zelio Soft 2 version {val} "
                            f"from executable metadata ({key})."
                        ),
                    )

        pids = [p.pid for p in processes]
        window_titles = self._backend.get_window_titles(pids) if pids else []
        for title in window_titles:
            match = _VERSION_PATTERN.search(title)
            if match:
                return AppVersionResult(
                    ok=True,
                    version=match.group(1),
                    source="window_title",
                    app_path=str(resolved_exe) if resolved_exe else None,
                    raw_details={**raw_details, "window_title": title},
                    message=f"Detected Zelio Soft 2 version {match.group(1)} from window title.",
                )

        if resolved_exe is not None:
            folder_match = _VERSION_PATTERN.search(resolved_exe.parent.name)
            if folder_match:
                return AppVersionResult(
                    ok=True,
                    version=folder_match.group(1),
                    source="install_dir",
                    app_path=str(resolved_exe),
                    raw_details={**raw_details, "install_dir": resolved_exe.parent.name},
                    message=(
                        f"Detected Zelio Soft 2 version {folder_match.group(1)} from "
                        f"installation folder '{resolved_exe.parent.name}'."
                    ),
                )

        return AppVersionResult(
            ok=resolved_exe is not None,
            version=None,
            source=None,
            app_path=str(resolved_exe) if resolved_exe else None,
            raw_details=raw_details,
            message="Zelio Soft 2 version could not be determined from available sources.",
            error=(
                None
                if resolved_exe is not None
                else ToolErrorDetail(
                    code="application_not_found",
                    message="Zelio Soft 2 executable could not be found.",
                )
            ),
        )

    def launch(self, *, dry_run: bool = False, wait_for_window: bool = True) -> LaunchResult:
        """Launch Zelio Soft 2 safely if installed and not already running."""
        existing = self._find_running_processes()
        if existing:
            pids = [p.pid for p in existing]
            titles = self._backend.get_window_titles(pids)
            return LaunchResult(
                ok=True,
                launched=False,
                already_running=True,
                dry_run=dry_run,
                app_path=existing[0].exe_path or self._settings.configured_app_path_str(),
                pid=pids[0],
                window_title=titles[0] if titles else None,
                message=f"Zelio Soft 2 is already running (PID {pids[0]}).",
            )

        exe_path = self._settings.resolve_app_path()
        if exe_path is None:
            return LaunchResult(
                ok=False,
                launched=False,
                already_running=False,
                dry_run=dry_run,
                app_path=self._settings.configured_app_path_str(),
                message="Cannot launch Zelio Soft 2 because the executable was not found.",
                error=ToolErrorDetail(
                    code="application_not_found",
                    message="Set ZELIO_MCP_APP_PATH to a valid Zelio2.exe path.",
                ),
            )

        if dry_run:
            return LaunchResult(
                ok=True,
                launched=False,
                already_running=False,
                dry_run=True,
                app_path=str(exe_path),
                message=f"Dry run: would launch '{exe_path}'.",
            )

        try:
            pid = self._backend.launch_executable(exe_path)
        except ZelioMcpError as exc:
            return LaunchResult(
                ok=False,
                launched=False,
                app_path=str(exe_path),
                message=exc.message,
                error=ToolErrorDetail(code=exc.code, message=exc.message, details=exc.details),
            )

        window_title: str | None = None
        if wait_for_window:
            deadline = time.monotonic() + self._settings.launch_timeout_seconds
            while time.monotonic() < deadline:
                titles = self._backend.get_window_titles([pid])
                if titles:
                    window_title = titles[0]
                    break
                time.sleep(0.25)

        return LaunchResult(
            ok=True,
            launched=True,
            already_running=False,
            dry_run=False,
            app_path=str(exe_path),
            pid=pid,
            window_title=window_title,
            message=(
                f"Launched Zelio Soft 2 (PID {pid}, window='{window_title}')."
                if window_title
                else (
                    f"Launched Zelio Soft 2 (PID {pid}); "
                    "main window title not detected within timeout."
                )
            ),
        )

    def inspect_ui(
        self,
        *,
        max_depth: int | None = None,
        max_elements: int | None = None,
    ) -> InspectUiResult:
        """Inspect accessible UI controls of a running Zelio Soft 2 instance."""
        processes = self._find_running_processes()
        if not processes:
            return InspectUiResult(
                ok=False,
                running=False,
                message="Zelio Soft 2 is not running; cannot inspect UI.",
                error=ToolErrorDetail(
                    code="application_not_running",
                    message="Launch Zelio Soft 2 before calling zelio_inspect_ui.",
                ),
            )

        depth = (
            self._settings.ui_inspect_max_depth
            if max_depth is None
            else max(0, min(max_depth, 10))
        )
        limit = (
            self._settings.ui_inspect_max_elements
            if max_elements is None
            else max(1, min(max_elements, 500))
        )
        pids = [p.pid for p in processes]

        try:
            payload = self._backend.inspect_windows(
                pids,
                max_depth=depth,
                max_elements=limit,
            )
        except ZelioMcpError as exc:
            return InspectUiResult(
                ok=False,
                running=True,
                message=exc.message,
                error=ToolErrorDetail(code=exc.code, message=exc.message, details=exc.details),
            )
        except Exception as exc:
            logger.exception("Unexpected error during UI inspection")
            return InspectUiResult(
                ok=False,
                running=True,
                message=f"Unexpected error during UI inspection: {exc}",
                error=ToolErrorDetail(code="desktop_inspection_error", message=str(exc)),
            )

        warnings = list(payload.warnings or [])
        accessible_count = sum(1 for e in payload.elements if e.accessible)
        msg = (
            f"Inspected {len(payload.elements)} UI element(s) "
            f"({accessible_count} accessible, {payload.inaccessible_count} inaccessible) "
            f"using backend '{payload.backend_used}'."
            if payload.backend_used
            else "Zelio Soft 2 is running, but no accessible UI elements were found."
        )

        return InspectUiResult(
            ok=True,
            running=True,
            backend_used=payload.backend_used,
            window_title=payload.window_title,
            elements=payload.elements,
            total_inspected=len(payload.elements),
            inaccessible_count=payload.inaccessible_count,
            truncated=payload.truncated,
            warnings=warnings,
            message=msg,
        )

    def _find_running_processes(self) -> list[ProcessInfo]:
        return self._backend.find_processes(self._settings.process_names)

    def _resolve_screenshot_path(self, filename: str | None) -> Path:
        screenshot_root = self._settings.screenshot_dir.expanduser().resolve()
        if not filename:
            stamp = datetime.now(tz=UTC).strftime("%Y%m%d_%H%M%S")
            return screenshot_root / f"zelio_{stamp}.png"

        cleaned = filename.strip()
        if not cleaned.lower().endswith(".png"):
            cleaned += ".png"
        candidate = (screenshot_root / cleaned).resolve()
        if not candidate.is_relative_to(screenshot_root):
            raise SafetyPolicyError(
                "Screenshot filename escapes the configured screenshot directory.",
                details={"screenshot_dir": str(screenshot_root), "filename": filename},
            )
        return candidate

    def take_screenshot(
        self,
        *,
        filename: str | None = None,
        focus_first: bool = True,
    ) -> ScreenshotResult:
        """Capture a screenshot of the running Zelio Soft 2 main window."""
        processes = self._find_running_processes()
        if not processes:
            return ScreenshotResult(
                ok=False,
                captured=False,
                running=False,
                message="Zelio Soft 2 is not running; cannot capture screenshot.",
                error=ToolErrorDetail(
                    code="application_not_running",
                    message="Launch Zelio Soft 2 before calling zelio_take_screenshot.",
                ),
            )

        try:
            output_path = self._resolve_screenshot_path(filename)
            payload = self._backend.capture_window_screenshot(
                [p.pid for p in processes],
                output_path,
                focus_first=focus_first,
            )
            return ScreenshotResult(
                ok=True,
                captured=True,
                running=True,
                file_path=str(payload.file_path),
                width=payload.width,
                height=payload.height,
                window_title=payload.window_title,
                capture_method=payload.capture_method,
                warnings=payload.warnings,
                message=(
                    f"Captured Zelio Soft 2 screenshot ({payload.width}x{payload.height}) "
                    f"to '{payload.file_path}'."
                ),
            )
        except ZelioMcpError as exc:
            return ScreenshotResult(
                ok=False,
                captured=False,
                running=True,
                message=exc.message,
                error=ToolErrorDetail(code=exc.code, message=exc.message, details=exc.details),
            )
        except Exception as exc:
            logger.exception("Unexpected error during screenshot capture")
            return ScreenshotResult(
                ok=False,
                captured=False,
                running=True,
                message=f"Unexpected error during screenshot capture: {exc}",
                error=ToolErrorDetail(code="screenshot_failed", message=str(exc)),
            )

    def focus_window(self) -> FocusWindowResult:
        """Focus and restore (if minimized) the running Zelio Soft 2 main window."""
        processes = self._find_running_processes()
        if not processes:
            return FocusWindowResult(
                ok=False,
                focused=False,
                running=False,
                message="Zelio Soft 2 is not running; cannot focus window.",
                error=ToolErrorDetail(
                    code="application_not_running",
                    message="Launch Zelio Soft 2 before calling zelio_focus_window.",
                ),
            )

        try:
            backend_used, title = self._backend.focus_window([p.pid for p in processes])
            return FocusWindowResult(
                ok=True,
                focused=True,
                running=True,
                window_title=title,
                backend_used=backend_used,
                message=(
                    f"Focused Zelio Soft 2 window '{title or '<untitled>'}' "
                    f"via {backend_used}."
                ),
            )
        except ZelioMcpError as exc:
            return FocusWindowResult(
                ok=False,
                focused=False,
                running=True,
                message=exc.message,
                error=ToolErrorDetail(code=exc.code, message=exc.message, details=exc.details),
            )

    @staticmethod
    def _is_potentially_destructive(selector: ControlSelector) -> bool:
        haystack = " ".join(
            part for part in (selector.name, selector.menu_path, selector.automation_id) if part
        ).lower()
        return any(word in haystack for word in _DESTRUCTIVE_KEYWORDS)

    def invoke_control(
        self,
        *,
        name: str | None = None,
        automation_id: str | None = None,
        control_type: str | None = None,
        class_name: str | None = None,
        menu_path: str | None = None,
        index: int = 0,
        action: Literal["click", "invoke", "menu_select"] = "click",
        dry_run: bool = False,
        confirm: bool = False,
        allow_destructive: bool = False,
    ) -> GuiActionResult:
        """Safely locate and (with confirmation) interact with a Zelio Soft 2 control."""
        processes = self._find_running_processes()
        if not processes:
            return GuiActionResult(
                ok=False,
                executed=False,
                dry_run=dry_run,
                running=False,
                action=action,
                message="Zelio Soft 2 is not running; cannot interact with UI.",
                error=ToolErrorDetail(
                    code="application_not_running",
                    message="Launch Zelio Soft 2 before calling zelio_invoke_control.",
                ),
            )

        selector = ControlSelector(
            name=name,
            automation_id=automation_id,
            control_type=control_type,
            class_name=class_name,
            menu_path=menu_path,
            index=index,
        )

        if self._is_potentially_destructive(selector) and not allow_destructive and not dry_run:
            return GuiActionResult(
                ok=False,
                executed=False,
                dry_run=False,
                confirmation_required=True,
                running=True,
                action=action,
                message=(
                    "Action looks potentially destructive (e.g., save/close/delete/transfer). "
                    "Set allow_destructive=True and confirm=True to proceed."
                ),
                error=ToolErrorDetail(
                    code="safety_policy_error",
                    message="Potentially destructive GUI action blocked by default.",
                ),
            )

        effective_dry_run = dry_run or not confirm
        try:
            payload = self._backend.invoke_control(
                [p.pid for p in processes],
                selector,
                action=action,
                dry_run=effective_dry_run,
            )
        except ZelioMcpError as exc:
            return GuiActionResult(
                ok=False,
                executed=False,
                dry_run=dry_run,
                running=True,
                action=action,
                message=exc.message,
                error=ToolErrorDetail(code=exc.code, message=exc.message, details=exc.details),
            )

        if dry_run:
            msg = "Dry run: matched target control without executing GUI action."
        elif not confirm:
            msg = (
                "Target control verified. Re-run with confirm=True to execute "
                f"'{action}' on this control."
            )
        else:
            msg = f"Executed '{action}' on Zelio Soft 2 control via {payload.backend_used}."

        return GuiActionResult(
            ok=True,
            executed=payload.executed,
            dry_run=dry_run,
            confirmation_required=not confirm and not dry_run,
            running=True,
            window_title=payload.window_title,
            backend_used=payload.backend_used,
            action=action,
            matched_control=payload.matched_control,
            warnings=payload.warnings,
            message=msg,
        )
