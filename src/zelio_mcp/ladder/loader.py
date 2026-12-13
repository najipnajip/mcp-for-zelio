"""Safe loader for vendor-independent Ladder Logic IR `.json` files."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from pydantic import BaseModel, ValidationError

from zelio_mcp.config import ZelioMcpSettings
from zelio_mcp.core.models import ToolErrorDetail
from zelio_mcp.ladder.exporter import resolve_workspace_json_path
from zelio_mcp.ladder.ir import LadderProjectIR
from zelio_mcp.validators.ladder_validator import (
    ValidationIssue,
    ValidationResult,
    validate_ladder_ir,
)


class LoadLadderResult(BaseModel):
    """Structured output returned by `ladder_load_ir`."""

    ok: bool = True
    loaded: bool = False
    file_path: str | None = None
    size_bytes: int | None = None
    sha256: str | None = None
    project_name: str | None = None
    controller: str | None = None
    rung_count: int | None = None
    ir: dict[str, Any] | None = None
    validation: ValidationResult | None = None
    message: str
    error: ToolErrorDetail | None = None


def load_ladder_ir(
    *,
    settings: ZelioMcpSettings,
    relative_path: str,
    validate: bool = True,
    allow_invalid: bool = True,
) -> LoadLadderResult:
    """Read, schema-parse, and optionally validate a `.json` Ladder IR inside workspace_dir."""
    target, path_error, path_message = resolve_workspace_json_path(
        settings, relative_path, action="load"
    )
    if path_error is not None or target is None:
        return LoadLadderResult(
            ok=False,
            loaded=False,
            message=path_message or "Invalid Ladder IR load path.",
            error=path_error,
        )

    if not target.is_file():
        return LoadLadderResult(
            ok=False,
            loaded=False,
            file_path=str(target),
            message=f"Ladder IR file '{target}' does not exist inside workspace.",
            error=ToolErrorDetail(
                code="project_not_found",
                message=f"File not found: '{relative_path}'.",
            ),
        )

    raw_bytes = target.read_bytes()
    size_bytes = len(raw_bytes)
    sha256 = hashlib.sha256(raw_bytes).hexdigest()

    try:
        raw_text = raw_bytes.decode("utf-8")
        payload = json.loads(raw_text)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return LoadLadderResult(
            ok=False,
            loaded=False,
            file_path=str(target),
            size_bytes=size_bytes,
            sha256=sha256,
            message=f"Failed to parse JSON from '{target}': {exc}",
            error=ToolErrorDetail(
                code="invalid_json",
                message=str(exc),
            ),
        )

    if not isinstance(payload, dict):
        return LoadLadderResult(
            ok=False,
            loaded=False,
            file_path=str(target),
            size_bytes=size_bytes,
            sha256=sha256,
            message=f"Expected a JSON object for LadderProjectIR in '{target}'.",
            error=ToolErrorDetail(
                code="ir_schema_error",
                message="Top-level JSON value must be an object matching LadderProjectIR.",
            ),
        )

    try:
        parsed = LadderProjectIR.model_validate(payload)
    except ValidationError as exc:
        issues = [
            ValidationIssue(
                severity="error",
                code="ir_schema_error",
                message=f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}",
            )
            for err in exc.errors()
        ]
        validation_res = ValidationResult(
            ok=True,
            valid=False,
            controller=str(payload.get("controller", "unknown")),
            error_count=len(issues),
            errors=issues,
            summary=f"Ladder IR schema validation failed with {len(issues)} error(s).",
        )
        raw_project_name = payload.get("project_name")
        return LoadLadderResult(
            ok=False,
            loaded=False,
            file_path=str(target),
            size_bytes=size_bytes,
            sha256=sha256,
            project_name=raw_project_name if isinstance(raw_project_name, str) else None,
            controller=str(payload.get("controller", "unknown")),
            validation=validation_res,
            message=(
                f"Loaded JSON from '{target}', but it failed Ladder IR schema parsing "
                f"({exc.error_count()} error(s))."
            ),
            error=ToolErrorDetail(
                code="ir_schema_error",
                message=validation_res.summary,
            ),
        )

    validation = validate_ladder_ir(parsed) if validate else None
    if validation is not None and not validation.valid and not allow_invalid:
        return LoadLadderResult(
            ok=False,
            loaded=False,
            file_path=str(target),
            size_bytes=size_bytes,
            sha256=sha256,
            project_name=parsed.project_name,
            controller=parsed.controller,
            rung_count=len(parsed.program.rungs),
            validation=validation,
            message=(
                f"Loaded '{target}', but static validation failed "
                f"({validation.error_count} error(s)) with allow_invalid=False."
            ),
            error=ToolErrorDetail(
                code="validation_failed",
                message=validation.summary,
            ),
        )

    status_note = ""
    if validation is not None and not validation.valid:
        status_note = f" (draft loaded with {validation.error_count} validation error(s))"
    return LoadLadderResult(
        ok=True,
        loaded=True,
        file_path=str(target),
        size_bytes=size_bytes,
        sha256=sha256,
        project_name=parsed.project_name,
        controller=parsed.controller,
        rung_count=len(parsed.program.rungs),
        ir=parsed.model_dump(),
        validation=validation,
        message=(
            f"Loaded Ladder IR '{parsed.project_name}' ({len(parsed.program.rungs)} rung(s)) "
            f"from '{target}'{status_note}."
        ),
    )
