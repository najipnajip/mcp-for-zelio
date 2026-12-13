"""Safe GUI-assisted project workflow planner and executor for Zelio Soft 2."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel, Field

from zelio_mcp.adapters.zelio_soft.mapper import (
    ZelioCompatibilityReport,
    map_ir_to_zelio_workflow,
)
from zelio_mcp.core.models import ToolErrorDetail
from zelio_mcp.ladder.ir import LadderProjectIR

if TYPE_CHECKING:
    from zelio_mcp.adapters.zelio_soft.adapter import ZelioSoftAdapter


class GuiWorkflowStep(BaseModel):
    """Single step in a GUI-assisted Zelio Soft 2 project setup workflow."""

    step_number: int
    stage: str
    automation_mode: str
    description: str
    status: str = "pending"
    notes: str | None = None


class GuiProjectWorkflowResult(BaseModel):
    """Structured result returned by `zelio_prepare_gui_project`."""

    ok: bool = True
    executed: bool = False
    dry_run: bool = False
    confirmation_required: bool = False
    compatibility: ZelioCompatibilityReport
    steps: list[GuiWorkflowStep] = Field(default_factory=list)
    window_title: str | None = None
    message: str
    error: ToolErrorDetail | None = None


def _build_workflow_steps(report: ZelioCompatibilityReport) -> list[GuiWorkflowStep]:
    return [
        GuiWorkflowStep(
            step_number=1,
            stage="verify_or_launch_app",
            automation_mode="automated_uia",
            description=(
                "Ensure Zelio Soft 2 (Zelio2.exe) is running and its main window is focused."
            ),
        ),
        GuiWorkflowStep(
            step_number=2,
            stage="open_create_wizard",
            automation_mode="automated_uia",
            description=(
                "Invoke 'Create new program' (automation_id='57600', control_type='Button') "
                "on the Welcome dialog to open 'Module selection'."
            ),
        ),
        GuiWorkflowStep(
            step_number=3,
            stage="select_module_and_language",
            automation_mode="manual_user_confirmation",
            description=(
                f"In 'Module selection' (#32770), select your target controller "
                f"({report.recommended_module_hint}), click Next ('12324'), and choose Ladder (LD)."
            ),
            notes="Hardware module choice is kept interactive to avoid wrong PLC target selection.",
        ),
        GuiWorkflowStep(
            step_number=4,
            stage="enter_mapped_ladder_rungs",
            automation_mode="manual_guided",
            description=(
                f"Enter the {len(report.mapped_rungs)} mapped ladder rung(s) into the "
                "Zelio Soft 2 Ladder editor using the generated Zelio instruction mapping."
            ),
            notes="MDIClient canvas (59648) is custom-drawn and not directly scriptable via UIA.",
        ),
        GuiWorkflowStep(
            step_number=5,
            stage="verify_and_save",
            automation_mode="manual_user_confirmation",
            description=(
                "Run Zelio Soft 2 'Program consistency' check and save '.zm2' only after "
                "human engineering review."
            ),
        ),
    ]


def execute_gui_project_workflow(
    adapter: ZelioSoftAdapter,
    ir: LadderProjectIR,
    *,
    dry_run: bool = False,
    confirm: bool = False,
    auto_launch: bool = False,
    allow_invalid: bool = False,
) -> GuiProjectWorkflowResult:
    """Validate IR, map to Zelio Soft 2, and optionally open the verified creation wizard."""
    report = map_ir_to_zelio_workflow(ir, allow_invalid=allow_invalid)
    steps = _build_workflow_steps(report)

    if not report.ok:
        return GuiProjectWorkflowResult(
            ok=False,
            executed=False,
            dry_run=dry_run,
            compatibility=report,
            steps=steps,
            message=report.message,
            error=ToolErrorDetail(
                code="validation_failed",
                message=report.validation.summary,
            ),
        )

    if dry_run or not confirm:
        return GuiProjectWorkflowResult(
            ok=True,
            executed=False,
            dry_run=dry_run,
            confirmation_required=not confirm and not dry_run,
            compatibility=report,
            steps=steps,
            message=(
                "Dry run: prepared verified Zelio Soft 2 compatibility mapping and GUI steps."
                if dry_run
                else "Workflow preview ready. Re-run with confirm=True to focus Zelio Soft 2 "
                "and open the 'Create new program' wizard."
            ),
        )

    status = adapter.get_status()
    if not status.running:
        if not auto_launch:
            return GuiProjectWorkflowResult(
                ok=False,
                executed=False,
                dry_run=False,
                compatibility=report,
                steps=steps,
                message=(
                    "Zelio Soft 2 is not running. Launch it first or pass auto_launch=True "
                    "with confirm=True."
                ),
                error=ToolErrorDetail(
                    code="application_not_running",
                    message="Zelio Soft 2 must be running to start the GUI project wizard.",
                ),
            )
        launch_res = adapter.launch(dry_run=False, wait_for_window=True)
        if not launch_res.ok:
            return GuiProjectWorkflowResult(
                ok=False,
                executed=False,
                dry_run=False,
                compatibility=report,
                steps=steps,
                message=launch_res.message,
                error=launch_res.error,
            )

    focus_res = adapter.focus_window()
    if not focus_res.ok:
        return GuiProjectWorkflowResult(
            ok=False,
            executed=False,
            dry_run=False,
            compatibility=report,
            steps=steps,
            message=focus_res.message,
            error=focus_res.error,
        )
    steps[0].status = "completed"

    wizard_res = adapter.invoke_control(
        automation_id="57600",
        control_type="Button",
        action="invoke",
        dry_run=False,
        confirm=True,
    )
    if not wizard_res.ok:
        steps[1].status = "failed"
        steps[1].notes = wizard_res.message
        return GuiProjectWorkflowResult(
            ok=False,
            executed=False,
            dry_run=False,
            compatibility=report,
            steps=steps,
            window_title=focus_res.window_title,
            message=(
                "Focused Zelio Soft 2, but could not invoke 'Create new program' (57600). "
                "If a project is already open or the Welcome dialog was dismissed, use File->New."
            ),
            error=wizard_res.error,
        )

    steps[1].status = "completed"
    steps[2].status = "awaiting_user"
    return GuiProjectWorkflowResult(
        ok=True,
        executed=True,
        dry_run=False,
        confirmation_required=False,
        compatibility=report,
        steps=steps,
        window_title=wizard_res.window_title or focus_res.window_title,
        message=(
            "Opened Zelio Soft 2 'Create new program' wizard. Complete module selection and "
            "enter the mapped ladder rungs shown in the compatibility report."
        ),
    )
