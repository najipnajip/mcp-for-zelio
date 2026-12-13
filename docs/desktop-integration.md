# Desktop Integration & UI Automation Notes (Zelio Soft 2 V5.4.2)

This document records verified observations from inspecting live windows of **Schneider Electric Zelio Soft 2 V5.4.2** (`Zelio2.exe`) on Windows using `pywinauto` (`uia` and `win32` backends).

---

## 1. Window Architecture Observed

Zelio Soft 2 is a **Win32 MFC MDI** desktop application:

| Window | Class Name | Backend Visibility | Notes |
| :--- | :--- | :--- | :--- |
| Main frame (`ZelioSoft 2`) | `Afx:00690000:...` | UIA & Win32 | Primary 1944x1152 application frame containing menu bar, toolbars, status bar, and `MDIClient` workspace. |
| Startup dialog (`Welcome`) | `#32770` | Child of main frame in UIA; separate top-level window in Win32 | Modal startup dialog (653x551) with buttons for Create new program, Open, Recent, Download, Monitoring, and Exit. |
| Helper windows (`GDI+ Window (Zelio2.exe)`, `Default IME`, `MSCTFIME UI`, `tooltips_class32`) | Hidden / <= 2x2 px | Win32 (when unfiltered) | Internal Windows/GDI+ helper windows. `WindowsDesktopBackend` filters these out so inspection, focus, and screenshots target actual visible app windows. |

---

## 2. Accessible Controls vs. Limitations

### Exposed via Windows UI Automation (`uia`)
- **Main frame controls:** `MenuBar` (`System`), `TitleBar` (`Minimize`, `Restore`, `Close`), `StatusBar` (`msctls_statusbar32`, exposing `'Ready'` and `'V5.4.2'`), `ToolbarWindow32`, and `Workspace` (`MDIClient`).
- **Welcome dialog controls:**
  - `CheckBox` (`automation_id="8352"`): `"No longer display this dialog box"`
  - `Static` labels: `"Create new program"` (`8354`), `"Open an existing program"` (`8346`), `"Open a recently used program"` (`8347`), `"Download a program from a module"` (`8349`), `"Monitoring mode"` (`8350`), `"Exit"` (`8351`), `"Register now"` (`8355`).
  - Action `Button`s with stable numeric `automation_id`s: `57600` (New), `8340`, `8341`, `8343`, `8344`, `57665` (Exit), `8762` (`ES`).

### Observed Limitations & Unsupported Controls
1. **Generic placeholder button names:** Several icon buttons in the `Welcome` dialog and `ToolbarWindow32` report `name="Button1"`, `"Button 1"`, or `""` under UIA. **Mitigation:** Always target them by `automation_id` (e.g., `automation_id="57600"`) rather than `name`.
2. **Separator labels vs. toolbar buttons:** In UIA, several toolbar labels (`New`, `Open`, `Save`, `Edit`, `Simulation`, `Monitoring`, `Help`) appear as `control_type="Separator"`, whereas the clickable `Button` controls carry numeric `automation_id`s (`32811`–`32813`, `57600`–`57670`) with empty names.
3. **Custom MDI ladder canvas (`MDIClient` / `Workspace`):** Internal ladder diagram rungs, contacts, coils, and wiring are custom-drawn inside the `MDIClient` area and are **not** exposed as individual UIA nodes.
4. **Win32-only extra controls:** `backend="win32"` exposes `SysListView32` (`List1`) on `Welcome` and `"Simulation/monitoring bar"` (`Edit` / `msctls_updown32`) controls on `ZelioSoft 2`, but does not populate UIA `automation_id`s.

---

## 3. Safe GUI Automation Policy (`zelio_invoke_control`)

- **Target verification:** Before any focus, screenshot, or control action, `WindowsDesktopBackend` verifies the target window belongs to a running `Zelio2.exe` PID.
- **No blind coordinates:** `zelio_invoke_control` matches controls via UIA/Win32 attributes (`automation_id`, `name`, `control_type`, `class_name`, `menu_path`).
- **Confirmation gate:** `confirm=False` (default) and `dry_run=True` preview the matched control without clicking.
- **Destructive guard:** Controls or menus matching destructive keywords (`save`, `delete`, `remove`, `overwrite`, `exit`, `quit`, `close`, `transfer`, `write to module`, `clear`, `reset`) are blocked by default unless both `confirm=True` and `allow_destructive=True` are explicitly supplied.
