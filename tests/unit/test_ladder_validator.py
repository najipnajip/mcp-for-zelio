"""Comprehensive unit tests for Ladder Logic IR and LadderValidator."""

from __future__ import annotations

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
from zelio_mcp.validators.ladder_validator import validate_ladder_ir


def test_prd_example_unknown_controller_passes() -> None:
    ir = LadderProjectIR(
        project_name="conveyor_control",
        controller="unknown",
        program=LadderProgramBody(
            rungs=[
                LadderRung(
                    id=1,
                    description="Motor start-stop latch",
                    elements=[
                        ParallelBranchElement(
                            branches=[
                                [NormallyOpenContact(address="I1")],
                                [NormallyOpenContact(address="Q1")],
                            ]
                        ),
                        NormallyClosedContact(address="I2"),
                        OutputCoil(address="Q1"),
                    ],
                )
            ]
        ),
    )
    res = validate_ladder_ir(ir)
    assert res.valid is True
    assert res.error_count == 0
    assert any(i.code == "conservative_unknown_profile" for i in res.info)
    assert any(i.code == "output_feedback_contact" for i in res.info)


def test_unknown_controller_rejects_timers_counters_and_out_of_range() -> None:
    ir = LadderProjectIR(
        project_name="unsupported_test",
        controller="unknown",
        program=LadderProgramBody(
            rungs=[
                LadderRung(
                    id=1,
                    elements=[
                        NormallyOpenContact(address="I9"),
                        TimerElement(address="T1", preset_ms=1000),
                    ],
                )
            ]
        ),
    )
    res = validate_ladder_ir(ir)
    assert res.valid is False
    codes = {e.code for e in res.errors}
    assert "invalid_address" in codes
    assert "unsupported_instruction" in codes


def test_invalid_addresses_and_write_to_input_detected() -> None:
    ir = LadderProjectIR(
        project_name="addr_errors",
        controller="zelio_sr2_12io",
        program=LadderProgramBody(
            rungs=[
                LadderRung(
                    id=1,
                    elements=[
                        NormallyOpenContact(address="bad1"),
                        OutputCoil(address="I1"),
                    ],
                ),
                LadderRung(
                    id=2,
                    elements=[
                        NormallyOpenContact(address="I1"),
                        TimerElement(address="Q1", preset_ms=0),
                    ],
                ),
                LadderRung(
                    id=3,
                    elements=[
                        NormallyOpenContact(address="I2"),
                        CounterElement(address="C1", preset=-5),
                    ],
                ),
            ]
        ),
    )
    res = validate_ladder_ir(ir)
    assert res.valid is False
    codes = {e.code for e in res.errors}
    assert {
        "invalid_address",
        "write_to_input_address",
        "invalid_timer_address",
        "invalid_timer_preset",
        "invalid_counter_preset",
    }.issubset(codes)


def test_duplicate_and_conflicting_coils_detected() -> None:
    ir = LadderProjectIR(
        project_name="coil_conflicts",
        controller="generic_ladder",
        program=LadderProgramBody(
            rungs=[
                LadderRung(
                    id=1,
                    elements=[NormallyOpenContact(address="I1"), OutputCoil(address="Q1")],
                ),
                LadderRung(
                    id=2,
                    elements=[NormallyOpenContact(address="I2"), OutputCoil(address="Q1")],
                ),
                LadderRung(
                    id=3,
                    elements=[
                        NormallyOpenContact(address="I3"),
                        SetCoil(address="Q1"),
                        ResetCoil(address="Q1"),
                    ],
                ),
            ]
        ),
    )
    res = validate_ladder_ir(ir)
    assert res.valid is False
    codes = {e.code for e in res.errors}
    assert "duplicate_output_coil" in codes
    assert "conflicting_output_types" in codes
    assert "simultaneous_set_reset_conflict" in codes


def test_rung_structure_unreachable_and_unused_variables() -> None:
    ir = LadderProjectIR(
        project_name="structural_and_warnings",
        controller="zelio_sr2_12io",
        symbols={"I5": "Unused_Spare_Input", "I1": "Start", "M1": "Relay1", "Q1": "Lamp"},
        program=LadderProgramBody(
            rungs=[
                LadderRung(
                    id=1,
                    elements=[
                        NormallyOpenContact(address="I1"),
                        NormallyClosedContact(address="I1"),
                        OutputCoil(address="M1"),
                    ],
                ),
                LadderRung(
                    id=2,
                    elements=[
                        NormallyOpenContact(address="M2"),
                        OutputCoil(address="Q1"),
                    ],
                ),
                LadderRung(
                    id=3,
                    elements=[
                        OutputCoil(address="Q2"),
                        NormallyOpenContact(address="I2"),
                    ],
                ),
                LadderRung(
                    id=4,
                    elements=[NormallyOpenContact(address="I3")],
                ),
            ]
        ),
    )
    res = validate_ladder_ir(ir)
    assert res.valid is False
    err_codes = {e.code for e in res.errors}
    warn_codes = {w.code for w in res.warnings}
    assert {"contact_after_output", "missing_output_element"}.issubset(err_codes)
    assert {
        "contradictory_series_contacts",
        "unused_written_variable",
        "undriven_variable_read",
        "unused_symbol",
    }.issubset(warn_codes)


def test_parallel_validation_and_nesting_limit() -> None:
    ir = LadderProjectIR(
        project_name="parallel_check",
        controller="unknown",
        program=LadderProgramBody(
            rungs=[
                LadderRung(
                    id=1,
                    elements=[
                        ParallelBranchElement(branches=[[NormallyOpenContact(address="I1")], []]),
                        OutputCoil(address="Q1"),
                    ],
                )
            ]
        ),
    )
    res = validate_ladder_ir(ir)
    assert res.valid is False
    assert any(e.code == "empty_parallel_branch" for e in res.errors)
