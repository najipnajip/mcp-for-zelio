# GUI-Assisted Project Integration (`zelio_prepare_gui_project`)

This document describes the verified **Milestone 6** project-creation workflow for **Schneider Electric Zelio Soft 2 V5.4.2**.

---

## 1. Verified Creation Wizard Controls

Tested live against `Zelio2.exe`:
1. **`Welcome` dialog (`#32770`):**
   - `Create new program` button: `automation_id="57600"`, `control_type="Button"`.
   - **Important API detail:** Owner-drawn MFC buttons on `#32770` respond reliably to UIA **`invoke()`** (`action="invoke"`), whereas raw `click_input()` may not trigger the transition if focus is not yet settled.
2. **`Module selection` dialog (`#32770`):**
   - Category checkboxes: `automation_id="50000"`–`"50005"`
   - Module list (`SysListView32`): `automation_id="8319"`
   - Navigation buttons (locale-independent IDs): Next (`automation_id="12324"`), Cancel (`"2"`), Help (`"9"`).
   - Note: `Next` (`12324`) remains disabled (raising `COMError` on `invoke()`) until a module row is selected.

---

## 2. What Is Automated vs. Guided

| Step | Mode | Reason |
| :--- | :--- | :--- |
| Validate IR & compile grid plan | Automated | Refuses invalid IR unless `allow_invalid=True`. |
| Launch / focus `ZelioSoft 2` & open `Create new program` (`57600`) | Automated (with `confirm=True`) | Uses Welcome modal `57600` on startup or falls back to `Ctrl+N` (auto-dismissing unsaved prompt via `IDNO=7`) if an editor is open. |
| Select target module in `Module selection` (`8319` + `12324`) | Interactive (`zelio_prepare_gui_project`) or automated (`zelio_build_in_gui`) | `zelio_build_in_gui` locates `module_reference` inside `SysListView32`. |
| Populate contacts (`NO`/`NC`), series wires, OR links, parallel coils, and comments | Automated in `zelio_build_in_gui` (up to 5 contacts/row, up to 240 rows) | Uses `AfxFrameOrView140` (`59648`), Win32 `FctWnd`, parallel `Coil` vertical wiring (`after_col=5`), inline `Comment` Edit (`101`), and `ScrollBar` (`59920`) scrolling. |
| Configure Timer & Counter presets/modes (`Parameters window`) | Automated in `zelio_build_in_gui` | Opens `Timer` (`8369`/`8371`/`8372`, `8367` duration in `S`) and `Counters` (`8362` pulses, `8539`/`8540`). |
| Consistency check & save `.zm2` | Automated in `zelio_build_in_gui` when `confirm=True` and consistency passes | Uses Zelio Soft 2's own `File -> Save As...` dialog; backs up any existing `.zm2` before overwrite. |

---

## 3. Limitations of `zelio_build_in_gui`

- Requires **100% zoom** in Zelio Soft 2; supports up to **240 rows** via automatic vertical grid scrolling (`ScrollBar 59920`).
- Maximum **5 series contact columns** per row (`Contact 1`..`Contact 5`).
- Timer durations use the default **`S` (seconds, `0.1s..999.9s`)** unit; values outside this range are clamped with a warning.
- Counter `down` mode sets `Output ON when the value reaches 0` (`8540`); down-counting pulses in Zelio Soft 2 require a separate direction coil (`DCx`).
