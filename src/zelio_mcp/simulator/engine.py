"""Independent software-only PLC ladder logic simulator."""

from __future__ import annotations

from dataclasses import dataclass, field

from pydantic import BaseModel, Field

from zelio_mcp.core.models import ToolErrorDetail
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

SIMULATOR_DISCLAIMER = (
    "Results are produced by the independent MCP for Zelio software logic engine, "
    "NOT by the official Schneider Electric Zelio Soft 2 simulator or physical PLC hardware."
)


class SimulationStepInput(BaseModel):
    """Input stimuli and time step for one (or repeated) PLC scan cycle(s)."""

    inputs: dict[str, bool] = Field(
        default_factory=dict,
        description="Input bit values to apply for this step (e.g., {'I1': True, 'I2': False}).",
    )
    dt_ms: int = Field(
        default=100,
        ge=1,
        le=60000,
        description="Elapsed simulated milliseconds per scan in this step.",
    )
    repeat: int = Field(
        default=1,
        ge=1,
        le=500,
        description="Number of consecutive scan cycles to execute with these inputs.",
    )
    note: str | None = Field(default=None, description="Optional label for this test step.")


class TimerStateSnapshot(BaseModel):
    """Observable state of a timer block at the end of a scan."""

    mode: str
    preset_ms: int
    elapsed_ms: int
    timing: bool
    done: bool


class CounterStateSnapshot(BaseModel):
    """Observable state of a counter block at the end of a scan."""

    mode: str
    preset: int
    count: int
    done: bool


class RungTrace(BaseModel):
    """Per-rung execution trace for debugging."""

    rung_id: int
    energized: bool
    actions: list[str] = Field(default_factory=list)


class SimulationStepTrace(BaseModel):
    """Full state snapshot and trace after one scan cycle."""

    step_index: int
    time_ms: int
    dt_ms: int
    note: str | None = None
    inputs: dict[str, bool] = Field(default_factory=dict)
    outputs: dict[str, bool] = Field(default_factory=dict)
    internal_relays: dict[str, bool] = Field(default_factory=dict)
    timers: dict[str, TimerStateSnapshot] = Field(default_factory=dict)
    counters: dict[str, CounterStateSnapshot] = Field(default_factory=dict)
    changed_bits: dict[str, bool] = Field(default_factory=dict)
    rung_traces: list[RungTrace] = Field(default_factory=list)


class SimulationResult(BaseModel):
    """Structured output returned by `ladder_simulate`."""

    ok: bool = True
    simulator_engine: str = "mcp-for-zelio-independent-simulator"
    disclaimer: str = SIMULATOR_DISCLAIMER
    project_name: str
    controller: str
    total_steps: int = 0
    total_time_ms: int = 0
    validation: ValidationResult
    final_outputs: dict[str, bool] = Field(default_factory=dict)
    final_internal_relays: dict[str, bool] = Field(default_factory=dict)
    final_timers: dict[str, TimerStateSnapshot] = Field(default_factory=dict)
    final_counters: dict[str, CounterStateSnapshot] = Field(default_factory=dict)
    traces: list[SimulationStepTrace] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    message: str
    error: ToolErrorDetail | None = None


@dataclass
class _RuntimeTimer:
    mode: str
    preset_ms: int
    elapsed_ms: int = 0
    timing: bool = False
    done: bool = False
    was_energized: bool = False


@dataclass
class _RuntimeCounter:
    mode: str
    preset: int
    count: int = 0
    done: bool = False
    prev_power: bool = False


@dataclass
class _SimulatorState:
    bits: dict[str, bool] = field(default_factory=dict)
    timers: dict[str, _RuntimeTimer] = field(default_factory=dict)
    counters: dict[str, _RuntimeCounter] = field(default_factory=dict)

    def read_bit(self, address: str) -> bool:
        if address.startswith("T"):
            t = self.timers.get(address)
            return t.done if t is not None else False
        if address.startswith("C"):
            c = self.counters.get(address)
            return c.done if c is not None else False
        return bool(self.bits.get(address, False))


def _update_timer(rt: _RuntimeTimer, *, rung_power: bool, dt_ms: int) -> None:
    if rt.mode == "on_delay":
        if rung_power:
            rt.elapsed_ms = min(rt.preset_ms, rt.elapsed_ms + dt_ms)
            rt.done = rt.elapsed_ms >= rt.preset_ms
            rt.timing = not rt.done
        else:
            rt.elapsed_ms = 0
            rt.done = False
            rt.timing = False
        rt.was_energized = rung_power
        return

    if rt.mode == "off_delay":
        if rung_power:
            rt.elapsed_ms = 0
            rt.done = True
            rt.timing = False
            rt.was_energized = True
        elif rt.was_energized and rt.done:
            rt.elapsed_ms = min(rt.preset_ms, rt.elapsed_ms + dt_ms)
            if rt.elapsed_ms >= rt.preset_ms:
                rt.done = False
                rt.timing = False
                rt.was_energized = False
            else:
                rt.timing = True
        else:
            rt.elapsed_ms = 0
            rt.done = False
            rt.timing = False
        return

    if rt.mode == "pulse":
        rising = rung_power and not rt.was_energized
        rt.was_energized = rung_power
        if rising and not rt.timing and not rt.done:
            rt.elapsed_ms = 0
            rt.done = True
            rt.timing = True
        if rt.timing:
            rt.elapsed_ms = min(rt.preset_ms, rt.elapsed_ms + dt_ms)
            if rt.elapsed_ms >= rt.preset_ms:
                rt.done = False
                rt.timing = False


def _update_counter(rc: _RuntimeCounter, *, rung_power: bool) -> bool:
    rising = rung_power and not rc.prev_power
    rc.prev_power = rung_power
    if not rising:
        return False

    if rc.mode == "up":
        rc.count += 1
        rc.done = rc.count >= rc.preset
    else:
        rc.count = max(0, rc.count - 1)
        rc.done = rc.count == 0
    return True


def _eval_sequence(
    elements: list[LadderElement],
    *,
    power_in: bool,
    dt_ms: int,
    state: _SimulatorState,
    actions: list[str],
) -> bool:
    power = power_in
    for elem in elements:
        if isinstance(elem, NormallyOpenContact):
            power = power and state.read_bit(elem.address)
        elif isinstance(elem, NormallyClosedContact):
            power = power and (not state.read_bit(elem.address))
        elif isinstance(elem, ParallelBranchElement):
            if not elem.branches:
                power = False
            else:
                branch_outputs = [
                    _eval_sequence(
                        branch,
                        power_in=power,
                        dt_ms=dt_ms,
                        state=state,
                        actions=actions,
                    )
                    for branch in elem.branches
                ]
                power = any(branch_outputs)
        elif isinstance(elem, OutputCoil):
            state.bits[elem.address] = power
            actions.append(f"coil {elem.address}={power}")
        elif isinstance(elem, SetCoil):
            if power:
                state.bits[elem.address] = True
                actions.append(f"SET {elem.address}=True")
        elif isinstance(elem, ResetCoil):
            if power:
                if elem.address.startswith("T") and elem.address in state.timers:
                    rt = state.timers[elem.address]
                    rt.elapsed_ms = 0
                    rt.done = False
                    rt.timing = False
                    rt.was_energized = False
                    actions.append(f"RESET timer {elem.address}")
                elif elem.address.startswith("C") and elem.address in state.counters:
                    rc = state.counters[elem.address]
                    rc.count = rc.preset if rc.mode == "down" else 0
                    rc.done = False
                    actions.append(f"RESET counter {elem.address}")
                else:
                    state.bits[elem.address] = False
                    actions.append(f"RESET {elem.address}=False")
        elif isinstance(elem, TimerElement):
            rt = state.timers.get(elem.address)
            if rt is None:
                rt = _RuntimeTimer(mode=elem.mode, preset_ms=elem.preset_ms)
                state.timers[elem.address] = rt
            _update_timer(rt, rung_power=power, dt_ms=dt_ms)
            actions.append(
                f"TMR {elem.address}({rt.mode}) elapsed={rt.elapsed_ms}/{rt.preset_ms}ms "
                f"done={rt.done}"
            )
        elif isinstance(elem, CounterElement):
            rc = state.counters.get(elem.address)
            if rc is None:
                init_count = elem.preset if elem.mode == "down" else 0
                rc = _RuntimeCounter(mode=elem.mode, preset=elem.preset, count=init_count)
                state.counters[elem.address] = rc
            changed = _update_counter(rc, rung_power=power)
            suffix = " [edge]" if changed else ""
            actions.append(
                f"CNT {elem.address}({rc.mode}) count={rc.count}/{rc.preset} done={rc.done}{suffix}"
            )
    return power


def _collect_declared_addresses(
    elements: list[LadderElement],
    *,
    inputs: set[str],
    outputs: set[str],
    relays: set[str],
    state: _SimulatorState,
) -> None:
    for elem in elements:
        if isinstance(elem, ParallelBranchElement):
            for branch in elem.branches:
                _collect_declared_addresses(
                    branch, inputs=inputs, outputs=outputs, relays=relays, state=state
                )
            continue
        addr = elem.address
        if addr.startswith("I"):
            inputs.add(addr)
        elif addr.startswith("Q"):
            outputs.add(addr)
        elif addr.startswith("M"):
            relays.add(addr)
        if isinstance(elem, TimerElement) and addr not in state.timers:
            state.timers[addr] = _RuntimeTimer(mode=elem.mode, preset_ms=elem.preset_ms)
        elif isinstance(elem, CounterElement) and addr not in state.counters:
            init_count = elem.preset if elem.mode == "down" else 0
            state.counters[addr] = _RuntimeCounter(
                mode=elem.mode, preset=elem.preset, count=init_count
            )


def simulate_ladder_ir(
    ir: LadderProjectIR,
    *,
    steps: list[SimulationStepInput],
    initial_bits: dict[str, bool] | None = None,
    allow_invalid: bool = False,
    include_rung_traces: bool = True,
) -> SimulationResult:
    """Execute independent scan-cycle simulation on validated LadderProjectIR."""
    validation = validate_ladder_ir(ir)
    warnings: list[str] = []

    if not validation.valid and not allow_invalid:
        return SimulationResult(
            ok=False,
            project_name=ir.project_name,
            controller=validation.controller,
            validation=validation,
            message=(
                "Simulation refused because Ladder IR failed validation. "
                "Fix validation errors or pass allow_invalid=True explicitly."
            ),
            error=ToolErrorDetail(
                code="validation_failed",
                message=validation.summary,
            ),
        )

    if not validation.valid and allow_invalid:
        warnings.append(
            "Simulating an invalid Ladder IR because allow_invalid=True was specified."
        )

    if not steps:
        return SimulationResult(
            ok=False,
            project_name=ir.project_name,
            controller=validation.controller,
            validation=validation,
            message="At least one simulation step is required.",
            error=ToolErrorDetail(
                code="invalid_simulation_input",
                message="Provide a non-empty 'steps' list.",
            ),
        )

    state = _SimulatorState()
    known_inputs: set[str] = set()
    known_outputs: set[str] = set()
    known_relays: set[str] = set()
    for rung in ir.program.rungs:
        _collect_declared_addresses(
            rung.elements,
            inputs=known_inputs,
            outputs=known_outputs,
            relays=known_relays,
            state=state,
        )

    for addr in sorted(known_inputs | known_outputs | known_relays):
        state.bits[addr] = False
    if initial_bits:
        for k, v in initial_bits.items():
            key = k.strip().upper()
            state.bits[key] = bool(v)
            if key.startswith("I"):
                known_inputs.add(key)
            elif key.startswith("Q"):
                known_outputs.add(key)
            elif key.startswith("M"):
                known_relays.add(key)

    def _snapshot_all_bits() -> dict[str, bool]:
        snap: dict[str, bool] = {}
        for addr in sorted(known_inputs | known_outputs | known_relays):
            snap[addr] = state.read_bit(addr)
        for t_addr in sorted(state.timers):
            snap[t_addr] = state.read_bit(t_addr)
        for c_addr in sorted(state.counters):
            snap[c_addr] = state.read_bit(c_addr)
        return snap

    prev_snapshot = _snapshot_all_bits()
    traces: list[SimulationStepTrace] = []
    step_counter = 0
    elapsed_total_ms = 0

    for stim in steps:
        for key, val in stim.inputs.items():
            norm_key = key.strip().upper()
            state.bits[norm_key] = bool(val)
            if norm_key.startswith("I"):
                known_inputs.add(norm_key)

        for _ in range(stim.repeat):
            step_counter += 1
            elapsed_total_ms += stim.dt_ms
            rung_traces: list[RungTrace] = []

            for rung in ir.program.rungs:
                actions: list[str] = []
                energized = _eval_sequence(
                    rung.elements,
                    power_in=True,
                    dt_ms=stim.dt_ms,
                    state=state,
                    actions=actions,
                )
                if include_rung_traces:
                    rung_traces.append(
                        RungTrace(rung_id=rung.id, energized=energized, actions=actions)
                    )

            curr_snapshot = _snapshot_all_bits()
            changed = {
                addr: val
                for addr, val in curr_snapshot.items()
                if prev_snapshot.get(addr) != val
            }
            prev_snapshot = curr_snapshot

            traces.append(
                SimulationStepTrace(
                    step_index=step_counter,
                    time_ms=elapsed_total_ms,
                    dt_ms=stim.dt_ms,
                    note=stim.note,
                    inputs={k: state.read_bit(k) for k in sorted(known_inputs)},
                    outputs={k: state.read_bit(k) for k in sorted(known_outputs)},
                    internal_relays={k: state.read_bit(k) for k in sorted(known_relays)},
                    timers={
                        k: TimerStateSnapshot(
                            mode=t.mode,
                            preset_ms=t.preset_ms,
                            elapsed_ms=t.elapsed_ms,
                            timing=t.timing,
                            done=t.done,
                        )
                        for k, t in sorted(state.timers.items())
                    },
                    counters={
                        k: CounterStateSnapshot(
                            mode=c.mode,
                            preset=c.preset,
                            count=c.count,
                            done=c.done,
                        )
                        for k, c in sorted(state.counters.items())
                    },
                    changed_bits=changed,
                    rung_traces=rung_traces,
                )
            )

    last = traces[-1]
    return SimulationResult(
        ok=True,
        project_name=ir.project_name,
        controller=validation.controller,
        total_steps=len(traces),
        total_time_ms=elapsed_total_ms,
        validation=validation,
        final_outputs=last.outputs,
        final_internal_relays=last.internal_relays,
        final_timers=last.timers,
        final_counters=last.counters,
        traces=traces,
        warnings=warnings,
        message=(
            f"Simulated {len(traces)} scan cycle(s) ({elapsed_total_ms} ms total) using the "
            "independent MCP for Zelio simulator."
        ),
    )
