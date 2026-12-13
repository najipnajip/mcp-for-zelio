"""Test fixtures and mock desktop backend for offline unit tests."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from zelio_mcp.core.exceptions import DesktopInspectionError
from zelio_mcp.core.models import UiElementInfo
from zelio_mcp.desktop.protocols import (
    ControlSelector,
    GuiActionPayload,
    ProcessInfo,
    ScreenshotPayload,
    UiInspectionPayload,
)


@dataclass
class MockDesktopBackend:
    """Configurable in-memory DesktopBackend for testing without Zelio Soft 2."""

    processes: list[ProcessInfo] = field(default_factory=list)
    window_titles_by_pid: dict[int, list[str]] = field(default_factory=dict)
    file_version_info: dict[str, str] = field(default_factory=dict)
    launch_pid: int = 4242
    launch_error: str | None = None
    launched_paths: list[Path] = field(default_factory=list)
    inspection_payload: UiInspectionPayload | None = None
    inspection_error: str | None = None
    screenshot_error: str | None = None
    focus_error: str | None = None
    invoke_error: str | None = None
    captured_screenshots: list[Path] = field(default_factory=list)
    focused_pids: list[list[int]] = field(default_factory=list)
    invoked_selectors: list[tuple[ControlSelector, str, bool]] = field(default_factory=list)

    def find_processes(self, process_names: list[str]) -> list[ProcessInfo]:
        targets = {name.lower() for name in process_names}
        return [p for p in self.processes if p.name.lower() in targets]

    def get_window_titles(self, pids: list[int]) -> list[str]:
        titles: list[str] = []
        for pid in pids:
            for title in self.window_titles_by_pid.get(pid, []):
                if title not in titles:
                    titles.append(title)
        return titles

    def get_file_version_info(self, exe_path: Path) -> dict[str, str]:
        return dict(self.file_version_info)

    def launch_executable(self, exe_path: Path) -> int:
        if self.launch_error:
            raise DesktopInspectionError(self.launch_error)
        self.launched_paths.append(exe_path)
        self.processes.append(
            ProcessInfo(pid=self.launch_pid, name=exe_path.name, exe_path=str(exe_path))
        )
        return self.launch_pid

    def inspect_windows(
        self,
        pids: list[int],
        *,
        max_depth: int,
        max_elements: int,
    ) -> UiInspectionPayload:
        if self.inspection_error:
            raise DesktopInspectionError(self.inspection_error)
        if self.inspection_payload is not None:
            elements = self.inspection_payload.elements[:max_elements]
            truncated = self.inspection_payload.truncated or (
                len(self.inspection_payload.elements) > max_elements
            )
            return UiInspectionPayload(
                backend_used=self.inspection_payload.backend_used,
                window_title=self.inspection_payload.window_title,
                elements=elements,
                inaccessible_count=sum(1 for e in elements if not e.accessible),
                truncated=truncated,
                warnings=list(self.inspection_payload.warnings or []),
            )
        return UiInspectionPayload(
            backend_used="uia",
            window_title="ZelioSoft 2",
            elements=[
                UiElementInfo(
                    name="ZelioSoft 2",
                    control_type="Window",
                    depth=0,
                    accessible=True,
                ),
                UiElementInfo(
                    name="Workspace",
                    control_type="Pane",
                    automation_id="59648",
                    depth=1,
                    accessible=False,
                    inaccessible_reason="Custom MDI canvas does not expose ladder nodes.",
                ),
            ],
            inaccessible_count=1,
            truncated=False,
            warnings=[],
        )

    def capture_window_screenshot(
        self,
        pids: list[int],
        output_path: Path,
        *,
        focus_first: bool = True,
    ) -> ScreenshotPayload:
        if self.screenshot_error:
            raise DesktopInspectionError(self.screenshot_error)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        # Minimal valid 1x1 PNG header bytes for offline testing.
        output_path.write_bytes(
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc```\x00\x00"
            b"\x00\x04\x00\x01\xf6\x178U\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        self.captured_screenshots.append(output_path)
        titles = self.get_window_titles(pids)
        return ScreenshotPayload(
            file_path=output_path,
            width=800,
            height=600,
            window_title=titles[0] if titles else "ZelioSoft 2",
            capture_method="mock_capture",
            warnings=[],
        )

    def focus_window(self, pids: list[int]) -> tuple[str, str | None]:
        if self.focus_error:
            raise DesktopInspectionError(self.focus_error)
        self.focused_pids.append(list(pids))
        titles = self.get_window_titles(pids)
        return "uia", (titles[0] if titles else "ZelioSoft 2")

    def invoke_control(
        self,
        pids: list[int],
        selector: ControlSelector,
        *,
        action: Literal["click", "invoke", "menu_select"] = "click",
        dry_run: bool = False,
    ) -> GuiActionPayload:
        if self.invoke_error:
            raise DesktopInspectionError(self.invoke_error)
        self.invoked_selectors.append((selector, action, dry_run))
        titles = self.get_window_titles(pids)
        matched = UiElementInfo(
            name=selector.name or selector.menu_path or "Button1",
            control_type=selector.control_type or "Button",
            automation_id=selector.automation_id,
            class_name=selector.class_name,
            depth=1,
            accessible=True,
        )
        return GuiActionPayload(
            executed=not dry_run,
            backend_used="uia",
            window_title=titles[0] if titles else "ZelioSoft 2",
            matched_control=matched,
            warnings=[],
        )
