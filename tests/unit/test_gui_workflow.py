"""Unit tests for IR-to-Zelio compatibility mapping and safe GUI project workflow."""

from __future__ import annotations

from pathlib import Path

from tests.fixtures.mock_backend import MockDesktopBackend

from zelio_mcp.adapters.zelio_soft.adapter import ZelioSoftAdapter
from zelio_mcp.adapters.zelio_soft.mapper import map_ir_to_zelio_workflow
from zelio_mcp.adapters.zelio_soft.workflow import execute_gui_project_workflow
from zelio_mcp.config import ZelioMcpSettings
from zelio_mcp.ladder.generator import generate_ladder_ir
from zelio_mcp.ladder.ir import (
    LadderProgramBody,
    LadderProjectIR,
    LadderRung,
    NormallyOpenContact,
    TimerElement,
)


def _make_exe(tmp_path: Path) -> Path:
    exe = tmp_path / "ZelioSoft2 V5.4.2" / "Zelio2.exe"
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(b"MZ")
    return exe


def test_mapper_translates_valid_ir_and_refuses_invalid_ir() -> None:
    gen = generate_ladder_ir(
        requirements="Delay 2 seconds timer before starting pump",
        project_name="pump_delay",
        controller="zelio_sr2_12io",
    )
    assert gen.ir is not None

    report = map_ir_to_zelio_workflow(gen.ir)
    assert report.ok is True
    assert report.compatible is True
    assert len(report.mapped_rungs) == 3
    assert "Compact 12 I/O" in report.recommended_module_hint
    assert any("MDIClient" in lim for lim in report.limitations)

    invalid_ir = LadderProjectIR(
        project_name="bad_unknown",
        controller="unknown",
        program=LadderProgramBody(
            rungs=[
                LadderRung(
                    id=1,
                    elements=[
                        NormallyOpenContact(address="I1"),
                        TimerElement(address="T1", preset_ms=500),
                    ],
                )
            ]
        ),
    )
    bad_report = map_ir_to_zelio_workflow(invalid_ir)
    assert bad_report.ok is False
    assert bad_report.compatible is False


def test_gui_workflow_dry_run_confirmation_and_auto_launch(tmp_path: Path) -> None:
    exe = _make_exe(tmp_path)
    backend = MockDesktopBackend(window_titles_by_pid={4242: ["ZelioSoft 2"]})
    settings = ZelioMcpSettings(
        app_path=exe,
        workspace_dir=tmp_path,
        launch_timeout_seconds=1.0,
    )
    adapter = ZelioSoftAdapter(settings, backend)

    gen = generate_ladder_ir(
        requirements="Start stop latch",
        project_name="conveyor",
        controller="unknown",
    )
    assert gen.ir is not None

    # Dry run performs no desktop action
    dry = execute_gui_project_workflow(adapter, gen.ir, dry_run=True)
    assert dry.ok is True
    assert dry.executed is False
    assert dry.dry_run is True
    assert len(dry.steps) == 5
    assert backend.launched_paths == []

    # Without confirm -> preview with confirmation_required=True
    preview = execute_gui_project_workflow(adapter, gen.ir, dry_run=False, confirm=False)
    assert preview.ok is True
    assert preview.executed is False
    assert preview.confirmation_required is True
    assert backend.launched_paths == []

    # Confirm without running and without auto_launch -> application_not_running
    stopped = execute_gui_project_workflow(
        adapter, gen.ir, confirm=True, auto_launch=False
    )
    assert stopped.ok is False
    assert stopped.error is not None
    assert stopped.error.code == "application_not_running"

    # Confirm with auto_launch -> launches, focuses, invokes Create button 57600
    ran = execute_gui_project_workflow(adapter, gen.ir, confirm=True, auto_launch=True)
    assert ran.ok is True
    assert ran.executed is True
    assert ran.steps[0].status == "completed"
    assert ran.steps[1].status == "completed"
    assert ran.steps[2].status == "awaiting_user"
    assert backend.launched_paths == [exe]
    assert backend.invoked_selectors[-1][0].automation_id == "57600"
    assert backend.invoked_selectors[-1][1] == "invoke"
