"""Offline-first Ladder Logic IR generator from structured specs or requirements."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field

from zelio_mcp.ladder.ir import (
    CounterElement,
    LadderProgramBody,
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
from zelio_mcp.ladder.profiles import get_controller_profile
from zelio_mcp.validators.ladder_validator import ValidationResult, validate_ladder_ir


class GenerateLadderResult(BaseModel):
    """Structured output returned by `ladder_generate`."""

    ok: bool = True
    pattern_used: str
    ir: LadderProjectIR | None = None
    validation: ValidationResult | None = None
    notes: list[str] = Field(default_factory=list)
    message: str


def _extract_seconds_ms(text: str, default_ms: int = 5000) -> int:
    match = re.search(r"(\d+(?:\.\d+)?)\s*(?:s|sec|secs|second|seconds)\b", text, re.I)
    if match:
        return max(100, int(float(match.group(1)) * 1000))
    ms_match = re.search(r"(\d+)\s*ms\b", text, re.I)
    if ms_match:
        return max(10, int(ms_match.group(1)))
    return default_ms


def _extract_count_preset(text: str, default_preset: int = 5) -> int:
    match = re.search(
        r"(?:count(?:er)?|batch|parts?|items?|cycles?|preset)\D{0,15}(\d+)",
        text,
        re.I,
    )
    if match:
        return max(1, int(match.group(1)))
    return default_preset


def _build_start_stop_latch(project_name: str, controller: str) -> LadderProjectIR:
    return LadderProjectIR(
        project_name=project_name,
        controller=controller,
        symbols={"I1": "Start_PB", "I2": "Stop_NC", "Q1": "Main_Output"},
        program=LadderProgramBody(
            rungs=[
                LadderRung(
                    id=1,
                    description="Start-stop seal-in latch with stop contact priority",
                    elements=[
                        ParallelBranchElement(
                            branches=[
                                [NormallyOpenContact(address="I1", comment="Start pushbutton")],
                                [NormallyOpenContact(address="Q1", comment="Seal-in contact")],
                            ]
                        ),
                        NormallyClosedContact(address="I2", comment="Stop button (NC)"),
                        OutputCoil(address="Q1", comment="Controlled output"),
                    ],
                )
            ]
        ),
    )


def _build_set_reset_latch(project_name: str, controller: str) -> LadderProjectIR:
    return LadderProjectIR(
        project_name=project_name,
        controller=controller,
        symbols={"I1": "Set_Input", "I2": "Reset_Input", "Q1": "Latched_Output"},
        program=LadderProgramBody(
            rungs=[
                LadderRung(
                    id=1,
                    description="Set output Q1 when I1 is active and I2 reset is inactive",
                    elements=[
                        NormallyOpenContact(address="I1"),
                        NormallyClosedContact(address="I2"),
                        SetCoil(address="Q1"),
                    ],
                ),
                LadderRung(
                    id=2,
                    description="Reset output Q1 when I2 is energized",
                    elements=[
                        NormallyOpenContact(address="I2"),
                        ResetCoil(address="Q1"),
                    ],
                ),
            ]
        ),
    )


def _build_on_delay_sequence(
    project_name: str, controller: str, preset_ms: int
) -> LadderProjectIR:
    return LadderProjectIR(
        project_name=project_name,
        controller=controller,
        symbols={
            "I1": "Start_PB",
            "I2": "Stop_PB",
            "M1": "Run_Enable",
            "T1": "Startup_Delay",
            "Q1": "Delayed_Output",
        },
        program=LadderProgramBody(
            rungs=[
                LadderRung(
                    id=1,
                    description="Latch internal run relay M1 on I1, clear on I2",
                    elements=[
                        ParallelBranchElement(
                            branches=[
                                [NormallyOpenContact(address="I1")],
                                [NormallyOpenContact(address="M1")],
                            ]
                        ),
                        NormallyClosedContact(address="I2"),
                        OutputCoil(address="M1"),
                    ],
                ),
                LadderRung(
                    id=2,
                    description=f"Run on-delay timer T1 ({preset_ms} ms) while M1 is active",
                    elements=[
                        NormallyOpenContact(address="M1"),
                        TimerElement(address="T1", mode="on_delay", preset_ms=preset_ms),
                    ],
                ),
                LadderRung(
                    id=3,
                    description="Energize Q1 once timer T1 has elapsed",
                    elements=[
                        NormallyOpenContact(address="M1"),
                        NormallyOpenContact(address="T1"),
                        OutputCoil(address="Q1"),
                    ],
                ),
            ]
        ),
    )


def _build_counter_batch(
    project_name: str, controller: str, preset: int
) -> LadderProjectIR:
    return LadderProjectIR(
        project_name=project_name,
        controller=controller,
        symbols={
            "I1": "Part_Sensor",
            "I2": "Counter_Reset",
            "C1": "Batch_Counter",
            "Q1": "Batch_Complete",
        },
        program=LadderProgramBody(
            rungs=[
                LadderRung(
                    id=1,
                    description=f"Count rising edges on I1 up to preset {preset}",
                    elements=[
                        NormallyOpenContact(address="I1"),
                        CounterElement(address="C1", mode="up", preset=preset),
                    ],
                ),
                LadderRung(
                    id=2,
                    description="Energize Q1 when counter C1 reaches preset",
                    elements=[
                        NormallyOpenContact(address="C1"),
                        OutputCoil(address="Q1"),
                    ],
                ),
                LadderRung(
                    id=3,
                    description="Reset counter C1 when I2 is pressed",
                    elements=[
                        NormallyOpenContact(address="I2"),
                        ResetCoil(address="C1"),
                    ],
                ),
            ]
        ),
    )


def _build_interlock(project_name: str, controller: str) -> LadderProjectIR:
    return LadderProjectIR(
        project_name=project_name,
        controller=controller,
        symbols={
            "I1": "Enable_Switch",
            "I2": "Guard_Closed",
            "I3": "Fault_Trip",
            "Q1": "Safe_Actuator",
        },
        program=LadderProgramBody(
            rungs=[
                LadderRung(
                    id=1,
                    description="Dual-permissive interlock with fault trip NC contact",
                    elements=[
                        NormallyOpenContact(address="I1"),
                        NormallyOpenContact(address="I2"),
                        NormallyClosedContact(address="I3"),
                        OutputCoil(address="Q1"),
                    ],
                )
            ]
        ),
    )


def _build_blinker_oscillator(
    project_name: str, controller: str, period_ms: int
) -> LadderProjectIR:
    return LadderProjectIR(
        project_name=project_name,
        controller=controller,
        symbols={
            "I1": "Start_PB",
            "I2": "Stop_NC",
            "M1": "Oscillator_Run",
            "T1": "On_Time",
            "T2": "Off_Time",
            "Q1": "Blinking_Lamp",
        },
        program=LadderProgramBody(
            rungs=[
                LadderRung(
                    id=1,
                    description="Latch oscillator enable M1 on I1, stop on I2",
                    elements=[
                        ParallelBranchElement(
                            branches=[
                                [NormallyOpenContact(address="I1")],
                                [NormallyOpenContact(address="M1")],
                            ]
                        ),
                        NormallyClosedContact(address="I2"),
                        OutputCoil(address="M1"),
                    ],
                ),
                LadderRung(
                    id=2,
                    description="Off-phase timer T2 restarts cycle when T1 is done",
                    elements=[
                        NormallyOpenContact(address="M1"),
                        NormallyOpenContact(address="T1"),
                        TimerElement(address="T2", mode="on_delay", preset_ms=period_ms),
                    ],
                ),
                LadderRung(
                    id=3,
                    description="On-phase timer T1 resets automatically when T2 finishes",
                    elements=[
                        NormallyOpenContact(address="M1"),
                        NormallyClosedContact(address="T2"),
                        TimerElement(address="T1", mode="on_delay", preset_ms=period_ms),
                    ],
                ),
                LadderRung(
                    id=4,
                    description="Drive Q1 ON during T1 timing phase",
                    elements=[
                        NormallyOpenContact(address="M1"),
                        NormallyClosedContact(address="T1"),
                        OutputCoil(address="Q1"),
                    ],
                ),
            ]
        ),
    )


def _build_star_delta_starter(
    project_name: str, controller: str, transition_ms: int
) -> LadderProjectIR:
    return LadderProjectIR(
        project_name=project_name,
        controller=controller,
        symbols={
            "I1": "Start_PB",
            "I2": "Stop_Overload_NC",
            "M1": "Motor_Run",
            "T1": "Star_Delta_Timer",
            "Q1": "Main_Contactor",
            "Q2": "Star_Contactor",
            "Q3": "Delta_Contactor",
        },
        program=LadderProgramBody(
            rungs=[
                LadderRung(
                    id=1,
                    description="Start-stop master latch M1 for star-delta starter",
                    elements=[
                        ParallelBranchElement(
                            branches=[
                                [NormallyOpenContact(address="I1")],
                                [NormallyOpenContact(address="M1")],
                            ]
                        ),
                        NormallyClosedContact(address="I2"),
                        OutputCoil(address="M1"),
                    ],
                ),
                LadderRung(
                    id=2,
                    description=f"Star-to-delta transition timer T1 ({transition_ms} ms)",
                    elements=[
                        NormallyOpenContact(address="M1"),
                        TimerElement(address="T1", mode="on_delay", preset_ms=transition_ms),
                    ],
                ),
                LadderRung(
                    id=3,
                    description="Energize Main contactor Q1 while motor runs",
                    elements=[
                        NormallyOpenContact(address="M1"),
                        OutputCoil(address="Q1"),
                    ],
                ),
                LadderRung(
                    id=4,
                    description="Star contactor Q2 before T1 expires (interlocked with Q3)",
                    elements=[
                        NormallyOpenContact(address="M1"),
                        NormallyClosedContact(address="T1"),
                        NormallyClosedContact(address="Q3"),
                        OutputCoil(address="Q2"),
                    ],
                ),
                LadderRung(
                    id=5,
                    description="Delta contactor Q3 after T1 expires (interlocked with Q2)",
                    elements=[
                        NormallyOpenContact(address="M1"),
                        NormallyOpenContact(address="T1"),
                        NormallyClosedContact(address="Q2"),
                        OutputCoil(address="Q3"),
                    ],
                ),
            ]
        ),
    )


def _build_toggle_flip_flop(project_name: str, controller: str) -> LadderProjectIR:
    return LadderProjectIR(
        project_name=project_name,
        controller=controller,
        symbols={
            "I1": "Pushbutton",
            "M1": "One_Shot_Pulse",
            "M2": "Prev_Input_Mem",
            "Q1": "Toggled_Output",
        },
        program=LadderProgramBody(
            rungs=[
                LadderRung(
                    id=1,
                    description="Detect rising edge on I1 as 1-scan pulse M1",
                    elements=[
                        NormallyOpenContact(address="I1"),
                        NormallyClosedContact(address="M2"),
                        OutputCoil(address="M1"),
                    ],
                ),
                LadderRung(
                    id=2,
                    description="Store previous I1 scan state in M2",
                    elements=[
                        NormallyOpenContact(address="I1"),
                        OutputCoil(address="M2"),
                    ],
                ),
                LadderRung(
                    id=3,
                    description="Toggle Q1 state on every M1 rising-edge pulse (XOR)",
                    elements=[
                        ParallelBranchElement(
                            branches=[
                                [
                                    NormallyOpenContact(address="M1"),
                                    NormallyClosedContact(address="Q1"),
                                ],
                                [
                                    NormallyClosedContact(address="M1"),
                                    NormallyOpenContact(address="Q1"),
                                ],
                            ]
                        ),
                        OutputCoil(address="Q1"),
                    ],
                ),
            ]
        ),
    )


def _build_traffic_light_sequence(project_name: str, controller: str) -> LadderProjectIR:
    return LadderProjectIR(
        project_name=project_name,
        controller=controller,
        symbols={
            "I1": "Start_PB",
            "I2": "Stop_NC",
            "M1": "System_Run",
            "T1": "Red_5s",
            "T2": "Green_5s",
            "T3": "Yellow_2s",
            "Q1": "Red_Lamp",
            "Q2": "Yellow_Lamp",
            "Q3": "Green_Lamp",
        },
        program=LadderProgramBody(
            rungs=[
                LadderRung(
                    id=1,
                    description="Master START/STOP latch M1",
                    elements=[
                        ParallelBranchElement(
                            branches=[
                                [NormallyOpenContact(address="I1")],
                                [NormallyOpenContact(address="M1")],
                            ]
                        ),
                        NormallyClosedContact(address="I2"),
                        OutputCoil(address="M1"),
                    ],
                ),
                LadderRung(
                    id=2,
                    description="Yellow phase timer T3 (2000 ms)",
                    elements=[
                        NormallyOpenContact(address="M1"),
                        NormallyOpenContact(address="T2"),
                        TimerElement(address="T3", mode="on_delay", preset_ms=2000),
                    ],
                ),
                LadderRung(
                    id=3,
                    description="Green phase timer T2 (5000 ms)",
                    elements=[
                        NormallyOpenContact(address="M1"),
                        NormallyOpenContact(address="T1"),
                        TimerElement(address="T2", mode="on_delay", preset_ms=5000),
                    ],
                ),
                LadderRung(
                    id=4,
                    description="Red phase timer T1 (5000 ms), resets on T3 done",
                    elements=[
                        NormallyOpenContact(address="M1"),
                        NormallyClosedContact(address="T3"),
                        TimerElement(address="T1", mode="on_delay", preset_ms=5000),
                    ],
                ),
                LadderRung(
                    id=5,
                    description="Drive Red lamp Q1 while T1 runs",
                    elements=[
                        NormallyOpenContact(address="M1"),
                        NormallyClosedContact(address="T1"),
                        OutputCoil(address="Q1"),
                    ],
                ),
                LadderRung(
                    id=6,
                    description="Drive Green lamp Q3 while T2 runs",
                    elements=[
                        NormallyOpenContact(address="M1"),
                        NormallyOpenContact(address="T1"),
                        NormallyClosedContact(address="T2"),
                        OutputCoil(address="Q3"),
                    ],
                ),
                LadderRung(
                    id=7,
                    description="Drive Yellow lamp Q2 while T3 runs",
                    elements=[
                        NormallyOpenContact(address="M1"),
                        NormallyOpenContact(address="T2"),
                        NormallyClosedContact(address="T3"),
                        OutputCoil(address="Q2"),
                    ],
                ),
            ]
        ),
    )


def generate_ladder_ir(
    *,
    requirements: str,
    project_name: str = "ladder_project",
    controller: str = "unknown",
    rungs: list[dict[str, Any]] | None = None,
    symbols: dict[str, str] | None = None,
) -> GenerateLadderResult:
    """Generate and auto-validate LadderProjectIR from requirements or explicit rungs."""
    notes: list[str] = [
        (
            "Generated IR is for offline software modeling and requires engineering "
            "review before PLC use."
        )
    ]
    profile = get_controller_profile(controller)
    effective_controller = profile.profile_id if profile else controller

    if rungs is not None:
        raw_payload: dict[str, Any] = {
            "project_name": project_name,
            "controller": effective_controller,
            "symbols": symbols or {},
            "program": {"type": "ladder", "rungs": rungs},
        }
        ir = LadderProjectIR.model_validate(raw_payload)
        validation = validate_ladder_ir(ir)
        return GenerateLadderResult(
            ok=True,
            pattern_used="explicit_rungs",
            ir=ir,
            validation=validation,
            notes=notes,
            message=(
                f"Constructed ladder IR '{project_name}' from explicit rungs; "
                f"{validation.summary}"
            ),
        )

    lowered = requirements.lower()
    supports_timer = profile is not None and "timer" in profile.supported_elements
    supports_counter = profile is not None and "counter" in profile.supported_elements
    supports_latch = (
        profile is not None
        and "set_coil" in profile.supported_elements
        and "reset_coil" in profile.supported_elements
    )

    if any(k in lowered for k in ("traffic", "lampu lalu lintas", "sequential", "tahap")):
        if supports_timer:
            pattern = "traffic_light_sequence"
            ir = _build_traffic_light_sequence(project_name, effective_controller)
        else:
            pattern = "start_stop_latch_fallback"
            ir = _build_start_stop_latch(project_name, effective_controller)
            notes.append(
                f"Profile '{effective_controller}' does not support timers; generated a basic "
                "start-stop latch instead. Switch controller to 'zelio_sr2_12io' or "
                "'generic_ladder' for sequential timer patterns."
            )
    elif any(k in lowered for k in ("star-delta", "star delta", "y-delta", "wye-delta")):
        if supports_timer:
            transition_ms = _extract_seconds_ms(requirements, default_ms=5000)
            pattern = "star_delta_starter"
            ir = _build_star_delta_starter(project_name, effective_controller, transition_ms)
        else:
            pattern = "start_stop_latch_fallback"
            ir = _build_start_stop_latch(project_name, effective_controller)
            notes.append(
                f"Profile '{effective_controller}' does not support timers; generated a basic "
                "start-stop latch instead. Switch controller to 'zelio_sr2_12io' or "
                "'generic_ladder' for star-delta starter instructions."
            )
    elif any(k in lowered for k in ("blink", "blinker", "flash", "oscillat", "kedip")):
        if supports_timer:
            period_ms = _extract_seconds_ms(requirements, default_ms=1000)
            pattern = "blinker_oscillator"
            ir = _build_blinker_oscillator(project_name, effective_controller, period_ms)
        else:
            pattern = "start_stop_latch_fallback"
            ir = _build_start_stop_latch(project_name, effective_controller)
            notes.append(
                f"Profile '{effective_controller}' does not support timers; generated a basic "
                "start-stop latch instead. Switch controller to 'zelio_sr2_12io' or "
                "'generic_ladder' for timer instructions."
            )
    elif any(
        k in lowered
        for k in (
            "toggle",
            "single button",
            "single-button",
            "one button",
            "one-button",
            "1 tombol",
            "push on",
            "push-on",
        )
    ):
        pattern = "toggle_flip_flop"
        ir = _build_toggle_flip_flop(project_name, effective_controller)
    elif any(k in lowered for k in ("timer", "delay", "seconds", "wait", "tunda")):
        if supports_timer:
            preset_ms = _extract_seconds_ms(requirements)
            pattern = "on_delay_timer_sequence"
            ir = _build_on_delay_sequence(project_name, effective_controller, preset_ms)
        else:
            pattern = "start_stop_latch_fallback"
            ir = _build_start_stop_latch(project_name, effective_controller)
            notes.append(
                f"Profile '{effective_controller}' does not support timers; generated a basic "
                "start-stop latch instead. Switch controller to 'zelio_sr2_12io' or "
                "'generic_ladder' for timer instructions."
            )
    elif any(k in lowered for k in ("counter", "count", "batch", "hitung")):
        if supports_counter:
            preset = _extract_count_preset(requirements)
            pattern = "counter_batch"
            ir = _build_counter_batch(project_name, effective_controller, preset)
        else:
            pattern = "start_stop_latch_fallback"
            ir = _build_start_stop_latch(project_name, effective_controller)
            notes.append(
                f"Profile '{effective_controller}' does not support counters; generated a basic "
                "start-stop latch instead. Switch controller to 'zelio_sr2_12io' or "
                "'generic_ladder' for counter instructions."
            )
    elif any(k in lowered for k in ("set/reset", "set and reset", "set reset", "flip-flop")):
        if supports_latch:
            pattern = "set_reset_latch"
            ir = _build_set_reset_latch(project_name, effective_controller)
        else:
            pattern = "start_stop_latch_fallback"
            ir = _build_start_stop_latch(project_name, effective_controller)
            notes.append(
                f"Profile '{effective_controller}' does not support set/reset coils; "
                "used a standard seal-in latch instead."
            )
    elif any(k in lowered for k in ("interlock", "permissive", "guard", "safety")):
        pattern = "permissive_interlock"
        ir = _build_interlock(project_name, effective_controller)
    else:
        pattern = "start_stop_latch"
        ir = _build_start_stop_latch(project_name, effective_controller)

    if symbols:
        merged = dict(ir.symbols)
        merged.update(symbols)
        ir = ir.model_copy(update={"symbols": merged})

    validation = validate_ladder_ir(ir)
    return GenerateLadderResult(
        ok=True,
        pattern_used=pattern,
        ir=ir,
        validation=validation,
        notes=notes,
        message=f"Generated '{pattern}' ladder IR for '{project_name}'. {validation.summary}",
    )
