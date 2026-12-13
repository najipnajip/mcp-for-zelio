"""MCP tools for vendor-independent Ladder Logic IR generation, validation, and export."""

from __future__ import annotations

import logging
from typing import Annotated, Any

from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field, ValidationError

from zelio_mcp.config import ZelioMcpSettings
from zelio_mcp.core.models import ToolErrorDetail
from zelio_mcp.ladder.explainer import ExplainLadderResult, explain_ladder_ir
from zelio_mcp.ladder.exporter import ExportLadderResult, export_ladder_ir
from zelio_mcp.ladder.generator import GenerateLadderResult, generate_ladder_ir
from zelio_mcp.ladder.ir import LadderProjectIR
from zelio_mcp.ladder.loader import LoadLadderResult, load_ladder_ir
from zelio_mcp.simulator.engine import (
    SimulationResult,
    SimulationStepInput,
    simulate_ladder_ir,
)
from zelio_mcp.validators.ladder_validator import (
    ValidationIssue,
    ValidationResult,
    validate_ladder_ir,
)

logger = logging.getLogger("zelio_mcp.tools.ladder")


def _parse_ir(ir_payload: dict[str, Any]) -> LadderProjectIR:
    return LadderProjectIR.model_validate(ir_payload)


def register_ladder_tools(server: MCPServer, settings: ZelioMcpSettings) -> list[str]:
    """Register Milestone 4 ladder logic MCP tools on the server."""

    @server.tool(
        name="ladder_generate",
        title="Generate Ladder Logic IR",
        description=(
            "Generate a vendor-independent Ladder Logic IR from natural-language requirements "
            "or explicit rung definitions, and immediately validate it against the selected "
            "controller profile (defaults to conservative 'unknown')."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    def ladder_generate(
        requirements: Annotated[
            str,
            Field(description="Natural-language automation requirement or sequence description."),
        ],
        project_name: Annotated[
            str,
            Field(description="Logical name for the generated ladder project."),
        ] = "ladder_project",
        controller: Annotated[
            str,
            Field(
                description=(
                    "Target controller profile ('unknown', 'generic_ladder', "
                    "'zelio_sr2_12io', or 'zelio_sr3_26io')."
                )
            ),
        ] = "unknown",
        rungs: Annotated[
            list[dict[str, Any]] | None,
            Field(
                description="Optional explicit ladder rungs in IR format to assemble and validate."
            ),
        ] = None,
        symbols: Annotated[
            dict[str, str] | None,
            Field(description="Optional address-to-symbol map, e.g. {'I1': 'Start_PB'}."),
        ] = None,
    ) -> GenerateLadderResult:
        try:
            return generate_ladder_ir(
                requirements=requirements,
                project_name=project_name,
                controller=controller,
                rungs=rungs,
                symbols=symbols,
            )
        except ValidationError as exc:
            return GenerateLadderResult(
                ok=False,
                pattern_used="invalid_input",
                notes=[str(exc)],
                message=f"Invalid explicit rung structure: {exc.error_count()} schema error(s).",
            )
        except Exception as exc:
            logger.exception("ladder_generate failed")
            return GenerateLadderResult(
                ok=False,
                pattern_used="error",
                notes=[str(exc)],
                message=f"Failed to generate ladder IR: {exc}",
            )

    @server.tool(
        name="ladder_validate",
        title="Validate Ladder Logic IR",
        description=(
            "Validate a Ladder Logic IR document for address validity, duplicate/conflicting "
            "coils, timer/counter configs, unreachable contacts, unused variables, rung "
            "structure, and controller profile instruction compatibility."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    def ladder_validate(
        ir: Annotated[
            dict[str, Any],
            Field(description="LadderProjectIR JSON object to validate."),
        ],
    ) -> ValidationResult:
        try:
            parsed = _parse_ir(ir)
            return validate_ladder_ir(parsed)
        except ValidationError as exc:
            issues = [
                ValidationIssue(
                    severity="error",
                    code="ir_schema_error",
                    message=f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}",
                )
                for err in exc.errors()
            ]
            return ValidationResult(
                ok=True,
                valid=False,
                controller=str(ir.get("controller", "unknown")),
                error_count=len(issues),
                errors=issues,
                summary=f"Ladder IR schema validation failed with {len(issues)} error(s).",
            )
        except Exception as exc:
            logger.exception("ladder_validate failed")
            return ValidationResult(
                ok=False,
                valid=False,
                controller=str(ir.get("controller", "unknown")),
                error_count=1,
                errors=[
                    ValidationIssue(
                        severity="error",
                        code="validation_exception",
                        message=str(exc),
                    )
                ],
                summary=f"Validation aborted due to unexpected error: {exc}",
            )

    @server.tool(
        name="ladder_explain",
        title="Explain Ladder Logic IR",
        description=(
            "Generate a human-readable rung-by-rung explanation, ASCII ladder diagram, "
            "I/O summary, and validation report for a Ladder Logic IR document."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    def ladder_explain(
        ir: Annotated[
            dict[str, Any],
            Field(description="LadderProjectIR JSON object to explain."),
        ],
    ) -> ExplainLadderResult:
        try:
            parsed = _parse_ir(ir)
            return explain_ladder_ir(parsed)
        except ValidationError as exc:
            return ExplainLadderResult(
                ok=False,
                project_name=str(ir.get("project_name", "unknown")),
                controller=str(ir.get("controller", "unknown")),
                validation=ValidationResult(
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
                ),
                message=f"Cannot explain invalid Ladder IR: {exc.error_count()} schema error(s).",
            )

    @server.tool(
        name="ladder_export_ir",
        title="Export Ladder Logic IR",
        description=(
            "Validate and export a Ladder Logic IR document as formatted JSON. "
            "When relative_path is provided, writes only '.json' inside the workspace and requires "
            "overwrite=True and confirm=True before replacing an existing file."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    def ladder_export_ir(
        ir: Annotated[
            dict[str, Any],
            Field(description="LadderProjectIR JSON object to export."),
        ],
        relative_path: Annotated[
            str | None,
            Field(
                description="Optional '.json' path inside workspace; omit to return JSON only."
            ),
        ] = None,
        dry_run: Annotated[
            bool,
            Field(description="Validate and preview target path/JSON without writing to disk."),
        ] = False,
        overwrite: Annotated[
            bool,
            Field(
                description="Allow replacing an existing file (must be paired with confirm=True)."
            ),
        ] = False,
        confirm: Annotated[
            bool,
            Field(description="Explicit confirmation required to overwrite an existing file."),
        ] = False,
        allow_invalid: Annotated[
            bool,
            Field(description="Allow exporting draft IR even when validation reports errors."),
        ] = False,
    ) -> ExportLadderResult:
        try:
            parsed = _parse_ir(ir)
            return export_ladder_ir(
                parsed,
                settings=settings,
                relative_path=relative_path,
                dry_run=dry_run,
                overwrite=overwrite,
                confirm=confirm,
                allow_invalid=allow_invalid,
            )
        except ValidationError as exc:
            return ExportLadderResult(
                ok=False,
                exported=False,
                dry_run=dry_run,
                message=f"Invalid Ladder IR schema: {exc.error_count()} error(s).",
                error=ToolErrorDetail(code="ir_schema_error", message=str(exc)),
            )

    @server.tool(
        name="ladder_load_ir",
        title="Load Ladder Logic IR",
        description=(
            "Read and schema-parse a Ladder Logic IR '.json' file from inside "
            "ZELIO_MCP_WORKSPACE_DIR, returning the structured IR payload ready for "
            "ladder_simulate, ladder_explain, or zelio_build_in_gui."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    def ladder_load_ir(
        relative_path: Annotated[
            str,
            Field(description="Relative '.json' file path inside ZELIO_MCP_WORKSPACE_DIR."),
        ],
        validate: Annotated[
            bool,
            Field(description="Run static ladder validation after loading and parsing the IR."),
        ] = True,
        allow_invalid: Annotated[
            bool,
            Field(
                description=(
                    "Allow returning draft IR even when static validation reports errors "
                    "(set False to fail on validation errors)."
                )
            ),
        ] = True,
    ) -> LoadLadderResult:
        return load_ladder_ir(
            settings=settings,
            relative_path=relative_path,
            validate=validate,
            allow_invalid=allow_invalid,
        )

    @server.tool(
        name="ladder_simulate",
        title="Simulate Ladder Logic IR",
        description=(
            "Run an independent software-only scan-cycle simulation of a validated Ladder Logic "
            "IR across a sequence of input stimuli and time steps. Clearly distinct from the "
            "official Zelio Soft 2 simulator."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    def ladder_simulate(
        ir: Annotated[
            dict[str, Any],
            Field(description="LadderProjectIR JSON object to simulate."),
        ],
        steps: Annotated[
            list[dict[str, Any]],
            Field(
                description=(
                    "Ordered simulation steps, each with {'inputs': {...}, 'dt_ms': 100, "
                    "'repeat': 1, 'note': '...'}."
                )
            ),
        ],
        initial_bits: Annotated[
            dict[str, bool] | None,
            Field(description="Optional initial bit states before step 1."),
        ] = None,
        allow_invalid: Annotated[
            bool,
            Field(description="Explicit opt-in required to simulate IR that failed validation."),
        ] = False,
        include_rung_traces: Annotated[
            bool,
            Field(description="Include per-rung execution trace details for debugging."),
        ] = True,
    ) -> SimulationResult:
        try:
            parsed_ir = _parse_ir(ir)
            parsed_steps = [SimulationStepInput.model_validate(step) for step in steps]
            return simulate_ladder_ir(
                parsed_ir,
                steps=parsed_steps,
                initial_bits=initial_bits,
                allow_invalid=allow_invalid,
                include_rung_traces=include_rung_traces,
            )
        except ValidationError as exc:
            return SimulationResult(
                ok=False,
                project_name=str(ir.get("project_name", "unknown")),
                controller=str(ir.get("controller", "unknown")),
                validation=ValidationResult(
                    ok=True,
                    valid=False,
                    controller=str(ir.get("controller", "unknown")),
                    error_count=exc.error_count(),
                    errors=[
                        ValidationIssue(
                            severity="error",
                            code="simulation_schema_error",
                            message=f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}",
                        )
                        for err in exc.errors()
                    ],
                    summary="Invalid simulation input schema.",
                ),
                message=f"Invalid simulation schema: {exc.error_count()} error(s).",
                error=ToolErrorDetail(code="simulation_schema_error", message=str(exc)),
            )

    return [
        "ladder_generate",
        "ladder_validate",
        "ladder_explain",
        "ladder_export_ir",
        "ladder_load_ir",
        "ladder_simulate",
    ]
