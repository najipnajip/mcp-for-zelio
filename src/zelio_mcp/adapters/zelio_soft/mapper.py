"""Compatibility mapper from vendor-independent Ladder IR to Zelio Soft 2 concepts."""

from __future__ import annotations

from pydantic import BaseModel, Field

from zelio_mcp.ladder.ir import (
    CounterElement,
    LadderElement,
    LadderProjectIR,
    NormallyClosedContact,
    NormallyOpenContact,
    OutputCoil,
    ParallelBranchElement,
    ResetCoil,
    SetCoil,
    TimerElement,
)
from zelio_mcp.validators.ladder_validator import ValidationResult, validate_ladder_ir

_PROFILE_MODULE_HINTS: dict[str, str] = {
    "unknown": "Prompt user to choose exact Zelio module family in 'Module selection'.",
    "generic_ladder": (
        "Choose a Zelio module matching the referenced I/O count and timers/counters."
    ),
    "zelio_sr2_12io": "Compact 12 I/O category (e.g., SR2B121BD / SR2B121FU), Ladder language.",
    "zelio_sr3_26io": "Modular 26 I/O category (e.g., SR3B261BD), Ladder language.",
}


class MappedElementInstruction(BaseModel):
    """Translation of one Ladder IR node into a Zelio Soft 2 Ladder instruction."""

    ir_type: str
    address: str | None = None
    zelio_notation: str
    entry_mode: str = "manual_ladder_editor"
    notes: str | None = None


class MappedRungWorkflow(BaseModel):
    """Mapped Zelio Soft 2 Ladder representation for a single rung."""

    rung_id: int
    description: str
    instructions: list[MappedElementInstruction] = Field(default_factory=list)


class ZelioCompatibilityReport(BaseModel):
    """Compatibility and mapping report for translating Ladder IR to Zelio Soft 2."""

    ok: bool = True
    compatible: bool
    project_name: str
    controller: str
    recommended_module_hint: str
    validation: ValidationResult
    mapped_rungs: list[MappedRungWorkflow] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    message: str


def _map_element(elem: LadderElement) -> list[MappedElementInstruction]:
    if isinstance(elem, NormallyOpenContact):
        return [
            MappedElementInstruction(
                ir_type="normally_open",
                address=elem.address,
                zelio_notation=f"NO Contact [{elem.address}]",
            )
        ]
    if isinstance(elem, NormallyClosedContact):
        return [
            MappedElementInstruction(
                ir_type="normally_closed",
                address=elem.address,
                zelio_notation=f"NC Contact [/{elem.address}]",
            )
        ]
    if isinstance(elem, OutputCoil):
        return [
            MappedElementInstruction(
                ir_type="coil",
                address=elem.address,
                zelio_notation=f"Direct Coil ([{elem.address}])",
            )
        ]
    if isinstance(elem, SetCoil):
        return [
            MappedElementInstruction(
                ir_type="set_coil",
                address=elem.address,
                zelio_notation=f"Set Coil (S {elem.address})",
            )
        ]
    if isinstance(elem, ResetCoil):
        return [
            MappedElementInstruction(
                ir_type="reset_coil",
                address=elem.address,
                zelio_notation=f"Reset Coil (R {elem.address})",
            )
        ]
    if isinstance(elem, TimerElement):
        mode_map = {
            "on_delay": "Function A (On-delay / Active, control held)",
            "off_delay": "Function C (Off-delay)",
            "pulse": "Function B (Pulse / One-shot)",
        }
        return [
            MappedElementInstruction(
                ir_type="timer",
                address=elem.address,
                zelio_notation=f"Timer Command (T{elem.address[1:]}) preset={elem.preset_ms} ms",
                notes=mode_map.get(elem.mode, elem.mode),
            )
        ]
    if isinstance(elem, CounterElement):
        return [
            MappedElementInstruction(
                ir_type="counter",
                address=elem.address,
                zelio_notation=f"Counter Command (C{elem.address[1:]}) preset={elem.preset}",
                notes=f"Direction mode: {elem.mode}",
            )
        ]
    if isinstance(elem, ParallelBranchElement):
        branch_texts: list[str] = []
        for branch in elem.branches:
            parts = [item.zelio_notation for node in branch for item in _map_element(node)]
            branch_texts.append(" -> ".join(parts))
        return [
            MappedElementInstruction(
                ir_type="parallel",
                zelio_notation="Parallel OR Branch (" + " || ".join(branch_texts) + ")",
                notes="Connect vertical link between branches in the Zelio Ladder grid.",
            )
        ]
    return []


def map_ir_to_zelio_workflow(
    ir: LadderProjectIR,
    *,
    allow_invalid: bool = False,
) -> ZelioCompatibilityReport:
    """Validate Ladder IR and map supported instructions to Zelio Soft 2 Ladder terms."""
    validation = validate_ladder_ir(ir)
    limitations = [
        (
            "Zelio Soft 2 ladder canvas (MDIClient Workspace, automation_id='59648') is "
            "custom-drawn MFC UI and does not expose individual rung cells via UI Automation."
        ),
        (
            "Module reference selection in 'Module selection' (#32770) depends on the user's "
            "target hardware and should be confirmed interactively."
        ),
        (
            "Proprietary '.zm2' project files are not written directly by MCP for Zelio; saving "
            "remains an explicit user-confirmed action inside Zelio Soft 2."
        ),
    ]

    if not validation.valid and not allow_invalid:
        return ZelioCompatibilityReport(
            ok=False,
            compatible=False,
            project_name=ir.project_name,
            controller=validation.controller,
            recommended_module_hint=_PROFILE_MODULE_HINTS.get(
                validation.controller, _PROFILE_MODULE_HINTS["unknown"]
            ),
            validation=validation,
            mapped_rungs=[],
            limitations=limitations,
            message=(
                "IR-to-Zelio mapping refused because Ladder IR failed validation. "
                "Fix validation errors first or set allow_invalid=True."
            ),
        )

    mapped_rungs: list[MappedRungWorkflow] = []
    for rung in ir.program.rungs:
        instructions: list[MappedElementInstruction] = []
        for elem in rung.elements:
            instructions.extend(_map_element(elem))
        mapped_rungs.append(
            MappedRungWorkflow(
                rung_id=rung.id,
                description=rung.description or f"Rung {rung.id}",
                instructions=instructions,
            )
        )

    return ZelioCompatibilityReport(
        ok=True,
        compatible=validation.valid,
        project_name=ir.project_name,
        controller=validation.controller,
        recommended_module_hint=_PROFILE_MODULE_HINTS.get(
            validation.controller, _PROFILE_MODULE_HINTS["unknown"]
        ),
        validation=validation,
        mapped_rungs=mapped_rungs,
        limitations=limitations,
        message=(
            f"Mapped {len(mapped_rungs)} validated rung(s) for '{ir.project_name}' "
            f"(profile='{validation.controller}')."
        ),
    )
