"""Safe exporter for vendor-independent Ladder Logic IR JSON."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel

from zelio_mcp.config import ZelioMcpSettings
from zelio_mcp.core.models import ToolErrorDetail
from zelio_mcp.ladder.ir import LadderProjectIR
from zelio_mcp.validators.ladder_validator import ValidationResult, validate_ladder_ir


class ExportLadderResult(BaseModel):
    """Structured output returned by `ladder_export_ir`."""

    ok: bool = True
    exported: bool = False
    dry_run: bool = False
    confirmation_required: bool = False
    file_path: str | None = None
    ir_json: str | None = None
    validation: ValidationResult | None = None
    message: str
    error: ToolErrorDetail | None = None


def resolve_workspace_json_path(
    settings: ZelioMcpSettings,
    relative_path: str,
    *,
    action: str = "access",
) -> tuple[Path | None, ToolErrorDetail | None, str | None]:
    """Validate and resolve a workspace-relative `.json` path without escaping the root."""
    cleaned = relative_path.strip()
    if not cleaned:
        return (
            None,
            ToolErrorDetail(
                code="project_access_error",
                message="A non-empty relative '.json' file path is required.",
            ),
            f"Cannot {action} Ladder IR without a non-empty relative '.json' file path.",
        )

    if not cleaned.lower().endswith(".json"):
        return (
            None,
            ToolErrorDetail(
                code="safety_policy_error",
                message="Ladder IR file path must end with '.json'.",
            ),
            (
                f"Ladder IR {action} only permits '.json' files. "
                "Proprietary extensions such as '.zm2' or '.z2b' are not permitted."
            ),
        )

    workspace_root = settings.workspace_dir.expanduser().resolve()
    target: Path = (workspace_root / cleaned).resolve()
    if not target.is_relative_to(workspace_root):
        return (
            None,
            ToolErrorDetail(
                code="project_access_error",
                message="File path must remain inside ZELIO_MCP_WORKSPACE_DIR.",
            ),
            f"Ladder IR {action} path escapes the configured project workspace.",
        )

    return target, None, None


def export_ladder_ir(
    ir: LadderProjectIR,
    *,
    settings: ZelioMcpSettings,
    relative_path: str | None = None,
    dry_run: bool = False,
    overwrite: bool = False,
    confirm: bool = False,
    allow_invalid: bool = False,
) -> ExportLadderResult:
    """Validate and optionally export LadderProjectIR as JSON inside workspace_dir."""
    validation = validate_ladder_ir(ir)
    if not validation.valid and not allow_invalid:
        return ExportLadderResult(
            ok=False,
            exported=False,
            dry_run=dry_run,
            validation=validation,
            message=(
                "Export blocked because Ladder IR failed validation. "
                "Fix validation errors or pass allow_invalid=True for draft export."
            ),
            error=ToolErrorDetail(
                code="validation_failed",
                message=validation.summary,
            ),
        )

    serialized = ir.model_dump_json(indent=2) + "\n"
    if not relative_path:
        return ExportLadderResult(
            ok=True,
            exported=False,
            dry_run=dry_run,
            ir_json=serialized,
            validation=validation,
            message="Serialized validated Ladder IR to JSON (no file path specified).",
        )

    target, path_error, path_message = resolve_workspace_json_path(
        settings, relative_path, action="export"
    )
    if path_error is not None or target is None:
        return ExportLadderResult(
            ok=False,
            exported=False,
            dry_run=dry_run,
            validation=validation,
            message=path_message or "Invalid Ladder IR export path.",
            error=path_error,
        )

    if dry_run:
        return ExportLadderResult(
            ok=True,
            exported=False,
            dry_run=True,
            file_path=str(target),
            ir_json=serialized,
            validation=validation,
            message=f"Dry run: validated Ladder IR would be exported to '{target}'.",
        )

    if target.exists() and not (overwrite and confirm):
        return ExportLadderResult(
            ok=False,
            exported=False,
            dry_run=False,
            confirmation_required=True,
            file_path=str(target),
            validation=validation,
            message=(
                f"Target file '{target}' already exists. "
                "Pass overwrite=True and confirm=True to replace it."
            ),
            error=ToolErrorDetail(
                code="confirmation_required",
                message="Refusing to overwrite existing file without explicit confirmation.",
            ),
        )

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(serialized, encoding="utf-8")
    return ExportLadderResult(
        ok=True,
        exported=True,
        dry_run=False,
        file_path=str(target),
        ir_json=serialized,
        validation=validation,
        message=f"Exported validated Ladder IR to '{target}'.",
    )
