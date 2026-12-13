"""Unit tests for ZelioSoftAdapter using MockDesktopBackend."""

from __future__ import annotations

from pathlib import Path

from tests.fixtures.mock_backend import MockDesktopBackend

from zelio_mcp.adapters.zelio_soft.adapter import ZelioSoftAdapter
from zelio_mcp.config import ZelioMcpSettings
from zelio_mcp.desktop.protocols import ProcessInfo


def _make_exe(tmp_path: Path, folder_name: str = "ZelioSoft2 V5.4.2") -> Path:
    exe = tmp_path / folder_name / "Zelio2.exe"
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(b"MZ")
    return exe


def test_status_installed_not_running(tmp_path: Path) -> None:
    exe = _make_exe(tmp_path)
    settings = ZelioMcpSettings(app_path=exe, workspace_dir=tmp_path)
    adapter = ZelioSoftAdapter(settings, MockDesktopBackend())

    status = adapter.get_status()
    assert status.ok is True
    assert status.installed is True
    assert status.running is False
    assert status.app_path == str(exe)
    assert status.pids == []


def test_status_running_with_window_title(tmp_path: Path) -> None:
    exe = _make_exe(tmp_path)
    backend = MockDesktopBackend(
        processes=[ProcessInfo(pid=1001, name="Zelio2.exe", exe_path=str(exe))],
        window_titles_by_pid={1001: ["Zelio Soft 2 - Project1"]},
    )
    settings = ZelioMcpSettings(app_path=exe, workspace_dir=tmp_path)
    adapter = ZelioSoftAdapter(settings, backend)

    status = adapter.get_status()
    assert status.ok is True
    assert status.running is True
    assert status.pids == [1001]
    assert status.window_titles == ["Zelio Soft 2 - Project1"]


def test_version_prefers_pe_then_window_then_install_dir(tmp_path: Path) -> None:
    exe = _make_exe(tmp_path, "ZelioSoft2 V5.4.2")
    settings = ZelioMcpSettings(app_path=exe, workspace_dir=tmp_path)

    # 1. PE metadata
    backend_pe = MockDesktopBackend(file_version_info={"ProductVersion": "5.4.2.0"})
    res_pe = ZelioSoftAdapter(settings, backend_pe).get_version()
    assert res_pe.version == "5.4.2.0"
    assert res_pe.source == "pe_productversion"

    # 2. Window title fallback
    backend_win = MockDesktopBackend(
        processes=[ProcessInfo(pid=2002, name="Zelio2.exe", exe_path=str(exe))],
        window_titles_by_pid={2002: ["Zelio Soft 2 V5.4.2"]},
    )
    res_win = ZelioSoftAdapter(settings, backend_win).get_version()
    assert res_win.version == "5.4.2"
    assert res_win.source == "window_title"

    # 3. Install directory fallback
    backend_dir = MockDesktopBackend()
    res_dir = ZelioSoftAdapter(settings, backend_dir).get_version()
    assert res_dir.version == "5.4.2"
    assert res_dir.source == "install_dir"


def test_launch_dry_run_and_real_launch_and_already_running(tmp_path: Path) -> None:
    exe = _make_exe(tmp_path)
    backend = MockDesktopBackend(window_titles_by_pid={4242: ["Zelio Soft 2"]})
    settings = ZelioMcpSettings(
        app_path=exe,
        workspace_dir=tmp_path,
        launch_timeout_seconds=1.0,
    )
    adapter = ZelioSoftAdapter(settings, backend)

    dry = adapter.launch(dry_run=True)
    assert dry.ok is True
    assert dry.dry_run is True
    assert dry.launched is False
    assert backend.launched_paths == []

    launched = adapter.launch(dry_run=False, wait_for_window=True)
    assert launched.ok is True
    assert launched.launched is True
    assert launched.pid == 4242
    assert launched.window_title == "Zelio Soft 2"
    assert backend.launched_paths == [exe]

    second = adapter.launch(dry_run=False)
    assert second.ok is True
    assert second.already_running is True
    assert second.launched is False
    assert second.pid == 4242


def test_launch_missing_executable_returns_structured_error(tmp_path: Path) -> None:
    settings = ZelioMcpSettings(
        app_path=tmp_path / "does_not_exist" / "Zelio2.exe",
        workspace_dir=tmp_path,
    )
    adapter = ZelioSoftAdapter(settings, MockDesktopBackend())

    res = adapter.launch()
    assert res.ok is False
    assert res.launched is False
    assert res.error is not None
    assert res.error.code == "application_not_found"


def test_inspect_ui_requires_running_process(tmp_path: Path) -> None:
    exe = _make_exe(tmp_path)
    settings = ZelioMcpSettings(app_path=exe, workspace_dir=tmp_path)
    adapter = ZelioSoftAdapter(settings, MockDesktopBackend())

    res = adapter.inspect_ui()
    assert res.ok is False
    assert res.running is False
    assert res.error is not None
    assert res.error.code == "application_not_running"


def test_inspect_ui_returns_elements_and_inaccessible_count(tmp_path: Path) -> None:
    exe = _make_exe(tmp_path)
    backend = MockDesktopBackend(
        processes=[ProcessInfo(pid=99, name="Zelio2.exe", exe_path=str(exe))]
    )
    settings = ZelioMcpSettings(app_path=exe, workspace_dir=tmp_path)
    adapter = ZelioSoftAdapter(settings, backend)

    res = adapter.inspect_ui(max_depth=2, max_elements=10)
    assert res.ok is True
    assert res.running is True
    assert res.backend_used == "uia"
    assert res.total_inspected == 2
    assert res.inaccessible_count == 1


def test_screenshot_requires_running_and_blocks_path_traversal(tmp_path: Path) -> None:
    exe = _make_exe(tmp_path)
    shots = tmp_path / "shots"
    settings = ZelioMcpSettings(app_path=exe, workspace_dir=tmp_path, screenshot_dir=shots)

    # Not running
    res_stopped = ZelioSoftAdapter(settings, MockDesktopBackend()).take_screenshot()
    assert res_stopped.ok is False
    assert res_stopped.captured is False
    assert res_stopped.error is not None
    assert res_stopped.error.code == "application_not_running"

    # Running + path traversal blocked
    backend = MockDesktopBackend(
        processes=[ProcessInfo(pid=77, name="Zelio2.exe", exe_path=str(exe))],
        window_titles_by_pid={77: ["ZelioSoft 2"]},
    )
    adapter = ZelioSoftAdapter(settings, backend)
    res_escape = adapter.take_screenshot(filename="../outside.png")
    assert res_escape.ok is False
    assert res_escape.error is not None
    assert res_escape.error.code == "safety_policy_error"

    # Valid screenshot capture
    res_ok = adapter.take_screenshot(filename="check_ui")
    assert res_ok.ok is True
    assert res_ok.captured is True
    assert res_ok.file_path == str((shots / "check_ui.png").resolve())
    assert Path(res_ok.file_path).is_file()


def test_focus_window_and_invoke_control_safety_guards(tmp_path: Path) -> None:
    exe = _make_exe(tmp_path)
    backend = MockDesktopBackend(
        processes=[ProcessInfo(pid=88, name="Zelio2.exe", exe_path=str(exe))],
        window_titles_by_pid={88: ["ZelioSoft 2"]},
    )
    settings = ZelioMcpSettings(app_path=exe, workspace_dir=tmp_path)
    adapter = ZelioSoftAdapter(settings, backend)

    focus_res = adapter.focus_window()
    assert focus_res.ok is True
    assert focus_res.focused is True
    assert focus_res.window_title == "ZelioSoft 2"

    # Without confirm=True -> preview only, not executed
    preview = adapter.invoke_control(automation_id="57600", control_type="Button")
    assert preview.ok is True
    assert preview.executed is False
    assert preview.confirmation_required is True
    assert backend.invoked_selectors[-1][2] is True

    # Destructive action blocked unless allow_destructive=True
    blocked = adapter.invoke_control(name="Exit", confirm=True, allow_destructive=False)
    assert blocked.ok is False
    assert blocked.executed is False
    assert blocked.error is not None
    assert blocked.error.code == "safety_policy_error"

    # Confirmed safe non-destructive click executes
    executed = adapter.invoke_control(
        automation_id="57600",
        control_type="Button",
        confirm=True,
    )
    assert executed.ok is True
    assert executed.executed is True
    assert executed.matched_control is not None
    assert executed.matched_control.automation_id == "57600"
