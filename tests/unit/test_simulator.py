"""Unit tests for the independent Zelio MCP PLC ladder simulator."""

from __future__ import annotations

from zelio_mcp.ladder.generator import generate_ladder_ir
from zelio_mcp.ladder.ir import (
    CounterElement,
    LadderProgramBody,
    LadderProjectIR,
    LadderRung,
    NormallyOpenContact,
    OutputCoil,
    ResetCoil,
    SetCoil,
    TimerElement,
)
from zelio_mcp.simulator.engine import (
    SIMULATOR_DISCLAIMER,
    SimulationStepInput,
    simulate_ladder_ir,
)


def test_simulate_start_stop_latch_and_execution_traces() -> None:
    gen = generate_ladder_ir(
        requirements="Motor start stop latch",
        project_name="motor_latch",
        controller="unknown",
    )
    assert gen.ir is not None

    sim = simulate_ladder_ir(
        gen.ir,
        steps=[
            SimulationStepInput(inputs={"I1": False, "I2": False}, dt_ms=100, note="idle"),
            SimulationStepInput(inputs={"I1": True, "I2": False}, dt_ms=100, note="press start"),
            SimulationStepInput(inputs={"I1": False, "I2": False}, dt_ms=100, note="release start"),
            SimulationStepInput(inputs={"I1": False, "I2": True}, dt_ms=100, note="press stop"),
        ],
    )

    assert sim.ok is True
    assert sim.simulator_engine == "mcp-for-zelio-independent-simulator"
    assert sim.disclaimer == SIMULATOR_DISCLAIMER
    assert [t.outputs["Q1"] for t in sim.traces] == [False, True, True, False]
    assert sim.traces[1].changed_bits["Q1"] is True
    assert sim.traces[3].changed_bits["Q1"] is False
    assert sim.final_outputs == {"Q1": False}


def test_simulate_on_delay_timer_sequence() -> None:
    gen = generate_ladder_ir(
        requirements="Delay 1 second timer before energizing output",
        project_name="ton_test",
        controller="zelio_sr2_12io",
    )
    assert gen.ir is not None

    sim = simulate_ladder_ir(
        gen.ir,
        steps=[
            SimulationStepInput(inputs={"I1": True, "I2": False}, dt_ms=400, repeat=2),
            SimulationStepInput(inputs={"I1": False, "I2": False}, dt_ms=300, repeat=1),
            SimulationStepInput(inputs={"I1": False, "I2": True}, dt_ms=100, repeat=1),
        ],
    )
    assert sim.ok is True
    # t=400ms -> Q1 False; t=800ms -> Q1 False; t=1100ms -> Q1 True; t=1200ms (Stop) -> Q1 False
    assert [t.outputs["Q1"] for t in sim.traces] == [False, False, True, False]
    assert sim.traces[2].timers["T1"].done is True
    assert sim.traces[3].timers["T1"].done is False


def test_simulate_off_delay_and_pulse_timers() -> None:
    ir = LadderProjectIR(
        project_name="tof_tp",
        controller="generic_ladder",
        program=LadderProgramBody(
            rungs=[
                LadderRung(
                    id=1,
                    elements=[
                        NormallyOpenContact(address="I1"),
                        TimerElement(address="T1", mode="off_delay", preset_ms=500),
                    ],
                ),
                LadderRung(
                    id=2,
                    elements=[NormallyOpenContact(address="T1"), OutputCoil(address="Q1")],
                ),
                LadderRung(
                    id=3,
                    elements=[
                        NormallyOpenContact(address="I2"),
                        TimerElement(address="T2", mode="pulse", preset_ms=300),
                    ],
                ),
                LadderRung(
                    id=4,
                    elements=[NormallyOpenContact(address="T2"), OutputCoil(address="Q2")],
                ),
            ]
        ),
    )

    sim = simulate_ladder_ir(
        ir,
        steps=[
            SimulationStepInput(inputs={"I1": True, "I2": True}, dt_ms=200),
            SimulationStepInput(inputs={"I1": False, "I2": True}, dt_ms=200),
            SimulationStepInput(inputs={"I1": False, "I2": True}, dt_ms=400),
        ],
    )
    assert sim.ok is True
    # TOF Q1 stays True at 200ms after I1 drops, then False after +400ms (600ms >= 500ms)
    assert [t.outputs["Q1"] for t in sim.traces] == [True, True, False]
    # TP Q2 pulses for 300ms: True at 200ms, False once elapsed >= 300ms at step 2 (400ms)
    assert [t.outputs["Q2"] for t in sim.traces] == [True, False, False]


def test_simulate_up_and_down_counters_with_edge_detection_and_reset() -> None:
    ir = LadderProjectIR(
        project_name="counters",
        controller="zelio_sr2_12io",
        program=LadderProgramBody(
            rungs=[
                LadderRung(
                    id=1,
                    elements=[
                        NormallyOpenContact(address="I1"),
                        CounterElement(address="C1", mode="up", preset=2),
                    ],
                ),
                LadderRung(
                    id=2,
                    elements=[NormallyOpenContact(address="C1"), OutputCoil(address="Q1")],
                ),
                LadderRung(
                    id=3,
                    elements=[NormallyOpenContact(address="I2"), ResetCoil(address="C1")],
                ),
                LadderRung(
                    id=4,
                    elements=[
                        NormallyOpenContact(address="I3"),
                        CounterElement(address="C2", mode="down", preset=2),
                    ],
                ),
                LadderRung(
                    id=5,
                    elements=[NormallyOpenContact(address="C2"), OutputCoil(address="Q2")],
                ),
            ]
        ),
    )

    sim = simulate_ladder_ir(
        ir,
        steps=[
            # Hold I1=True for 3 scans -> must count only 1 rising edge!
            SimulationStepInput(inputs={"I1": True, "I2": False, "I3": True}, dt_ms=50, repeat=3),
            # Release I1 & I3
            SimulationStepInput(inputs={"I1": False, "I2": False, "I3": False}, dt_ms=50),
            # Second rising edge on I1 & I3 -> both C1 and C2 reach done!
            SimulationStepInput(inputs={"I1": True, "I2": False, "I3": True}, dt_ms=50),
            # Reset C1 via I2 (2 scans: scan 6 resets C1 in rung 3, scan 7 updates Q1 in rung 2)
            SimulationStepInput(inputs={"I1": False, "I2": True, "I3": False}, dt_ms=50, repeat=2),
        ],
    )
    assert sim.ok is True
    # First 3 scans (held I1): C1 count=1, Q1=False; C2 count=1, Q2=False
    assert sim.traces[2].counters["C1"].count == 1
    assert sim.traces[2].outputs["Q1"] is False
    # Second rising edge (0-based index 4): C1 count=2 -> Q1=True; C2 count=0 -> Q2=True
    assert sim.traces[4].counters["C1"].count == 2
    assert sim.traces[4].outputs["Q1"] is True
    assert sim.traces[4].counters["C2"].count == 0
    assert sim.traces[4].outputs["Q2"] is True
    # Reset C1 in rung 3 (index 5), then Q1 clears in rung 2 on next scan (index 6)
    assert sim.traces[5].counters["C1"].count == 0
    assert sim.traces[6].outputs["Q1"] is False


def test_simulate_set_reset_and_refuses_invalid_ir_by_default() -> None:
    valid_sr = LadderProjectIR(
        project_name="sr",
        controller="zelio_sr2_12io",
        program=LadderProgramBody(
            rungs=[
                LadderRung(
                    id=1, elements=[NormallyOpenContact(address="I1"), SetCoil(address="Q1")]
                ),
                LadderRung(
                    id=2, elements=[NormallyOpenContact(address="I2"), ResetCoil(address="Q1")]
                ),
            ]
        ),
    )
    res_sr = simulate_ladder_ir(
        valid_sr,
        steps=[
            SimulationStepInput(inputs={"I1": True, "I2": False}),
            SimulationStepInput(inputs={"I1": False, "I2": False}),
            SimulationStepInput(inputs={"I1": False, "I2": True}),
        ],
    )
    assert res_sr.ok is True
    assert [t.outputs["Q1"] for t in res_sr.traces] == [True, True, False]

    invalid_ir = LadderProjectIR(
        project_name="bad",
        controller="unknown",
        program=LadderProgramBody(
            rungs=[
                LadderRung(
                    id=1,
                    elements=[
                        NormallyOpenContact(address="I1"),
                        TimerElement(address="T1", preset_ms=500),
                    ],
                )
            ]
        ),
    )
    refused = simulate_ladder_ir(invalid_ir, steps=[SimulationStepInput(inputs={"I1": True})])
    assert refused.ok is False
    assert refused.error is not None
    assert refused.error.code == "validation_failed"
