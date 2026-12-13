"""Static validator for vendor-independent Ladder Logic IR."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field

from zelio_mcp.ladder.ir import (
    CounterElement,
    LadderElement,
    LadderProjectIR,
    LadderRung,
    NormallyClosedContact,
    NormallyOpenContact,
    OutputCoil,
    ParallelBranchElement,
    ResetCoil,
    SetCoil,
    TimerElement,
)
from zelio_mcp.ladder.profiles import ControllerProfile, get_controller_profile

Severity = Literal["error", "warning", "info"]

_CONTACT_TYPES = frozenset({"normally_open", "normally_closed"})
_OUTPUT_TYPES = frozenset({"coil", "set_coil", "reset_coil", "timer", "counter"})


class ValidationIssue(BaseModel):
    """Single validation diagnostic with severity and location."""

    severity: Severity
    code: str
    message: str
    rung_id: int | None = None
    address: str | None = None
    suggestion: str | None = None


class ValidationResult(BaseModel):
    """Structured output returned by `validate_ladder_ir`."""

    ok: bool = True
    valid: bool
    controller: str
    error_count: int = 0
    warning_count: int = 0
    info_count: int = 0
    errors: list[ValidationIssue] = Field(default_factory=list)
    warnings: list[ValidationIssue] = Field(default_factory=list)
    info: list[ValidationIssue] = Field(default_factory=list)
    referenced_addresses: list[str] = Field(default_factory=list)
    summary: str


@dataclass
class _AuditState:
    issues: list[ValidationIssue] = field(default_factory=list)
    read_addresses: set[str] = field(default_factory=set)
    standard_coil_rungs: dict[str, list[int]] = field(default_factory=lambda: defaultdict(list))
    set_coil_rungs: dict[str, list[int]] = field(default_factory=lambda: defaultdict(list))
    reset_coil_rungs: dict[str, list[int]] = field(default_factory=lambda: defaultdict(list))
    timer_rungs: dict[str, list[int]] = field(default_factory=lambda: defaultdict(list))
    counter_rungs: dict[str, list[int]] = field(default_factory=lambda: defaultdict(list))

    def add(
        self,
        severity: Severity,
        code: str,
        message: str,
        *,
        rung_id: int | None = None,
        address: str | None = None,
        suggestion: str | None = None,
    ) -> None:
        self.issues.append(
            ValidationIssue(
                severity=severity,
                code=code,
                message=message,
                rung_id=rung_id,
                address=address,
                suggestion=suggestion,
            )
        )


def _contains_output(element: LadderElement) -> bool:
    if element.type in _OUTPUT_TYPES:
        return True
    if isinstance(element, ParallelBranchElement):
        return any(_contains_output(child) for branch in element.branches for child in branch)
    return False


def _contains_contact(element: LadderElement) -> bool:
    if element.type in _CONTACT_TYPES:
        return True
    if isinstance(element, ParallelBranchElement):
        return any(_contains_contact(child) for branch in element.branches for child in branch)
    return False


def _collect_direct_contradictions(
    elements: list[LadderElement],
    *,
    rung_id: int,
    state: _AuditState,
) -> None:
    no_addrs: set[str] = set()
    nc_addrs: set[str] = set()
    for elem in elements:
        if isinstance(elem, NormallyOpenContact):
            no_addrs.add(elem.address)
        elif isinstance(elem, NormallyClosedContact):
            nc_addrs.add(elem.address)
        elif isinstance(elem, ParallelBranchElement):
            for branch in elem.branches:
                _collect_direct_contradictions(branch, rung_id=rung_id, state=state)

    for addr in sorted(no_addrs & nc_addrs):
        state.add(
            "warning",
            "contradictory_series_contacts",
            f"Rung {rung_id} places both NO and NC contacts for '{addr}' in the same series path; "
            "this path can never conduct (unreachable logic).",
            rung_id=rung_id,
            address=addr,
            suggestion=(
                f"Remove the contradictory '{addr}' contact or move one into a parallel branch."
            ),
        )


def _validate_element(
    elem: LadderElement,
    *,
    rung_id: int,
    depth: int,
    profile: ControllerProfile,
    state: _AuditState,
    rung_sets: set[str],
    rung_resets: set[str],
) -> None:
    if elem.type not in profile.supported_elements:
        state.add(
            "error",
            "unsupported_instruction",
            f"Instruction '{elem.type}' on rung {rung_id} is not supported by controller "
            f"profile '{profile.profile_id}'.",
            rung_id=rung_id,
            address=getattr(elem, "address", None),
            suggestion="Select a controller profile that supports this instruction.",
        )

    if isinstance(elem, ParallelBranchElement):
        if depth > profile.max_nesting_depth:
            state.add(
                "error",
                "nesting_depth_exceeded",
                f"Parallel branch nesting depth ({depth}) on rung {rung_id} exceeds maximum "
                f"{profile.max_nesting_depth}.",
                rung_id=rung_id,
            )
            return
        if not elem.branches:
            state.add(
                "error",
                "empty_parallel_block",
                f"Parallel block on rung {rung_id} has no branches.",
                rung_id=rung_id,
            )
            return
        if len(elem.branches) == 1:
            state.add(
                "warning",
                "single_branch_parallel",
                f"Parallel block on rung {rung_id} has only one branch and can be simplified.",
                rung_id=rung_id,
            )
        for idx, branch in enumerate(elem.branches, start=1):
            if not branch:
                state.add(
                    "error",
                    "empty_parallel_branch",
                    f"Parallel branch #{idx} on rung {rung_id} is empty.",
                    rung_id=rung_id,
                )
                continue
            _validate_sequence(
                branch,
                rung_id=rung_id,
                depth=depth + 1,
                profile=profile,
                state=state,
                rung_sets=rung_sets,
                rung_resets=rung_resets,
            )
        return

    addr = elem.address
    valid_addr, addr_err, addr_range = profile.validate_address(addr)
    if not valid_addr:
        state.add(
            "error",
            "invalid_address",
            addr_err or f"Invalid address '{addr}' on rung {rung_id}.",
            rung_id=rung_id,
            address=addr,
        )

    if isinstance(elem, (NormallyOpenContact, NormallyClosedContact)):
        state.read_addresses.add(addr)
        if addr_range is not None and addr_range.prefix == "Q":
            state.add(
                "info",
                "output_feedback_contact",
                f"Rung {rung_id} reads output bit '{addr}' as a contact "
                "(seal-in/feedback pattern).",
                rung_id=rung_id,
                address=addr,
            )
        return

    if addr_range is not None and not addr_range.writable:
        state.add(
            "error",
            "write_to_input_address",
            (
                f"Cannot write to read-only input address '{addr}' using '{elem.type}' "
                f"on rung {rung_id}."
            ),
            rung_id=rung_id,
            address=addr,
            suggestion=(
                "Target an output (Q), internal relay (M), timer (T), or counter (C) address."
            ),
        )

    if isinstance(elem, OutputCoil):
        if addr_range is not None and addr_range.prefix in {"T", "C"}:
            state.add(
                "error",
                "invalid_coil_target",
                f"Standard coil on rung {rung_id} cannot directly target '{addr}'; "
                "use a timer/counter element or reset_coil.",
                rung_id=rung_id,
                address=addr,
            )
        state.standard_coil_rungs[addr].append(rung_id)

    elif isinstance(elem, SetCoil):
        if addr_range is not None and addr_range.prefix in {"T", "C"}:
            state.add(
                "error",
                "invalid_coil_target",
                f"Set coil on rung {rung_id} cannot target timer/counter '{addr}'.",
                rung_id=rung_id,
                address=addr,
            )
        state.set_coil_rungs[addr].append(rung_id)
        rung_sets.add(addr)

    elif isinstance(elem, ResetCoil):
        state.reset_coil_rungs[addr].append(rung_id)
        rung_resets.add(addr)

    elif isinstance(elem, TimerElement):
        if addr_range is not None and addr_range.prefix != "T":
            state.add(
                "error",
                "invalid_timer_address",
                f"Timer element on rung {rung_id} must use a 'T' address, got '{addr}'.",
                rung_id=rung_id,
                address=addr,
            )
        if elem.preset_ms <= 0:
            state.add(
                "error",
                "invalid_timer_preset",
                f"Timer '{addr}' on rung {rung_id} has non-positive preset_ms={elem.preset_ms}.",
                rung_id=rung_id,
                address=addr,
                suggestion="Set preset_ms to a positive integer (e.g., 1000 for 1 second).",
            )
        if profile.supported_timer_modes and elem.mode not in profile.supported_timer_modes:
            state.add(
                "error",
                "unsupported_timer_mode",
                f"Timer mode '{elem.mode}' on '{addr}' is not supported by '{profile.profile_id}'.",
                rung_id=rung_id,
                address=addr,
            )
        state.timer_rungs[addr].append(rung_id)

    elif isinstance(elem, CounterElement):
        if addr_range is not None and addr_range.prefix != "C":
            state.add(
                "error",
                "invalid_counter_address",
                f"Counter element on rung {rung_id} must use a 'C' address, got '{addr}'.",
                rung_id=rung_id,
                address=addr,
            )
        if elem.preset <= 0:
            state.add(
                "error",
                "invalid_counter_preset",
                f"Counter '{addr}' on rung {rung_id} has non-positive preset={elem.preset}.",
                rung_id=rung_id,
                address=addr,
                suggestion="Set counter preset to >= 1.",
            )
        if (
            profile.supported_counter_modes
            and elem.mode not in profile.supported_counter_modes
        ):
            state.add(
                "error",
                "unsupported_counter_mode",
                f"Counter mode '{elem.mode}' on '{addr}' is not supported by "
                f"'{profile.profile_id}'.",
                rung_id=rung_id,
                address=addr,
            )
        state.counter_rungs[addr].append(rung_id)


def _validate_sequence(
    elements: list[LadderElement],
    *,
    rung_id: int,
    depth: int,
    profile: ControllerProfile,
    state: _AuditState,
    rung_sets: set[str],
    rung_resets: set[str],
) -> None:
    seen_output = False
    for elem in elements:
        has_output = _contains_output(elem)
        has_contact = _contains_contact(elem)
        if seen_output and has_contact:
            state.add(
                "error",
                "contact_after_output",
                f"Rung {rung_id} places a contact or input branch after an output coil.",
                rung_id=rung_id,
                suggestion="Place all input contacts/branches to the left of output coils.",
            )
        if has_output:
            seen_output = True
        _validate_element(
            elem,
            rung_id=rung_id,
            depth=depth,
            profile=profile,
            state=state,
            rung_sets=rung_sets,
            rung_resets=rung_resets,
        )


def _validate_rung(
    rung: LadderRung,
    *,
    profile: ControllerProfile,
    state: _AuditState,
) -> None:
    if not rung.elements:
        state.add(
            "error",
            "empty_rung",
            f"Rung {rung.id} contains no elements.",
            rung_id=rung.id,
        )
        return

    has_output = any(_contains_output(elem) for elem in rung.elements)
    has_contact = any(_contains_contact(elem) for elem in rung.elements)

    if not has_output:
        state.add(
            "error",
            "missing_output_element",
            f"Rung {rung.id} has no output coil, timer, or counter.",
            rung_id=rung.id,
            suggestion="Add an output element at the right end of the rung.",
        )

    if has_output and not has_contact:
        state.add(
            "warning",
            "unconditional_output",
            f"Rung {rung.id} drives an output without any input condition (always energized).",
            rung_id=rung.id,
        )

    rung_sets: set[str] = set()
    rung_resets: set[str] = set()
    _validate_sequence(
        rung.elements,
        rung_id=rung.id,
        depth=1,
        profile=profile,
        state=state,
        rung_sets=rung_sets,
        rung_resets=rung_resets,
    )
    _collect_direct_contradictions(rung.elements, rung_id=rung.id, state=state)

    for addr in sorted(rung_sets & rung_resets):
        state.add(
            "error",
            "simultaneous_set_reset_conflict",
            f"Rung {rung.id} attempts to both SET and RESET '{addr}' under the same rung logic.",
            rung_id=rung.id,
            address=addr,
            suggestion="Separate SET and RESET into distinct rungs with independent conditions.",
        )


def _validate_cross_rung(
    ir: LadderProjectIR,
    *,
    profile: ControllerProfile,
    state: _AuditState,
) -> set[str]:
    for addr, rung_ids in sorted(state.standard_coil_rungs.items()):
        if len(rung_ids) > 1:
            state.add(
                "error",
                "duplicate_output_coil",
                (
                    f"Output address '{addr}' is driven by multiple standard coils "
                    f"on rungs {rung_ids}."
                ),
                address=addr,
                suggestion="Combine conditions using parallel branches onto a single coil, "
                "or use set_coil / reset_coil.",
            )

    for addr, rung_ids in sorted(state.timer_rungs.items()):
        if len(rung_ids) > 1:
            state.add(
                "error",
                "duplicate_timer_coil",
                f"Timer '{addr}' is defined on multiple rungs {rung_ids}.",
                address=addr,
            )

    for addr, rung_ids in sorted(state.counter_rungs.items()):
        if len(rung_ids) > 1:
            state.add(
                "error",
                "duplicate_counter_coil",
                f"Counter '{addr}' is defined on multiple rungs {rung_ids}.",
                address=addr,
            )

    latch_addrs = set(state.set_coil_rungs) | set(state.reset_coil_rungs)
    for addr in sorted(set(state.standard_coil_rungs) & latch_addrs):
        state.add(
            "error",
            "conflicting_output_types",
            f"Address '{addr}' mixes standard coil and set/reset coils across the program.",
            address=addr,
            suggestion="Use either a single standard coil OR set/reset coils for an address.",
        )

    for addr in sorted(set(state.set_coil_rungs) - set(state.reset_coil_rungs)):
        state.add(
            "warning",
            "unmatched_latch_coil",
            f"Address '{addr}' has a set_coil without any reset_coil in the program.",
            address=addr,
            suggestion=f"Verify whether a reset_coil for '{addr}' is intentionally omitted.",
        )

    non_block_resets = (
        set(state.reset_coil_rungs) - set(state.timer_rungs) - set(state.counter_rungs)
    )
    for addr in sorted(non_block_resets - set(state.set_coil_rungs)):
        state.add(
            "warning",
            "unmatched_latch_coil",
            f"Address '{addr}' has a reset_coil without a matching set_coil, timer, or counter.",
            address=addr,
        )

    written = (
        set(state.standard_coil_rungs)
        | set(state.set_coil_rungs)
        | set(state.reset_coil_rungs)
        | set(state.timer_rungs)
        | set(state.counter_rungs)
    )
    all_referenced = state.read_addresses | written

    for addr in sorted(written):
        parsed = profile.parse_address(addr)
        if parsed and parsed[0] in {"M", "T", "C"} and addr not in state.read_addresses:
            state.add(
                "warning",
                "unused_written_variable",
                f"Variable '{addr}' is driven/written but never read by any contact.",
                address=addr,
            )

    for addr in sorted(state.read_addresses - written):
        parsed = profile.parse_address(addr)
        if parsed and parsed[0] in {"M", "T", "C"}:
            state.add(
                "warning",
                "undriven_variable_read",
                f"Internal variable/block '{addr}' is read by a contact but never driven.",
                address=addr,
            )

    for sym_addr in sorted(ir.symbols):
        valid_sym, sym_err, _ = profile.validate_address(sym_addr)
        if not valid_sym:
            state.add(
                "warning",
                "invalid_symbol_address",
                sym_err or f"Symbol table contains invalid address '{sym_addr}'.",
                address=sym_addr,
            )
        elif sym_addr not in all_referenced:
            state.add(
                "warning",
                "unused_symbol",
                (
                    f"Declared symbol '{sym_addr}' ({ir.symbols[sym_addr]}) "
                    "is unused in program rungs."
                ),
                address=sym_addr,
            )

    return all_referenced


def validate_ladder_ir(ir: LadderProjectIR) -> ValidationResult:
    """Validate a LadderProjectIR against its declared controller profile."""
    state = _AuditState()
    profile = get_controller_profile(ir.controller)
    if profile is None:
        state.add(
            "error",
            "unknown_controller_profile",
            f"Controller profile '{ir.controller}' is not recognized. "
            "Falling back to conservative 'unknown' profile for instruction checking.",
            suggestion="Use 'unknown', 'generic_ladder', 'zelio_sr2_12io', or 'zelio_sr3_26io'.",
        )
        profile = get_controller_profile("unknown")
        assert profile is not None
    elif profile.profile_id == "unknown":
        state.add(
            "info",
            "conservative_unknown_profile",
            "Profile 'unknown' enforces the minimal universal instruction set "
            "(NO/NC contacts, standard coils, parallel branches; I1..I6, Q1..Q4, M1..M8).",
        )

    rungs = ir.program.rungs
    if not rungs:
        state.add(
            "error",
            "empty_program",
            "Program contains no rungs.",
            suggestion="Add at least one ladder rung.",
        )
    if len(rungs) > profile.max_rungs:
        state.add(
            "error",
            "rung_limit_exceeded",
            f"Program has {len(rungs)} rungs, exceeding limit {profile.max_rungs} for "
            f"profile '{profile.profile_id}'.",
        )

    seen_ids: set[int] = set()
    for rung in rungs:
        if rung.id in seen_ids:
            state.add(
                "error",
                "duplicate_rung_id",
                f"Duplicate rung id {rung.id}.",
                rung_id=rung.id,
            )
        seen_ids.add(rung.id)
        _validate_rung(rung, profile=profile, state=state)

    referenced = _validate_cross_rung(ir, profile=profile, state=state)

    errors = [i for i in state.issues if i.severity == "error"]
    warnings = [i for i in state.issues if i.severity == "warning"]
    info = [i for i in state.issues if i.severity == "info"]
    valid = len(errors) == 0

    summary = (
        f"Validation {'PASSED' if valid else 'FAILED'} for '{ir.project_name}' "
        f"(profile='{profile.profile_id}'): "
        f"{len(errors)} error(s), {len(warnings)} warning(s), {len(info)} info note(s)."
    )

    return ValidationResult(
        ok=True,
        valid=valid,
        controller=profile.profile_id,
        error_count=len(errors),
        warning_count=len(warnings),
        info_count=len(info),
        errors=errors,
        warnings=warnings,
        info=info,
        referenced_addresses=sorted(referenced),
        summary=summary,
    )
