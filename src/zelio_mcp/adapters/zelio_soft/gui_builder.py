"""Automated GUI Ladder builder for Zelio Soft 2 (verified on V5.4.2)."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field

from zelio_mcp.adapters.zelio_soft.adapter import ZelioSoftAdapter
from zelio_mcp.config import ZelioMcpSettings
from zelio_mcp.core.exceptions import DesktopInspectionError
from zelio_mcp.core.models import ToolErrorDetail
from zelio_mcp.ladder.ir import (
    CounterElement,
    LadderElement,
    LadderProjectIR,
    NormallyClosedContact,
    NormallyOpenContact,
    ParallelBranchElement,
    TimerElement,
)
from zelio_mcp.projects.manager import ProjectManager
from zelio_mcp.validators.ladder_validator import ValidationResult, validate_ladder_ir

logger = logging.getLogger("zelio_mcp.adapters.zelio_soft.gui_builder")

_TOOLBAR_IDS: dict[str, str] = {
    "I": "32960",
    "Z": "32961",
    "M": "32962",
    "Q": "32963",
    "T": "32964",
    "C": "32965",
}


@dataclass(frozen=True)
class ZelioGridGeometry:
    """Relative pixel geometry for AfxFrameOrView140 (100% zoom baseline 1889x789)."""

    baseline_width: int = 1889
    baseline_height: int = 789
    header_height: int = 23
    first_wire_y_offset: int = 53
    row_pitch: int = 105
    visible_rows: int = 7
    scroll_step_units: int = 70
    col_x_offsets: tuple[int, ...] = (160, 385, 610, 835, 1060)
    coil_x_offset: int = 1280
    comment_x_offset: int = 1550
    # Vertical border x-offsets between Contact (col) and (col + 1) for parallel OR links.
    vertical_border_offsets: tuple[int, ...] = (285, 510, 735, 960, 1185)

    def scale_x(self, rect_width: int, offset_x: int) -> int:
        return round(offset_x * (rect_width / self.baseline_width))

    def scale_y(self, rect_height: int, offset_y: int) -> int:
        return round(offset_y * (rect_height / self.baseline_height))

    def cell_xy(
        self,
        left: int,
        top: int,
        width: int,
        height: int,
        row: int,
        col: int,
        *,
        viewport_top_row: int = 1,
    ) -> tuple[int, int]:
        vis_row = row - viewport_top_row + 1
        if not (1 <= vis_row <= self.visible_rows):
            raise DesktopInspectionError(
                f"Grid row {row} is outside visible viewport "
                f"({viewport_top_row}..{viewport_top_row + self.visible_rows - 1})."
            )
        if col == 7:
            x_off = self.comment_x_offset
        elif col == 6:
            x_off = self.coil_x_offset
        else:
            x_off = self.col_x_offsets[col - 1]
        y_off = self.first_wire_y_offset + (vis_row - 1) * self.row_pitch
        return left + self.scale_x(width, x_off), top + self.scale_y(height, y_off)

    def vertical_link_xy(
        self,
        left: int,
        top: int,
        width: int,
        height: int,
        top_row: int,
        after_col: int,
        *,
        viewport_top_row: int = 1,
    ) -> tuple[int, int]:
        vis_top_row = top_row - viewport_top_row + 1
        if not (1 <= vis_top_row < self.visible_rows):
            raise DesktopInspectionError(
                f"Vertical OR link rows {top_row}..{top_row + 1} outside visible viewport "
                f"({viewport_top_row}..{viewport_top_row + self.visible_rows - 1})."
            )
        x_off = self.vertical_border_offsets[after_col - 1]
        y_off = self.first_wire_y_offset + (vis_top_row - 1) * self.row_pitch + 58
        return left + self.scale_x(width, x_off), top + self.scale_y(height, y_off)


class GridOperation(BaseModel):
    """Single compiled GUI action on the Zelio Soft 2 Ladder grid."""

    op: Literal[
        "place_contact",
        "set_nc",
        "place_coil",
        "set_comment",
        "configure_timer",
        "configure_counter",
        "wire_h",
        "wire_v",
    ]
    row: int
    col: int
    address: str | None = None
    coil_mode: str | None = None
    comment: str | None = None
    preset_ms: int | None = None
    preset: int | None = None
    block_mode: str | None = None
    note: str | None = None


class GuiBuildResult(BaseModel):
    """Structured output returned by `zelio_build_in_gui`."""

    ok: bool = True
    executed: bool = False
    dry_run: bool = False
    confirmation_required: bool = False
    module_reference: str
    rows_used: int = 0
    operations: list[GridOperation] = Field(default_factory=list)
    consistency_checked: bool = False
    consistency_ok: bool | None = None
    consistency_issues: list[str] = Field(default_factory=list)
    saved_zm2_path: str | None = None
    saved_size_bytes: int | None = None
    screenshot_path: str | None = None
    backup_path: str | None = None
    validation: ValidationResult
    warnings: list[str] = Field(default_factory=list)
    message: str
    error: ToolErrorDetail | None = None


class GuiLadderDriver(Protocol):
    """Testable driver abstraction for driving Zelio Soft 2 Ladder editor."""

    def open_editor_for_module(self, module_reference: str) -> tuple[int, int, int, int]:
        """Open a new Ladder project and return grid (left, top, width, height)."""

    def scroll_to_row(self, top_row: int) -> int:
        """Scroll grid so `top_row` is at the top of viewport and return actual top row."""

    def drag_palette_element(
        self,
        *,
        prefix: str,
        index: int,
        role: Literal["contact", "coil", "set_coil", "reset_coil", "timer", "counter"],
        dest_x: int,
        dest_y: int,
    ) -> None:
        """Drag an element from the bottom toolbar FctWnd popup to (dest_x, dest_y)."""

    def set_contact_normally_closed(self, cell_x: int, cell_y: int) -> None:
        """Convert an already-placed contact at (cell_x, cell_y) to Normally Closed."""

    def click_point(self, x: int, y: int) -> None:
        """Click a horizontal or vertical wire segment inside the verified grid."""

    def configure_timer(
        self,
        cell_x: int,
        cell_y: int,
        *,
        mode: str,
        preset_ms: int,
    ) -> None:
        """Open Timer Parameters window and configure mode and preset duration."""

    def configure_counter(
        self,
        cell_x: int,
        cell_y: int,
        *,
        mode: str,
        preset: int,
    ) -> None:
        """Open Counters Parameters window and configure preset pulse count."""

    def set_row_comment(self, cell_x: int, cell_y: int, comment: str) -> None:
        """Write a rung comment into the Comment column for the target row."""

    def run_consistency_check(self) -> tuple[bool, list[str]]:
        """Trigger Program consistency check and return (passed, issues_found)."""

    def save_project_as(self, target_path: Path) -> None:
        """Save the active project to target_path via File -> Save As..."""


def _parse_address(address: str) -> tuple[str, int]:
    norm = address.strip().upper()
    return norm[0], int(norm[1:])


def _palette_coords(
    prefix: str,
    index: int,
    role: Literal["contact", "coil", "set_coil", "reset_coil", "timer", "counter"],
    rect_left: int,
    rect_top: int,
) -> tuple[int, int]:
    """Compute (x, y) inside the Win32 FctWnd popup for an address and role."""
    col_offset = 0
    row_in_col = index

    if prefix == "M":
        if index > 28:
            col_offset = 360
            row_in_col = index - 28
    elif prefix == "T":
        if index > 14:
            col_offset = 300
            row_in_col = index - 14
    elif prefix == "C" and index > 14:
        col_offset = 330
        row_in_col = index - 14

    if role == "contact":
        rel_x = 55
    elif role in {"coil", "timer", "counter"}:
        rel_x = 106
    elif role == "set_coil":
        rel_x = 163
    elif role == "reset_coil":
        if prefix == "T":
            rel_x = 138
        elif prefix == "C":
            rel_x = 168
        else:
            rel_x = 194
    else:
        rel_x = 55

    sy = rect_top + 32 + (row_in_col - 1) * 21
    sx = rect_left + col_offset + rel_x
    return sx, sy


class Win32GuiLadderDriver:
    """Real Windows driver using pywinauto (UIA/Win32) + pyautogui."""

    def __init__(self, pid: int) -> None:
        self._pid = pid

    def _get_uia_main(self) -> Any:
        from pywinauto import Desktop

        desktop = Desktop(backend="uia")
        for win in desktop.windows(process=self._pid):
            try:
                if win.is_visible():
                    r = win.rectangle()
                    if r.width() > 300 and r.height() > 200:
                        return win
            except Exception:
                continue
        raise DesktopInspectionError("ZelioSoft 2 main window not found.")

    def _get_w32_main(self, *, context: str) -> Any:
        from pywinauto import Desktop

        d32 = Desktop(backend="win32")
        w32 = next(
            (
                w
                for w in d32.windows(process=self._pid)
                if w.is_visible() and "ZelioSoft" in (w.window_text() or "")
            ),
            None,
        )
        if w32 is None:
            raise DesktopInspectionError(f"Main Win32 window not found for {context}.")
        return w32

    def _find_aid(self, main: Any, aid: str) -> Any:
        for ch in main.descendants():
            try:
                if getattr(ch.element_info, "automation_id", None) == aid:
                    return ch
            except Exception:
                continue
        return None

    def _trigger_new_program_wizard(self, main: Any) -> Any:
        """Open Module selection from Welcome modal (57600) or Ctrl+N when editor is open."""
        import pyautogui
        from pywinauto import Desktop

        if self._find_aid(main, "8319") is not None:
            return main

        # On startup, Zelio Soft 2 shows a #32770 Welcome modal containing '57600'.
        d_uia = Desktop(backend="uia")
        welcome_btn = None
        for win in d_uia.windows(process=self._pid):
            try:
                for ch in win.descendants():
                    ei = ch.element_info
                    if getattr(ei, "class_name", None) == "#32770":
                        btn = self._find_aid(ch, "57600")
                        if btn is not None and btn.is_enabled():
                            welcome_btn = btn
                            break
                if welcome_btn is not None:
                    break
            except Exception:
                continue

        if welcome_btn is not None:
            welcome_btn.invoke()
            time.sleep(1.0)
            main = self._get_uia_main()
            if self._find_aid(main, "8319") is not None:
                return main

        # Fallback when an editor is already open (or Welcome was dismissed): Ctrl+N.
        main.set_focus()
        time.sleep(0.2)
        pyautogui.hotkey("ctrl", "n")
        time.sleep(0.75)

        main = self._get_uia_main()
        # Dismiss "Save changes to ...?" (#32770 with IDYES=6 and IDNO=7) via IDNO (7).
        for ch in main.descendants():
            if getattr(ch.element_info, "class_name", None) == "#32770":
                yes_btn = self._find_aid(ch, "6")
                no_btn = self._find_aid(ch, "7")
                if yes_btn is not None and no_btn is not None:
                    no_btn.invoke()
                    time.sleep(1.0)
                    main = self._get_uia_main()
                    break

        if self._find_aid(main, "8319") is not None:
            return main

        time.sleep(0.8)
        main = self._get_uia_main()
        if self._find_aid(main, "8319") is None:
            raise DesktopInspectionError(
                "Could not open Module selection wizard "
                "(neither Welcome 57600 nor Ctrl+N succeeded)."
            )
        return main

    def open_editor_for_module(self, module_reference: str) -> tuple[int, int, int, int]:
        main = self._get_uia_main()
        main.set_focus()
        time.sleep(0.2)
        main = self._trigger_new_program_wizard(main)

        # Search categories 50000..50005 for matching module reference.
        selected = False
        target_upper = module_reference.strip().upper()
        for cat_id in ("50000", "50001", "50002", "50003", "50004", "50005"):
            cat_btn = self._find_aid(main, cat_id)
            if cat_btn is None:
                continue
            cat_btn.click_input()
            time.sleep(0.35)
            lv = self._find_aid(main, "8319")
            if lv is None:
                continue
            for item in lv.children():
                if getattr(item.element_info, "control_type", None) != "ListItem":
                    continue
                row_texts = [
                    (getattr(c.element_info, "name", "") or "").strip().upper()
                    for c in item.children()
                ]
                if target_upper in row_texts or any(target_upper in t for t in row_texts):
                    item.click_input()
                    selected = True
                    break
            if selected:
                break

        if not selected:
            raise DesktopInspectionError(
                f"Module reference '{module_reference}' was not found in Module selection."
            )

        time.sleep(0.3)
        next_btn = self._find_aid(main, "12324")
        if next_btn is None or not next_btn.is_enabled():
            raise DesktopInspectionError("Wizard 'Next >' button (12324) is not enabled.")
        next_btn.invoke()
        time.sleep(1.4)

        # Handle optional Extension / Language selection page if still inside #32770 wizard.
        for _ in range(2):
            finish_btn = self._find_aid(main, "12325")
            if finish_btn is not None and finish_btn.is_enabled():
                finish_btn.invoke()
                time.sleep(1.2)
                break
            next_again = self._find_aid(main, "12324")
            if next_again is not None and next_again.is_enabled():
                next_again.invoke()
                time.sleep(1.0)
            else:
                break

        main = self._get_uia_main()
        for ch in main.descendants():
            if getattr(ch.element_info, "class_name", None) == "AfxFrameOrView140":
                rect = ch.rectangle()
                if rect.width() > 300 and rect.height() > 200:
                    return int(rect.left), int(rect.top), int(rect.width()), int(rect.height())

        raise DesktopInspectionError("Ladder grid control (AfxFrameOrView140) did not appear.")

    def scroll_to_row(self, top_row: int, *, step_units: int = 70) -> int:
        import win32con
        import win32gui

        target_row = max(1, top_row)
        w32_main = self._get_w32_main(context="grid scrolling")

        sb_ctrl = next(
            (
                c
                for c in w32_main.descendants()
                if c.class_name() == "ScrollBar"
                and c.control_id() == 59920
                and c.is_visible()
                and c.rectangle().height() > 100
            ),
            None,
        )
        if sb_ctrl is None:
            raise DesktopInspectionError("Ladder vertical ScrollBar (59920) not found.")

        sb_hwnd = sb_ctrl.handle
        parent_hwnd = sb_ctrl.parent().handle
        si = win32gui.GetScrollInfo(sb_hwnd, win32con.SB_CTL)
        n_min, n_max, n_pos = int(si[1]), int(si[2]), int(si[4])
        target_pos = max(n_min, min(n_max, (target_row - 1) * step_units))

        steps = 0
        while abs(n_pos - target_pos) >= step_units // 2 and steps < 300:
            cmd = win32con.SB_LINEDOWN if n_pos < target_pos else win32con.SB_LINEUP
            win32gui.SendMessage(parent_hwnd, win32con.WM_VSCROLL, cmd, sb_hwnd)
            new_pos = int(win32gui.GetScrollInfo(sb_hwnd, win32con.SB_CTL)[4])
            if new_pos == n_pos:
                break
            n_pos = new_pos
            steps += 1

        if steps > 0:
            time.sleep(0.1)
        return 1 + round(n_pos / step_units)

    def drag_palette_element(
        self,
        *,
        prefix: str,
        index: int,
        role: Literal["contact", "coil", "set_coil", "reset_coil", "timer", "counter"],
        dest_x: int,
        dest_y: int,
    ) -> None:
        import pyautogui
        from pywinauto import Desktop

        toolbar_id = _TOOLBAR_IDS.get(prefix)
        if not toolbar_id:
            raise DesktopInspectionError(f"No toolbar mapping for address prefix '{prefix}'.")

        main = self._get_uia_main()
        btn = self._find_aid(main, toolbar_id)
        if btn is None:
            raise DesktopInspectionError(f"Toolbar button '{toolbar_id}' not found.")
        btn.click_input()
        time.sleep(0.35)

        d32 = Desktop(backend="win32")
        fw = next(
            (
                w
                for w in d32.windows(process=self._pid, class_name="FctWnd")
            ),
            None,
        )
        if fw is None:
            raise DesktopInspectionError(f"Element popup (FctWnd) did not open for '{prefix}'.")

        fr = fw.rectangle()
        sx, sy = _palette_coords(prefix, index, role, int(fr.left), int(fr.top))
        pyautogui.moveTo(sx, sy)
        pyautogui.mouseDown()
        time.sleep(0.1)
        pyautogui.moveTo(dest_x, dest_y, duration=0.2)
        pyautogui.mouseUp()
        time.sleep(0.25)

    def set_contact_normally_closed(self, cell_x: int, cell_y: int) -> None:
        import pyautogui

        pyautogui.rightClick(cell_x, cell_y)
        time.sleep(0.25)
        pyautogui.press("down")
        pyautogui.press("down")
        pyautogui.press("enter")
        time.sleep(0.2)

    def click_point(self, x: int, y: int) -> None:
        import pyautogui

        pyautogui.click(x, y)
        time.sleep(0.15)

    def _open_parameters_dialog(self, cell_x: int, cell_y: int, title: str) -> Any:
        import pyautogui
        from pywinauto import Desktop

        pyautogui.doubleClick(cell_x, cell_y)
        time.sleep(0.6)
        d_uia = Desktop(backend="uia")
        for win in d_uia.windows(process=self._pid):
            for ch in win.descendants():
                ei = ch.element_info
                if (
                    getattr(ei, "control_type", None) == "Window"
                    and getattr(ei, "name", None) == title
                ):
                    return ch
        raise DesktopInspectionError(f"'{title}' parameters dialog did not open.")

    @staticmethod
    def _replace_edit_text(edit_ctrl: Any, text: str) -> None:
        import pyautogui

        edit_ctrl.click_input()
        time.sleep(0.1)
        pyautogui.hotkey("ctrl", "a")
        time.sleep(0.05)
        pyautogui.write(text, interval=0.02)
        time.sleep(0.1)

    @staticmethod
    def _replace_masked_digits(edit_ctrl: Any, digits: str) -> None:
        import pyautogui

        edit_ctrl.click_input()
        time.sleep(0.1)
        pyautogui.press("home")
        time.sleep(0.05)
        pyautogui.write(digits, interval=0.03)
        time.sleep(0.1)

    def configure_timer(
        self,
        cell_x: int,
        cell_y: int,
        *,
        mode: str,
        preset_ms: int,
    ) -> None:
        dlg = self._open_parameters_dialog(cell_x, cell_y, "Timer")
        mode_aid_map = {
            "on_delay": "8369",
            "off_delay": "8371",
            "pulse": "8372",
        }
        radio_aid = mode_aid_map.get(mode, "8369")
        radio = self._find_aid(dlg, radio_aid)
        if radio is not None:
            radio.click_input()
            time.sleep(0.15)

        # Default Timer Unit ComboBox (8389) is 'S' (0.1s resolution, masked '000.0').
        tenths = max(1, min(9999, round(preset_ms / 100.0)))
        time_edit = self._find_aid(dlg, "8367")
        if time_edit is None:
            raise DesktopInspectionError("Timer duration Edit control (8367) not found.")
        self._replace_masked_digits(time_edit, f"{tenths:04d}")

        ok_btn = self._find_aid(dlg, "1")
        if ok_btn is None:
            raise DesktopInspectionError("Timer dialog OK button (1) not found.")
        ok_btn.invoke()
        time.sleep(0.3)

    def configure_counter(
        self,
        cell_x: int,
        cell_y: int,
        *,
        mode: str,
        preset: int,
    ) -> None:
        dlg = self._open_parameters_dialog(cell_x, cell_y, "Counters")
        pulse_edit = self._find_aid(dlg, "8362")
        if pulse_edit is None:
            raise DesktopInspectionError("Counter Pulses Edit control (8362) not found.")
        self._replace_edit_text(pulse_edit, str(max(1, min(32767, preset))))

        radio_aid = "8540" if mode == "down" else "8539"
        radio = self._find_aid(dlg, radio_aid)
        if radio is not None:
            radio.click_input()
            time.sleep(0.15)

        ok_btn = self._find_aid(dlg, "1")
        if ok_btn is None:
            raise DesktopInspectionError("Counters dialog OK button (1) not found.")
        ok_btn.invoke()
        time.sleep(0.3)

    def set_row_comment(self, cell_x: int, cell_y: int, comment: str) -> None:
        import pyautogui

        clean = " ".join(comment.split()).encode("ascii", errors="ignore").decode("ascii").strip()
        clean = clean[:80]
        if not clean:
            return
        pyautogui.doubleClick(cell_x, cell_y)
        time.sleep(0.25)
        pyautogui.hotkey("ctrl", "a")
        time.sleep(0.05)
        pyautogui.write(clean, interval=0.01)
        pyautogui.press("enter")
        time.sleep(0.2)

    def run_consistency_check(self) -> tuple[bool, list[str]]:
        import pyautogui
        from pywinauto import Desktop

        main = self._get_uia_main()
        chk = self._find_aid(main, "32980")
        if chk is None:
            return False, ["Program consistency button (32980) was not found."]
        chk.click_input()
        time.sleep(0.6)

        issues: list[str] = []
        d_uia = Desktop(backend="uia")
        for win in d_uia.windows(process=self._pid):
            try:
                for ch in win.descendants():
                    if getattr(ch.element_info, "name", None) == "Program consistency":
                        desc = ch.descendants()
                        for item in desc:
                            if getattr(item.element_info, "control_type", None) == "ListItem":
                                cols = [
                                    (c.window_text() or "").strip()
                                    for c in item.children()
                                    if (c.window_text() or "").strip()
                                ]
                                text = (
                                    " | ".join(cols)
                                    if cols
                                    else (item.window_text() or "").strip()
                                )
                                if text:
                                    issues.append(text)
                        close_btn = next(
                            (
                                item
                                for item in desc
                                if getattr(item.element_info, "name", None) == "Close"
                                and getattr(item.element_info, "control_type", None) == "Button"
                            ),
                            None,
                        )
                        if close_btn is not None:
                            try:
                                close_btn.click_input()
                            except Exception:
                                pyautogui.press("escape")
                        else:
                            pyautogui.press("escape")
                        time.sleep(0.25)
                        if not issues:
                            return True, []
                        return False, issues
            except Exception:
                continue
        return True, []

    def save_project_as(self, target_path: Path) -> None:
        import pyautogui
        from pywinauto import Desktop

        w32 = self._get_w32_main(context="Save As")
        w32.menu_select("File->Save As...")
        time.sleep(0.9)

        d32 = Desktop(backend="win32")
        save_win = next(
            (
                w
                for w in d32.windows(process=self._pid, class_name="#32770")
                if w.is_visible()
            ),
            None,
        )
        if save_win is None:
            raise DesktopInspectionError("Save As dialog (#32770) did not appear.")
        save_win.set_focus()
        time.sleep(0.25)
        pyautogui.write(str(target_path), interval=0.01)
        pyautogui.press("enter")
        time.sleep(1.0)


def compile_ir_to_grid_plan(
    ir: LadderProjectIR,
    *,
    max_rows: int = 240,
) -> tuple[list[GridOperation], int, list[str]]:
    """Compile LadderProjectIR into deterministic Zelio Soft 2 grid operations."""
    ops: list[GridOperation] = []
    warnings: list[str] = []
    next_row = 1

    for rung in ir.program.rungs:
        start_row = next_row
        col = 1
        max_rung_rows = 1

        # Partition rung elements into inputs before 1+ parallel output coils.
        output_elems: list[LadderElement] = []
        input_elems: list[LadderElement] = []
        vlinks_emitted: set[tuple[int, int]] = set()
        for elem in rung.elements:
            if elem.type in {"coil", "set_coil", "reset_coil", "timer", "counter"}:
                output_elems.append(elem)
            else:
                if output_elems:
                    raise DesktopInspectionError(
                        f"Rung {rung.id} has input element after output coil."
                    )
                input_elems.append(elem)

        if not output_elems:
            raise DesktopInspectionError(f"Rung {rung.id} has no output element.")

        for elem in input_elems:
            if isinstance(elem, (NormallyOpenContact, NormallyClosedContact)):
                if col > 5:
                    raise DesktopInspectionError(
                        f"Rung {rung.id} exceeds Zelio Soft 2's 5-contact column limit per row."
                    )
                ops.append(
                    GridOperation(
                        op="place_contact",
                        row=start_row,
                        col=col,
                        address=elem.address,
                        note=f"Rung {rung.id}: place {elem.address}",
                    )
                )
                if isinstance(elem, NormallyClosedContact):
                    ops.append(
                        GridOperation(
                            op="set_nc",
                            row=start_row,
                            col=col,
                            address=elem.address,
                            note=f"Rung {rung.id}: toggle {elem.address} to NC",
                        )
                    )
                col += 1

            elif isinstance(elem, ParallelBranchElement):
                if len(elem.branches) < 2:
                    raise DesktopInspectionError(
                        f"Parallel block on rung {rung.id} must have >= 2 branches."
                    )
                branch_widths: list[int] = []
                for b_idx, branch in enumerate(elem.branches):
                    b_row = start_row + b_idx
                    b_col = col
                    for node in branch:
                        if not isinstance(node, (NormallyOpenContact, NormallyClosedContact)):
                            raise DesktopInspectionError(
                                f"Rung {rung.id}: GUI builder supports contacts "
                                "inside parallel branches."
                            )
                        if b_col > 5:
                            raise DesktopInspectionError(
                                f"Rung {rung.id} parallel branch exceeds 5 contact columns."
                            )
                        ops.append(
                            GridOperation(
                                op="place_contact",
                                row=b_row,
                                col=b_col,
                                address=node.address,
                            )
                        )
                        if isinstance(node, NormallyClosedContact):
                            ops.append(
                                GridOperation(
                                    op="set_nc",
                                    row=b_row,
                                    col=b_col,
                                    address=node.address,
                                )
                            )
                        b_col += 1
                    branch_widths.append(b_col - col)

                max_width = max(branch_widths)
                end_col = col + max_width - 1
                # Pad shorter branches with horizontal wires and connect vertical OR links.
                for b_idx, b_width in enumerate(branch_widths):
                    b_row = start_row + b_idx
                    for pad_c in range(col + b_width, col + max_width):
                        ops.append(GridOperation(op="wire_h", row=b_row, col=pad_c))
                    if b_idx < len(elem.branches) - 1:
                        if (b_row, end_col) not in vlinks_emitted:
                            vlinks_emitted.add((b_row, end_col))
                            ops.append(
                                GridOperation(
                                    op="wire_v",
                                    row=b_row,
                                    col=end_col,
                                    note=(
                                        f"Parallel OR link rows {b_row}-{b_row + 1} "
                                        f"after col {end_col}"
                                    ),
                                )
                            )
                        if col > 1 and (b_row, col - 1) not in vlinks_emitted:
                            vlinks_emitted.add((b_row, col - 1))
                            ops.append(
                                GridOperation(
                                    op="wire_v",
                                    row=b_row,
                                    col=col - 1,
                                    note=f"Parallel left link rows {b_row}-{b_row + 1}",
                                )
                            )
                max_rung_rows = max(max_rung_rows, len(elem.branches))
                col += max_width

        # Wire remaining horizontal cells to the Coil column.
        for wire_c in range(col, 6):
            ops.append(GridOperation(op="wire_h", row=start_row, col=wire_c))

        if rung.description:
            comment_text = " ".join(rung.description.split()).strip()[:80]
            if comment_text:
                ops.append(
                    GridOperation(
                        op="set_comment",
                        row=start_row,
                        col=7,
                        comment=comment_text,
                        note=f"Rung {rung.id}: comment '{comment_text}'",
                    )
                )

        # Place 1+ parallel output coils/timers/counters in column 6.
        coil_role_map: dict[str, Literal["coil", "set_coil", "reset_coil", "timer", "counter"]] = {
            "coil": "coil",
            "set_coil": "set_coil",
            "reset_coil": "reset_coil",
            "timer": "timer",
            "counter": "counter",
        }
        max_rung_rows = max(max_rung_rows, len(output_elems))
        for out_idx, output_elem in enumerate(output_elems):
            out_row = start_row + out_idx
            if out_idx > 0 and (out_row - 1, 5) not in vlinks_emitted:
                vlinks_emitted.add((out_row - 1, 5))
                ops.append(
                    GridOperation(
                        op="wire_v",
                        row=out_row - 1,
                        col=5,
                        note=(
                            f"Rung {rung.id}: parallel coil link rows "
                            f"{out_row - 1}-{out_row}"
                        ),
                    )
                )
            role = coil_role_map[output_elem.type]
            ops.append(
                GridOperation(
                    op="place_coil",
                    row=out_row,
                    col=6,
                    address=output_elem.address,
                    coil_mode=role,
                    note=f"Rung {rung.id}: place {role} {output_elem.address}",
                )
            )
            if isinstance(output_elem, TimerElement):
                ops.append(
                    GridOperation(
                        op="configure_timer",
                        row=out_row,
                        col=6,
                        address=output_elem.address,
                        preset_ms=output_elem.preset_ms,
                        block_mode=output_elem.mode,
                        note=(
                            f"Rung {rung.id}: configure {output_elem.address} "
                            f"mode={output_elem.mode} preset_ms={output_elem.preset_ms}"
                        ),
                    )
                )
                if output_elem.preset_ms < 100 or output_elem.preset_ms > 999900:
                    warnings.append(
                        f"Rung {rung.id}: timer {output_elem.address} "
                        f"preset_ms={output_elem.preset_ms} was clamped to Zelio default "
                        "seconds range (0.1s..999.9s)."
                    )
            elif isinstance(output_elem, CounterElement):
                ops.append(
                    GridOperation(
                        op="configure_counter",
                        row=out_row,
                        col=6,
                        address=output_elem.address,
                        preset=output_elem.preset,
                        block_mode=output_elem.mode,
                        note=(
                            f"Rung {rung.id}: configure {output_elem.address} "
                            f"mode={output_elem.mode} preset={output_elem.preset}"
                        ),
                    )
                )
                if output_elem.mode == "down":
                    warnings.append(
                        f"Rung {rung.id}: counter {output_elem.address} configured for output "
                        "ON at 0; down-counting pulses in Zelio Soft 2 require a separate DCx coil."
                    )

        next_row += max_rung_rows
        if next_row - 1 > max_rows:
            raise DesktopInspectionError(
                f"Program requires {next_row - 1} rows, exceeding Zelio Soft 2 limit ({max_rows})."
            )

    return ops, next_row - 1, warnings


def build_ir_in_gui(
    adapter: ZelioSoftAdapter,
    settings: ZelioMcpSettings,
    ir: LadderProjectIR,
    *,
    module_reference: str = "SR2A101BD",
    output_zm2_relative_path: str | None = None,
    dry_run: bool = False,
    confirm: bool = False,
    auto_launch: bool = True,
    overwrite: bool = False,
    allow_invalid: bool = False,
    driver: GuiLadderDriver | None = None,
    geometry: ZelioGridGeometry | None = None,
) -> GuiBuildResult:
    """Build a validated Ladder IR program inside Zelio Soft 2 GUI and optionally save .zm2."""
    validation = validate_ladder_ir(ir)
    if not validation.valid and not allow_invalid:
        return GuiBuildResult(
            ok=False,
            dry_run=dry_run,
            module_reference=module_reference,
            validation=validation,
            message="Refused GUI build because Ladder IR failed validation.",
            error=ToolErrorDetail(code="validation_failed", message=validation.summary),
        )

    try:
        operations, rows_used, warnings = compile_ir_to_grid_plan(ir)
    except DesktopInspectionError as exc:
        return GuiBuildResult(
            ok=False,
            dry_run=dry_run,
            module_reference=module_reference,
            validation=validation,
            message=exc.message,
            error=ToolErrorDetail(code=exc.code, message=exc.message, details=exc.details),
        )

    target_zm2: Path | None = None
    if output_zm2_relative_path:
        cleaned = output_zm2_relative_path.strip()
        if not cleaned.lower().endswith(".zm2"):
            cleaned += ".zm2"
        ws_root = settings.workspace_dir.expanduser().resolve()
        candidate = (ws_root / cleaned).resolve()
        if not candidate.is_relative_to(ws_root):
            return GuiBuildResult(
                ok=False,
                dry_run=dry_run,
                module_reference=module_reference,
                rows_used=rows_used,
                operations=operations,
                validation=validation,
                warnings=warnings,
                message="Output .zm2 path escapes configured workspace directory.",
                error=ToolErrorDetail(
                    code="project_access_error",
                    message="Output path must stay inside ZELIO_MCP_WORKSPACE_DIR.",
                ),
            )
        target_zm2 = candidate

    if dry_run or not confirm:
        return GuiBuildResult(
            ok=True,
            executed=False,
            dry_run=dry_run,
            confirmation_required=not confirm and not dry_run,
            module_reference=module_reference,
            rows_used=rows_used,
            operations=operations,
            saved_zm2_path=str(target_zm2) if target_zm2 else None,
            validation=validation,
            warnings=warnings,
            message=(
                f"Dry run: compiled {len(operations)} GUI operations across {rows_used} row(s) "
                f"for module '{module_reference}'."
                if dry_run
                else f"Compiled {len(operations)} GUI operations across {rows_used} row(s). "
                "Re-run with confirm=True to build inside Zelio Soft 2."
            ),
        )

    backup_path_str: str | None = None
    if target_zm2 is not None and target_zm2.exists():
        if not overwrite:
            return GuiBuildResult(
                ok=False,
                executed=False,
                confirmation_required=True,
                module_reference=module_reference,
                rows_used=rows_used,
                operations=operations,
                saved_zm2_path=str(target_zm2),
                validation=validation,
                warnings=warnings,
                message=(
                    f"Target '{target_zm2}' already exists. Pass overwrite=True with confirm=True "
                    "to back up and replace it."
                ),
                error=ToolErrorDetail(
                    code="confirmation_required",
                    message="Existing .zm2 file requires overwrite=True.",
                ),
            )
        ws_root = settings.workspace_dir.expanduser().resolve()
        rel_existing = target_zm2.relative_to(ws_root).as_posix()
        bk = ProjectManager(settings).create_backup(rel_existing, label="pre_gui_overwrite")
        if not bk.ok:
            return GuiBuildResult(
                ok=False,
                executed=False,
                module_reference=module_reference,
                rows_used=rows_used,
                operations=operations,
                validation=validation,
                message="Failed to back up existing .zm2 before overwrite.",
                error=bk.error,
            )
        backup_path_str = bk.backup_path

    status = adapter.get_status()
    pid = status.pids[0] if status.pids else None
    if not status.running:
        if not auto_launch:
            return GuiBuildResult(
                ok=False,
                executed=False,
                module_reference=module_reference,
                rows_used=rows_used,
                operations=operations,
                validation=validation,
                message="Zelio Soft 2 is not running and auto_launch=False.",
                error=ToolErrorDetail(
                    code="application_not_running",
                    message="Launch Zelio Soft 2 or pass auto_launch=True.",
                ),
            )
        launch_res = adapter.launch(dry_run=False, wait_for_window=True)
        if not launch_res.ok or launch_res.pid is None:
            return GuiBuildResult(
                ok=False,
                executed=False,
                module_reference=module_reference,
                rows_used=rows_used,
                operations=operations,
                validation=validation,
                message=launch_res.message,
                error=launch_res.error,
            )
        pid = launch_res.pid
        time.sleep(1.5)

    assert pid is not None
    active_driver = driver or Win32GuiLadderDriver(pid)
    geom = geometry or ZelioGridGeometry()

    try:
        left, top, width, height = active_driver.open_editor_for_module(module_reference)
        viewport_top_row = 1

        def _ensure_rows_visible(start_row: int, end_row: int) -> None:
            nonlocal viewport_top_row
            bottom_row = viewport_top_row + geom.visible_rows - 1
            if start_row >= viewport_top_row and end_row <= bottom_row:
                return
            if end_row > bottom_row:
                target_top = max(1, end_row - geom.visible_rows + 1)
            else:
                target_top = max(1, start_row)
            viewport_top_row = active_driver.scroll_to_row(target_top)

        for op in operations:
            req_end = op.row + 1 if op.op == "wire_v" else op.row
            _ensure_rows_visible(op.row, req_end)

            if op.op == "place_contact" and op.address:
                prefix, idx = _parse_address(op.address)
                dx, dy = geom.cell_xy(
                    left, top, width, height, op.row, op.col, viewport_top_row=viewport_top_row
                )
                active_driver.drag_palette_element(
                    prefix=prefix, index=idx, role="contact", dest_x=dx, dest_y=dy
                )
            elif op.op == "set_nc":
                dx, dy = geom.cell_xy(
                    left, top, width, height, op.row, op.col, viewport_top_row=viewport_top_row
                )
                active_driver.set_contact_normally_closed(dx, dy)
            elif op.op == "place_coil" and op.address:
                prefix, idx = _parse_address(op.address)
                dx, dy = geom.cell_xy(
                    left, top, width, height, op.row, 6, viewport_top_row=viewport_top_row
                )
                role = op.coil_mode or "coil"
                active_driver.drag_palette_element(
                    prefix=prefix,
                    index=idx,
                    role=role,  # type: ignore[arg-type]
                    dest_x=dx,
                    dest_y=dy,
                )
            elif op.op == "set_comment" and op.comment:
                cx, cy = geom.cell_xy(
                    left, top, width, height, op.row, 7, viewport_top_row=viewport_top_row
                )
                active_driver.set_row_comment(cx, cy, op.comment)
            elif op.op == "configure_timer" and op.preset_ms is not None:
                dx, dy = geom.cell_xy(
                    left, top, width, height, op.row, 6, viewport_top_row=viewport_top_row
                )
                active_driver.configure_timer(
                    dx,
                    dy,
                    mode=op.block_mode or "on_delay",
                    preset_ms=op.preset_ms,
                )
            elif op.op == "configure_counter" and op.preset is not None:
                dx, dy = geom.cell_xy(
                    left, top, width, height, op.row, 6, viewport_top_row=viewport_top_row
                )
                active_driver.configure_counter(
                    dx,
                    dy,
                    mode=op.block_mode or "up",
                    preset=op.preset,
                )
            elif op.op == "wire_h":
                dx, dy = geom.cell_xy(
                    left, top, width, height, op.row, op.col, viewport_top_row=viewport_top_row
                )
                active_driver.click_point(dx, dy)
            elif op.op == "wire_v":
                vx, vy = geom.vertical_link_xy(
                    left, top, width, height, op.row, op.col, viewport_top_row=viewport_top_row
                )
                active_driver.click_point(vx, vy)

        consistency_ok, consistency_issues = active_driver.run_consistency_check()
        shot_res = adapter.take_screenshot(
            filename=f"gui_build_{ir.project_name}.png", focus_first=True
        )
        screenshot_path = shot_res.file_path if shot_res.ok else None

        saved_size: int | None = None
        saved_path_str: str | None = None
        if target_zm2 is not None:
            if not consistency_ok:
                warnings.append(
                    "Skipped Save As because Zelio Soft 2 Program consistency reported issues."
                )
            else:
                target_zm2.parent.mkdir(parents=True, exist_ok=True)
                if target_zm2.exists() and overwrite:
                    target_zm2.unlink()
                active_driver.save_project_as(target_zm2)
                if target_zm2.is_file():
                    saved_path_str = str(target_zm2)
                    saved_size = target_zm2.stat().st_size
                else:
                    warnings.append(
                        f"Save As completed, but '{target_zm2}' was not observed on disk."
                    )

        return GuiBuildResult(
            ok=True,
            executed=True,
            dry_run=False,
            module_reference=module_reference,
            rows_used=rows_used,
            operations=operations,
            consistency_checked=True,
            consistency_ok=consistency_ok,
            consistency_issues=consistency_issues,
            saved_zm2_path=saved_path_str,
            saved_size_bytes=saved_size,
            screenshot_path=screenshot_path,
            backup_path=backup_path_str,
            validation=validation,
            warnings=warnings,
            message=(
                f"Built {rows_used} rung row(s) in Zelio Soft 2 ({module_reference}); "
                f"consistency_ok={consistency_ok}"
                + (f", saved '{saved_path_str}'." if saved_path_str else ".")
            ),
        )
    except Exception as exc:
        logger.exception("GUI Ladder build failed")
        return GuiBuildResult(
            ok=False,
            executed=False,
            module_reference=module_reference,
            rows_used=rows_used,
            operations=operations,
            validation=validation,
            warnings=warnings,
            message=f"GUI Ladder build failed: {exc}",
            error=ToolErrorDetail(code="gui_build_failed", message=str(exc)),
        )
