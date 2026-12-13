"""Application inspection and lifecycle MCP tools."""

from __future__ import annotations

import logging
from typing import Annotated, Any, Literal

from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field, ValidationError

from zelio_mcp.adapters.zelio_soft.adapter import ZelioSoftAdapter
from zelio_mcp.adapters.zelio_soft.gui_builder import GuiBuildResult, build_ir_in_gui
from zelio_mcp.adapters.zelio_soft.mapper import ZelioCompatibilityReport
from zelio_mcp.adapters.zelio_soft.workflow import (
    GuiProjectWorkflowResult,
    execute_gui_project_workflow,
)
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
from zelio_mcp.ladder.ir import LadderProjectIR
from zelio_mcp.validators.ladder_validator import ValidationIssue, ValidationResult

logger = logging.getLogger("zelio_mcp.tools.app")


def register_app_tools(server: MCPServer, adapter: ZelioSoftAdapter) -> list[str]:
    """Register Zelio Soft 2 application tools on the MCP server."""

    @server.tool(
        name="zelio_get_status",
        title="Get Zelio Soft 2 Status",
        description=(
            "Check whether Schneider Electric Zelio Soft 2 is installed and running "
            "on this Windows machine, returning executable path, PIDs, and window titles."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    def zelio_get_status() -> AppStatusResult:
        try:
            return adapter.get_status()
        except Exception as exc:
            logger.exception("zelio_get_status failed")
            return AppStatusResult(
                ok=False,
                installed=False,
                running=False,
                message=f"Failed to check Zelio Soft 2 status: {exc}",
                error=ToolErrorDetail(code="status_check_failed", message=str(exc)),
            )

    @server.tool(
        name="zelio_get_version",
        title="Get Zelio Soft 2 Version",
        description=(
            "Read the installed or running Zelio Soft 2 version when available, "
            "reporting the source of detection (PE metadata, window title, or install directory)."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    def zelio_get_version() -> AppVersionResult:
        try:
            return adapter.get_version()
        except Exception as exc:
            logger.exception("zelio_get_version failed")
            return AppVersionResult(
                ok=False,
                message=f"Failed to determine Zelio Soft 2 version: {exc}",
                error=ToolErrorDetail(code="version_check_failed", message=str(exc)),
            )

    @server.tool(
        name="zelio_launch",
        title="Launch Zelio Soft 2",
        description=(
            "Safely launch Zelio Soft 2 from its configured or auto-discovered Windows path. "
            "If already running, returns existing process information without opening a duplicate."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    def zelio_launch(
        dry_run: Annotated[
            bool,
            Field(description="If true, validate path and report action without starting the app."),
        ] = False,
        wait_for_window: Annotated[
            bool,
            Field(description="If true, wait briefly for a top-level window title after launch."),
        ] = True,
    ) -> LaunchResult:
        try:
            return adapter.launch(dry_run=dry_run, wait_for_window=wait_for_window)
        except Exception as exc:
            logger.exception("zelio_launch failed")
            return LaunchResult(
                ok=False,
                launched=False,
                dry_run=dry_run,
                message=f"Failed to launch Zelio Soft 2: {exc}",
                error=ToolErrorDetail(code="launch_failed", message=str(exc)),
            )

    @server.tool(
        name="zelio_inspect_ui",
        title="Inspect Zelio Soft 2 UI",
        description=(
            "Inspect accessible top-level windows and child controls of a running Zelio Soft 2 "
            "process via Windows UI Automation (with Win32 fallback), reporting inaccessible nodes."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    def zelio_inspect_ui(
        max_depth: Annotated[
            int | None,
            Field(ge=0, le=10, description="Maximum control tree traversal depth (0-10)."),
        ] = None,
        max_elements: Annotated[
            int | None,
            Field(ge=1, le=500, description="Maximum number of UI elements to return (1-500)."),
        ] = None,
    ) -> InspectUiResult:
        try:
            return adapter.inspect_ui(max_depth=max_depth, max_elements=max_elements)
        except Exception as exc:
            logger.exception("zelio_inspect_ui failed")
            return InspectUiResult(
                ok=False,
                running=False,
                message=f"Failed to inspect Zelio Soft 2 UI: {exc}",
                error=ToolErrorDetail(code="ui_inspection_failed", message=str(exc)),
            )

    @server.tool(
        name="zelio_take_screenshot",
        title="Capture Zelio Soft 2 Screenshot",
        description=(
            "Capture a PNG screenshot of the running Zelio Soft 2 main window inside the "
            "configured screenshot directory for inspection and troubleshooting."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    def zelio_take_screenshot(
        filename: Annotated[
            str | None,
            Field(description="Optional PNG filename inside the configured screenshot folder."),
        ] = None,
        focus_first: Annotated[
            bool,
            Field(description="Bring Zelio Soft 2 to the foreground before capturing."),
        ] = True,
    ) -> ScreenshotResult:
        try:
            return adapter.take_screenshot(filename=filename, focus_first=focus_first)
        except Exception as exc:
            logger.exception("zelio_take_screenshot failed")
            return ScreenshotResult(
                ok=False,
                captured=False,
                running=False,
                message=f"Failed to capture Zelio Soft 2 screenshot: {exc}",
                error=ToolErrorDetail(code="screenshot_failed", message=str(exc)),
            )

    @server.tool(
        name="zelio_focus_window",
        title="Focus Zelio Soft 2 Window",
        description=(
            "Verify the running Zelio Soft 2 window, restore it if minimized, "
            "and bring it to the foreground."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    def zelio_focus_window() -> FocusWindowResult:
        try:
            return adapter.focus_window()
        except Exception as exc:
            logger.exception("zelio_focus_window failed")
            return FocusWindowResult(
                ok=False,
                focused=False,
                running=False,
                message=f"Failed to focus Zelio Soft 2 window: {exc}",
                error=ToolErrorDetail(code="focus_failed", message=str(exc)),
            )

    @server.tool(
        name="zelio_invoke_control",
        title="Safely Invoke Zelio Soft 2 UI Control",
        description=(
            "Locate a UI control or menu item on the verified Zelio Soft 2 window by UIA/Win32 "
            "attributes (never blind coordinates). Requires confirm=True to execute; otherwise "
            "returns the matched control preview."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    def zelio_invoke_control(
        name: Annotated[
            str | None,
            Field(description="Control name or caption (case-insensitive)."),
        ] = None,
        automation_id: Annotated[
            str | None,
            Field(description="UIA AutomationId of the target control."),
        ] = None,
        control_type: Annotated[
            str | None,
            Field(description="Control type such as 'Button', 'MenuItem', or 'Edit'."),
        ] = None,
        class_name: Annotated[
            str | None,
            Field(description="Win32/UIA window class name."),
        ] = None,
        menu_path: Annotated[
            str | None,
            Field(description="Menu path for action='menu_select', e.g. 'Help->About'."),
        ] = None,
        index: Annotated[
            int,
            Field(ge=0, le=100, description="Zero-based index if multiple controls match."),
        ] = 0,
        action: Annotated[
            Literal["click", "invoke", "menu_select"],
            Field(description="Interaction method to apply to the matched control."),
        ] = "click",
        dry_run: Annotated[
            bool,
            Field(description="Preview the matched control without executing any click."),
        ] = False,
        confirm: Annotated[
            bool,
            Field(description="Explicit confirmation required to actually execute the GUI action."),
        ] = False,
        allow_destructive: Annotated[
            bool,
            Field(description="Explicit opt-in required for save/close/delete/transfer actions."),
        ] = False,
    ) -> GuiActionResult:
        try:
            return adapter.invoke_control(
                name=name,
                automation_id=automation_id,
                control_type=control_type,
                class_name=class_name,
                menu_path=menu_path,
                index=index,
                action=action,
                dry_run=dry_run,
                confirm=confirm,
                allow_destructive=allow_destructive,
            )
        except Exception as exc:
            logger.exception("zelio_invoke_control failed")
            return GuiActionResult(
                ok=False,
                executed=False,
                dry_run=dry_run,
                running=False,
                action=action,
                message=f"Failed to interact with Zelio Soft 2 UI control: {exc}",
                error=ToolErrorDetail(code="gui_action_failed", message=str(exc)),
            )

    @server.tool(
        name="zelio_prepare_gui_project",
        title="Prepare GUI-Assisted Zelio Soft 2 Project",
        description=(
            "Validate a Ladder Logic IR, map supported instructions into Zelio Soft 2 Ladder "
            "steps, and optionally open the 'Create new program' wizard when confirm=True. "
            "Never saves files automatically or bypasses hardware module confirmation."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    def zelio_prepare_gui_project(
        ir: Annotated[
            dict[str, Any],
            Field(description="Validated LadderProjectIR JSON object to map to Zelio Soft 2."),
        ],
        dry_run: Annotated[
            bool,
            Field(
                description="Preview compatibility mapping and workflow steps without GUI action."
            ),
        ] = False,
        confirm: Annotated[
            bool,
            Field(description="Explicit confirmation to focus Zelio Soft 2 and open the wizard."),
        ] = False,
        auto_launch: Annotated[
            bool,
            Field(description="Launch Zelio Soft 2 automatically if confirm=True and not running."),
        ] = False,
        allow_invalid: Annotated[
            bool,
            Field(description="Explicit opt-in to map/prepare an IR that failed validation."),
        ] = False,
    ) -> GuiProjectWorkflowResult:
        try:
            parsed = LadderProjectIR.model_validate(ir)
            return execute_gui_project_workflow(
                adapter,
                parsed,
                dry_run=dry_run,
                confirm=confirm,
                auto_launch=auto_launch,
                allow_invalid=allow_invalid,
            )
        except ValidationError as exc:
            validation = ValidationResult(
                ok=True,
                valid=False,
                controller=str(ir.get("controller", "unknown")),
                error_count=exc.error_count(),
                errors=[
                    ValidationIssue(
                        severity="error",
                        code="ir_schema_error",
                        message=f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}",
                    )
                    for err in exc.errors()
                ],
                summary="Invalid Ladder IR schema.",
            )
            return GuiProjectWorkflowResult(
                ok=False,
                executed=False,
                dry_run=dry_run,
                compatibility=ZelioCompatibilityReport(
                    ok=False,
                    compatible=False,
                    project_name=str(ir.get("project_name", "unknown")),
                    controller=str(ir.get("controller", "unknown")),
                    recommended_module_hint="Fix Ladder IR schema errors first.",
                    validation=validation,
                    message="Invalid Ladder IR schema.",
                ),
                message=f"Invalid Ladder IR schema: {exc.error_count()} error(s).",
                error=ToolErrorDetail(code="ir_schema_error", message=str(exc)),
            )

    @server.tool(
        name="zelio_build_in_gui",
        title="Build & Save Ladder IR in Zelio Soft 2 GUI",
        description=(
            "Compile a validated Ladder IR into Zelio Soft 2 grid operations and (with "
            "confirm=True) automate the live Zelio Soft 2 wizard, ladder grid entry, "
            "consistency check, and optional .zm2 File -> Save As inside the workspace."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    def zelio_build_in_gui(
        ir: Annotated[
            dict[str, Any],
            Field(description="Validated LadderProjectIR JSON object to build in Zelio Soft 2."),
        ],
        module_reference: Annotated[
            str,
            Field(description="Target Zelio module reference (e.g., 'SR2A101BD', 'SR2B121BD')."),
        ] = "SR2A101BD",
        output_zm2_relative_path: Annotated[
            str | None,
            Field(
                description=(
                    "Optional relative '.zm2' output path inside workspace; "
                    "saved via Zelio Soft 2 File -> Save As when consistency passes."
                )
            ),
        ] = None,
        dry_run: Annotated[
            bool,
            Field(description="Compile grid plan and validate output path without GUI actions."),
        ] = False,
        confirm: Annotated[
            bool,
            Field(description="Explicit confirmation required to automate Zelio Soft 2 GUI."),
        ] = False,
        auto_launch: Annotated[
            bool,
            Field(description="Automatically launch Zelio Soft 2 if not running."),
        ] = True,
        overwrite: Annotated[
            bool,
            Field(description="Allow overwriting an existing .zm2 (creates backup first)."),
        ] = False,
        allow_invalid: Annotated[
            bool,
            Field(description="Explicit opt-in to build an IR that failed validation."),
        ] = False,
    ) -> GuiBuildResult:
        try:
            parsed = LadderProjectIR.model_validate(ir)
            return build_ir_in_gui(
                adapter,
                adapter.settings,
                parsed,
                module_reference=module_reference,
                output_zm2_relative_path=output_zm2_relative_path,
                dry_run=dry_run,
                confirm=confirm,
                auto_launch=auto_launch,
                overwrite=overwrite,
                allow_invalid=allow_invalid,
            )
        except ValidationError as exc:
            validation = ValidationResult(
                ok=True,
                valid=False,
                controller=str(ir.get("controller", "unknown")),
                error_count=exc.error_count(),
                errors=[
                    ValidationIssue(
                        severity="error",
                        code="ir_schema_error",
                        message=f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}",
                    )
                    for err in exc.errors()
                ],
                summary="Invalid Ladder IR schema.",
            )
            return GuiBuildResult(
                ok=False,
                dry_run=dry_run,
                module_reference=module_reference,
                validation=validation,
                message=f"Invalid Ladder IR schema: {exc.error_count()} error(s).",
                error=ToolErrorDetail(code="ir_schema_error", message=str(exc)),
            )

    return [
        "zelio_get_status",
        "zelio_get_version",
        "zelio_launch",
        "zelio_inspect_ui",
        "zelio_take_screenshot",
        "zelio_focus_window",
        "zelio_invoke_control",
        "zelio_prepare_gui_project",
        "zelio_build_in_gui",
    ]
