"""Human-readable ladder logic explainer and ASCII diagram renderer."""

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


class RungExplanation(BaseModel):
    """Explanation and ASCII diagram for one ladder rung."""

    rung_id: int
    description: str
    condition_summary: str
    action_summary: str
    ascii_diagram: str


class ExplainLadderResult(BaseModel):
    """Structured output returned by `ladder_explain`."""

    ok: bool = True
    project_name: str
    controller: str
    rungs: list[RungExplanation] = Field(default_factory=list)
    io_summary: dict[str, list[str]] = Field(default_factory=dict)
    validation: ValidationResult
    disclaimer: str = (
        "Explanation generated from MCP for Zelio Ladder IR; verify all safety interlocks and "
        "hardware mappings independently before real-world deployment."
    )
    message: str


def _label(addr: str, symbols: dict[str, str]) -> str:
    sym = symbols.get(addr)
    return f"{addr} ({sym})" if sym else addr


def _describe_condition(elem: LadderElement, symbols: dict[str, str]) -> str:
    if isinstance(elem, NormallyOpenContact):
        return f"{_label(elem.address, symbols)} is ON"
    if isinstance(elem, NormallyClosedContact):
        return f"{_label(elem.address, symbols)} is OFF"
    if isinstance(elem, ParallelBranchElement):
        branch_strs: list[str] = []
        for branch in elem.branches:
            parts = [_describe_condition(c, symbols) for c in branch if c.type in {
                "normally_open", "normally_closed", "parallel"
            }]
            if parts:
                branch_strs.append("(" + " AND ".join(parts) + ")" if len(parts) > 1 else parts[0])
        return "(" + " OR ".join(branch_strs) + ")" if branch_strs else "<empty branch>"
    return ""


def _describe_action(elem: LadderElement, symbols: dict[str, str]) -> str:
    if isinstance(elem, OutputCoil):
        return f"energize {_label(elem.address, symbols)}"
    if isinstance(elem, SetCoil):
        return f"SET (latch) {_label(elem.address, symbols)}"
    if isinstance(elem, ResetCoil):
        return f"RESET {_label(elem.address, symbols)}"
    if isinstance(elem, TimerElement):
        return (
            f"run {elem.mode} timer {_label(elem.address, symbols)} "
            f"(preset={elem.preset_ms} ms)"
        )
    if isinstance(elem, CounterElement):
        return (
            f"pulse {elem.mode} counter {_label(elem.address, symbols)} "
            f"(preset={elem.preset})"
        )
    if isinstance(elem, ParallelBranchElement):
        acts = [_describe_action(c, symbols) for br in elem.branches for c in br]
        return "; ".join(a for a in acts if a)
    return ""


def _render_element_ascii(elem: LadderElement) -> str:
    if isinstance(elem, NormallyOpenContact):
        return f"-[ {elem.address} ]-"
    if isinstance(elem, NormallyClosedContact):
        return f"-[/{elem.address} ]-"
    if isinstance(elem, OutputCoil):
        return f"-( {elem.address} )-"
    if isinstance(elem, SetCoil):
        return f"-(S {elem.address})-"
    if isinstance(elem, ResetCoil):
        return f"-(R {elem.address})-"
    if isinstance(elem, TimerElement):
        return f"-[TMR {elem.address}:{elem.preset_ms}ms]-"
    if isinstance(elem, CounterElement):
        return f"-[CNT {elem.address}:{elem.preset}]-"
    if isinstance(elem, ParallelBranchElement):
        branch_rendered = ["".join(_render_element_ascii(c) for c in br) for br in elem.branches]
        return "(" + " || ".join(branch_rendered) + ")"
    return "-[?]-"


def explain_ladder_ir(ir: LadderProjectIR) -> ExplainLadderResult:
    """Produce rung-by-rung logic explanations, ASCII diagrams, and I/O summary."""
    validation = validate_ladder_ir(ir)
    explanations: list[RungExplanation] = []

    inputs: set[str] = set()
    outputs: set[str] = set()
    relays: set[str] = set()
    timers: set[str] = set()
    counters: set[str] = set()

    for addr in validation.referenced_addresses:
        if addr.startswith("I"):
            inputs.add(addr)
        elif addr.startswith("Q"):
            outputs.add(addr)
        elif addr.startswith("M"):
            relays.add(addr)
        elif addr.startswith("T"):
            timers.add(addr)
        elif addr.startswith("C"):
            counters.add(addr)

    for rung in ir.program.rungs:
        cond_parts: list[str] = []
        act_parts: list[str] = []
        ascii_parts: list[str] = []
        for elem in rung.elements:
            ascii_parts.append(_render_element_ascii(elem))
            cond = _describe_condition(elem, ir.symbols)
            if cond:
                cond_parts.append(cond)
            act = _describe_action(elem, ir.symbols)
            if act:
                act_parts.append(act)

        cond_text = " AND ".join(cond_parts) if cond_parts else "ALWAYS (unconditional)"
        act_text = "; ".join(act_parts) if act_parts else "<no output>"
        ascii_line = f"R{rung.id:02d}: |" + "".join(ascii_parts) + "|"

        explanations.append(
            RungExplanation(
                rung_id=rung.id,
                description=rung.description or f"Rung {rung.id}",
                condition_summary=f"WHEN {cond_text}",
                action_summary=f"THEN {act_text}",
                ascii_diagram=ascii_line,
            )
        )

    io_summary = {
        "inputs": sorted(inputs),
        "outputs": sorted(outputs),
        "internal_relays": sorted(relays),
        "timers": sorted(timers),
        "counters": sorted(counters),
    }

    return ExplainLadderResult(
        ok=True,
        project_name=ir.project_name,
        controller=validation.controller,
        rungs=explanations,
        io_summary=io_summary,
        validation=validation,
        message=f"Explained {len(explanations)} rung(s) for '{ir.project_name}'.",
    )
