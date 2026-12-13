"""Windows implementation of DesktopBackend using psutil, pywin32, and pywinauto."""

from __future__ import annotations

import logging
import subprocess
from collections import deque
from pathlib import Path
from typing import Any, Literal

import psutil

from zelio_mcp.core.exceptions import (
    ApplicationNotFoundError,
    DesktopInspectionError,
)
from zelio_mcp.core.models import UiElementInfo
from zelio_mcp.desktop.protocols import (
    ControlSelector,
    GuiActionPayload,
    ProcessInfo,
    ScreenshotPayload,
    UiInspectionPayload,
)

logger = logging.getLogger("zelio_mcp.desktop.win32")

_IGNORED_WINDOW_CLASSES = {
    "GDI+ Hook Window Class",
    "IME",
    "MSCTFIME UI",
    "tooltips_class32",
}


class WindowsDesktopBackend:
    """Windows desktop backend backed by psutil, pywin32, and pywinauto."""

    def find_processes(self, process_names: list[str]) -> list[ProcessInfo]:
        targets = {name.lower() for name in process_names}
        matches: list[ProcessInfo] = []
        for proc in psutil.process_iter(["pid", "name", "exe"]):
            try:
                name = proc.info.get("name") or ""
                if name.lower() in targets:
                    matches.append(
                        ProcessInfo(
                            pid=int(proc.info["pid"]),
                            name=name,
                            exe_path=proc.info.get("exe"),
                        )
                    )
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
        return matches

    def get_window_titles(self, pids: list[int]) -> list[str]:
        if not pids:
            return []
        titles: list[str] = []
        for backend_name in ("uia", "win32"):
            try:
                for win in self._get_app_windows(backend_name, pids):
                    title = self._safe_text(win)
                    if title and title not in titles:
                        titles.append(title)
                if titles:
                    return titles
            except Exception as exc:
                logger.debug("Window title lookup failed on backend=%s: %s", backend_name, exc)
        return titles

    def _get_app_windows(self, backend_name: str, pids: list[int]) -> list[Any]:
        from pywinauto import Desktop

        pid_set = set(pids)
        desktop = Desktop(backend=backend_name)
        candidates: list[tuple[int, int, Any]] = []
        for win in desktop.windows():
            if self._safe_pid(win) not in pid_set:
                continue
            cls_name = self._safe_call(win.class_name) or ""
            if cls_name in _IGNORED_WINDOW_CLASSES:
                continue
            if not self._safe_call(win.is_visible):
                continue
            rect = self._safe_call(win.rectangle)
            area = 0
            if rect is not None:
                width = max(0, int(rect.right) - int(rect.left))
                height = max(0, int(rect.bottom) - int(rect.top))
                if width <= 20 or height <= 20:
                    continue
                area = width * height
            title_len = len(self._safe_text(win) or "")
            candidates.append((area, title_len, win))

        candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return [item[2] for item in candidates]

    def get_file_version_info(self, exe_path: Path) -> dict[str, str]:
        if not exe_path.is_file():
            return {}
        info: dict[str, str] = {}
        try:
            import win32api

            fixed_info = win32api.GetFileVersionInfo(str(exe_path), "\\")
            ms = fixed_info.get("FileVersionMS")
            ls = fixed_info.get("FileVersionLS")
            if ms is not None and ls is not None:
                file_ver = (
                    f"{win32api.HIWORD(ms)}.{win32api.LOWORD(ms)}."
                    f"{win32api.HIWORD(ls)}.{win32api.LOWORD(ls)}"
                )
                if file_ver != "0.0.0.0":
                    info["FileVersion"] = file_ver

            p_ms = fixed_info.get("ProductVersionMS")
            p_ls = fixed_info.get("ProductVersionLS")
            if p_ms is not None and p_ls is not None:
                prod_ver = (
                    f"{win32api.HIWORD(p_ms)}.{win32api.LOWORD(p_ms)}."
                    f"{win32api.HIWORD(p_ls)}.{win32api.LOWORD(p_ls)}"
                )
                if prod_ver != "0.0.0.0":
                    info["ProductVersion"] = prod_ver

            translations = win32api.GetFileVersionInfo(
                str(exe_path), "\\VarFileInfo\\Translation"
            )
            for lang, codepage in translations or []:
                prefix = f"\\StringFileInfo\\{lang:04X}{codepage:04X}\\"
                for key in ("ProductName", "ProductVersion", "FileVersion", "CompanyName"):
                    try:
                        val = win32api.GetFileVersionInfo(str(exe_path), prefix + key)
                        if isinstance(val, str) and val.strip():
                            info.setdefault(key, val.strip())
                    except Exception:
                        continue
        except Exception as exc:
            logger.debug("Could not read PE version info for %s: %s", exe_path, exc)
        return info

    def launch_executable(self, exe_path: Path) -> int:
        if not exe_path.is_file():
            raise ApplicationNotFoundError(
                f"Executable not found: {exe_path}",
                details={"exe_path": str(exe_path)},
            )
        try:
            creationflags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
                subprocess, "CREATE_NEW_PROCESS_GROUP", 0
            )
            process = subprocess.Popen(
                [str(exe_path)],
                cwd=str(exe_path.parent),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creationflags,
            )
            return int(process.pid)
        except OSError as exc:
            raise DesktopInspectionError(
                f"Failed to launch executable: {exc}",
                details={"exe_path": str(exe_path)},
            ) from exc

    def inspect_windows(
        self,
        pids: list[int],
        *,
        max_depth: int,
        max_elements: int,
    ) -> UiInspectionPayload:
        if not pids:
            return UiInspectionPayload(
                backend_used=None,
                window_title=None,
                elements=[],
                inaccessible_count=0,
                truncated=False,
                warnings=["No running process PIDs supplied."],
            )

        warnings: list[str] = []
        last_error: str | None = None

        for backend_name in ("uia", "win32"):
            try:
                payload = self._inspect_with_backend(
                    backend_name,
                    pids,
                    max_depth=max_depth,
                    max_elements=max_elements,
                )
                if payload.elements:
                    if backend_name == "win32":
                        warnings.append(
                            "UIA returned no accessible controls; fell back to Win32 backend."
                        )
                    payload.warnings = warnings + (payload.warnings or [])
                    return payload
                warnings.append(f"Backend '{backend_name}' found no accessible elements.")
            except Exception as exc:
                last_error = f"{backend_name}: {exc}"
                warnings.append(f"Backend '{backend_name}' inspection error: {exc}")
                logger.debug("UI inspection error (%s): %s", backend_name, exc)

        if last_error and not warnings:
            warnings.append(last_error)

        return UiInspectionPayload(
            backend_used=None,
            window_title=None,
            elements=[],
            inaccessible_count=0,
            truncated=False,
            warnings=warnings,
        )

    def _inspect_with_backend(
        self,
        backend_name: str,
        pids: list[int],
        *,
        max_depth: int,
        max_elements: int,
    ) -> UiInspectionPayload:
        top_windows = self._get_app_windows(backend_name, pids)
        if not top_windows:
            return UiInspectionPayload(
                backend_used=backend_name,
                window_title=None,
                elements=[],
                inaccessible_count=0,
                truncated=False,
                warnings=[f"No visible top-level windows matched PIDs {sorted(set(pids))}."],
            )

        root_window = top_windows[0]
        root_title = self._safe_text(root_window)

        elements: list[UiElementInfo] = []
        inaccessible_count = 0
        truncated = False
        warnings: list[str] = []

        queue: deque[tuple[Any, int]] = deque((w, 0) for w in top_windows)
        while queue:
            if len(elements) >= max_elements:
                truncated = True
                warnings.append(
                    f"Output truncated after reaching max_elements={max_elements}."
                )
                break

            ctrl, depth = queue.popleft()
            elem_info = self._extract_element_info(ctrl, depth=depth)
            if not elem_info.accessible:
                inaccessible_count += 1
            elements.append(elem_info)

            if depth < max_depth:
                try:
                    children = ctrl.children()
                except Exception as exc:
                    inaccessible_count += 1
                    elements.append(
                        UiElementInfo(
                            name="<inaccessible children>",
                            depth=depth + 1,
                            accessible=False,
                            inaccessible_reason=str(exc),
                        )
                    )
                    continue
                for child in children:
                    queue.append((child, depth + 1))

        return UiInspectionPayload(
            backend_used=backend_name,
            window_title=root_title,
            elements=elements,
            inaccessible_count=inaccessible_count,
            truncated=truncated,
            warnings=warnings,
        )

    @staticmethod
    def _safe_call(fn: Any) -> Any:
        try:
            return fn()
        except Exception:
            return None

    @classmethod
    def _safe_pid(cls, ctrl: Any) -> int | None:
        val = cls._safe_call(ctrl.process_id)
        return int(val) if val is not None else None

    @classmethod
    def _safe_text(cls, ctrl: Any) -> str | None:
        text = cls._safe_call(ctrl.window_text)
        return text.strip() if isinstance(text, str) and text.strip() else None

    @classmethod
    def _extract_element_info(cls, ctrl: Any, *, depth: int) -> UiElementInfo:
        try:
            info = ctrl.element_info
            name = getattr(info, "name", None) or cls._safe_text(ctrl)
            control_type = getattr(info, "control_type", None)
            automation_id = getattr(info, "automation_id", None)
            class_name = getattr(info, "class_name", None)

            rect = cls._safe_call(ctrl.rectangle)
            rect_dict = (
                {
                    "left": int(rect.left),
                    "top": int(rect.top),
                    "right": int(rect.right),
                    "bottom": int(rect.bottom),
                }
                if rect is not None
                else None
            )

            enabled = cls._safe_call(ctrl.is_enabled)
            visible = cls._safe_call(ctrl.is_visible)

            return UiElementInfo(
                name=name,
                control_type=str(control_type) if control_type else None,
                automation_id=str(automation_id) if automation_id else None,
                class_name=str(class_name) if class_name else None,
                rectangle=rect_dict,
                is_enabled=bool(enabled) if enabled is not None else None,
                is_visible=bool(visible) if visible is not None else None,
                depth=depth,
                accessible=True,
            )
        except Exception as exc:
            return UiElementInfo(
                depth=depth,
                accessible=False,
                inaccessible_reason=str(exc),
            )

    def _find_target_window(
        self,
        pids: list[int],
        *,
        backends: tuple[str, ...] = ("uia", "win32"),
    ) -> tuple[str, Any, str | None]:
        for backend_name in backends:
            try:
                matches = self._get_app_windows(backend_name, pids)
                if matches:
                    target = matches[0]
                    return backend_name, target, self._safe_text(target)
            except Exception as exc:
                logger.debug("Target window lookup failed (%s): %s", backend_name, exc)

        raise DesktopInspectionError(
            "No visible top-level window found for the running Zelio Soft 2 process.",
            details={"pids": pids},
        )

    def _activate_window(self, win: Any) -> None:
        if self._safe_call(getattr(win, "is_minimized", lambda: False)):
            self._safe_call(win.restore)
        win.set_focus()

    def focus_window(self, pids: list[int]) -> tuple[str, str | None]:
        backend_name, win, title = self._find_target_window(pids)
        try:
            self._activate_window(win)
            return backend_name, title
        except Exception as exc:
            raise DesktopInspectionError(
                f"Failed to focus Zelio Soft 2 window: {exc}",
                details={"backend": backend_name, "window_title": title},
            ) from exc

    def capture_window_screenshot(
        self,
        pids: list[int],
        output_path: Path,
        *,
        focus_first: bool = True,
    ) -> ScreenshotPayload:
        from PIL import ImageGrab

        _, win, title = self._find_target_window(pids, backends=("win32", "uia"))
        warnings: list[str] = []

        if focus_first:
            try:
                self._activate_window(win)
            except Exception as exc:
                warnings.append(f"Could not bring window to focus before capture: {exc}")

        output_path.parent.mkdir(parents=True, exist_ok=True)

        image = None
        capture_method = "pywinauto_capture_as_image"
        try:
            image = win.capture_as_image()
        except Exception as exc:
            warnings.append(f"Window bitmap capture fell back to screen region grab: {exc}")
            capture_method = "pillow_imagegrab_bbox"
            rect = self._safe_call(win.rectangle)
            if rect is None:
                raise DesktopInspectionError(
                    "Unable to determine window bounding rectangle for screenshot.",
                    details={"window_title": title},
                ) from exc
            bbox = (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))
            image = ImageGrab.grab(bbox=bbox)

        if image is None:
            raise DesktopInspectionError(
                "Screenshot capture returned no image data.",
                details={"window_title": title},
            )

        image.save(output_path, format="PNG")
        return ScreenshotPayload(
            file_path=output_path,
            width=int(image.width),
            height=int(image.height),
            window_title=title,
            capture_method=capture_method,
            warnings=warnings,
        )

    def invoke_control(
        self,
        pids: list[int],
        selector: ControlSelector,
        *,
        action: Literal["click", "invoke", "menu_select"] = "click",
        dry_run: bool = False,
    ) -> GuiActionPayload:
        warnings: list[str] = []

        if action == "menu_select":
            if not selector.menu_path:
                raise DesktopInspectionError(
                    "menu_path is required when action='menu_select'."
                )
            backend_name, win, title = self._find_target_window(pids, backends=("win32", "uia"))
            matched = UiElementInfo(
                name=selector.menu_path,
                control_type="MenuItem",
                depth=0,
                accessible=True,
            )
            if dry_run:
                return GuiActionPayload(
                    executed=False,
                    backend_used=backend_name,
                    window_title=title,
                    matched_control=matched,
                    warnings=warnings,
                )
            try:
                self._activate_window(win)
                win.menu_select(selector.menu_path)
                return GuiActionPayload(
                    executed=True,
                    backend_used=backend_name,
                    window_title=title,
                    matched_control=matched,
                    warnings=warnings,
                )
            except Exception as exc:
                raise DesktopInspectionError(
                    f"Menu selection '{selector.menu_path}' failed: {exc}",
                    details={"backend": backend_name, "window_title": title},
                ) from exc

        backend_name, win, title = self._find_target_window(pids, backends=("uia", "win32"))
        ctrl = self._locate_matching_control(win, selector)
        if ctrl is None and backend_name != "win32":
            try:
                backend_name, win, title = self._find_target_window(pids, backends=("win32",))
                ctrl = self._locate_matching_control(win, selector)
                if ctrl is not None:
                    warnings.append("Control matched via Win32 fallback backend.")
            except DesktopInspectionError:
                pass

        if ctrl is None:
            raise DesktopInspectionError(
                "No UI control matched the provided selector.",
                details={
                    "name": selector.name,
                    "automation_id": selector.automation_id,
                    "control_type": selector.control_type,
                    "class_name": selector.class_name,
                    "index": selector.index,
                },
            )

        matched_info = self._extract_element_info(ctrl, depth=1)
        if dry_run:
            return GuiActionPayload(
                executed=False,
                backend_used=backend_name,
                window_title=title,
                matched_control=matched_info,
                warnings=warnings,
            )

        try:
            self._activate_window(win)
            if action == "invoke" and hasattr(ctrl, "invoke"):
                ctrl.invoke()
            else:
                ctrl.click_input()
        except Exception as exc:
            raise DesktopInspectionError(
                f"Failed to {action} matched control: {exc}",
                details={"backend": backend_name, "control": matched_info.model_dump()},
            ) from exc

        return GuiActionPayload(
            executed=True,
            backend_used=backend_name,
            window_title=title,
            matched_control=matched_info,
            warnings=warnings,
        )

    def _locate_matching_control(self, win: Any, selector: ControlSelector) -> Any | None:
        if not any(
            [
                selector.name,
                selector.automation_id,
                selector.control_type,
                selector.class_name,
            ]
        ):
            raise DesktopInspectionError(
                "At least one selector field (name, automation_id, control_type, or class_name) "
                "is required."
            )

        try:
            descendants = win.descendants()
        except Exception:
            descendants = []

        matches: list[Any] = []
        for ctrl in descendants:
            info = self._extract_element_info(ctrl, depth=1)
            if not info.accessible:
                continue
            if selector.automation_id and info.automation_id != selector.automation_id:
                continue
            if selector.name and (info.name or "").lower() != selector.name.lower():
                continue
            if (
                selector.control_type
                and (info.control_type or "").lower() != selector.control_type.lower()
            ):
                continue
            if (
                selector.class_name
                and (info.class_name or "").lower() != selector.class_name.lower()
            ):
                continue
            matches.append(ctrl)

        if 0 <= selector.index < len(matches):
            return matches[selector.index]
        return None
