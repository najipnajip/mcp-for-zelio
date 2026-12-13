"""Vendor-independent Ladder Logic Intermediate Representation (IR)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field


class NormallyOpenContact(BaseModel):
    """Normally open (NO) contact: conducts when referenced bit/state is True."""

    type: Literal["normally_open"] = "normally_open"
    address: str = Field(..., min_length=1, description="Bit address such as I1, Q1, M1, T1, C1.")
    comment: str | None = None


class NormallyClosedContact(BaseModel):
    """Normally closed (NC) contact: conducts when referenced bit/state is False."""

    type: Literal["normally_closed"] = "normally_closed"
    address: str = Field(..., min_length=1, description="Bit address such as I2, Q1, M1, T1, C1.")
    comment: str | None = None


class OutputCoil(BaseModel):
    """Standard non-retentive output coil: assigns rung power state to target bit."""

    type: Literal["coil"] = "coil"
    address: str = Field(..., min_length=1, description="Writable output/relay bit such as Q1, M1.")
    comment: str | None = None


class SetCoil(BaseModel):
    """Latching SET coil: sets target bit True when energized."""

    type: Literal["set_coil"] = "set_coil"
    address: str = Field(..., min_length=1, description="Writable output/relay bit such as Q1, M1.")
    comment: str | None = None


class ResetCoil(BaseModel):
    """Unlatching RESET coil: resets target bit/timer/counter when energized."""

    type: Literal["reset_coil"] = "reset_coil"
    address: str = Field(
        ..., min_length=1, description="Target bit/timer/counter (Q1, M1, T1, C1)."
    )
    comment: str | None = None


class TimerElement(BaseModel):
    """Timer function block/coil driven by rung power."""

    type: Literal["timer"] = "timer"
    address: str = Field(..., min_length=1, description="Timer address such as T1.")
    mode: Literal["on_delay", "off_delay", "pulse"] = "on_delay"
    preset_ms: int = Field(..., description="Timer preset duration in milliseconds.")
    comment: str | None = None


class CounterElement(BaseModel):
    """Counter function block/coil driven by rising edges of rung power."""

    type: Literal["counter"] = "counter"
    address: str = Field(..., min_length=1, description="Counter address such as C1.")
    mode: Literal["up", "down"] = "up"
    preset: int = Field(..., description="Target count threshold.")
    comment: str | None = None


class ParallelBranchElement(BaseModel):
    """Parallel (OR) branches evaluated concurrently; conducts if any branch conducts."""

    type: Literal["parallel"] = "parallel"
    branches: list[list[LadderElement]] = Field(
        default_factory=list,
        description="List of series element sequences connected in parallel.",
    )
    comment: str | None = None


LadderElement = Annotated[
    (
        NormallyOpenContact
        | NormallyClosedContact
        | OutputCoil
        | SetCoil
        | ResetCoil
        | TimerElement
        | CounterElement
        | ParallelBranchElement
    ),
    Field(discriminator="type"),
]

ParallelBranchElement.model_rebuild()


class LadderRung(BaseModel):
    """Single horizontal ladder rung evaluated top-to-bottom, left-to-right."""

    id: int = Field(..., ge=1, description="1-based rung number.")
    description: str = Field(default="", description="Human-readable purpose of this rung.")
    elements: list[LadderElement] = Field(
        default_factory=list,
        description="Left-to-right series sequence of contacts, branches, and outputs.",
    )


class LadderProgramBody(BaseModel):
    """Program body container compatible with the PRD Ladder IR structure."""

    type: Literal["ladder"] = "ladder"
    rungs: list[LadderRung] = Field(default_factory=list)


class LadderProjectIR(BaseModel):
    """Top-level vendor-independent Ladder IR document."""

    schema_version: str = Field(default="1.0", description="Ladder IR schema version.")
    project_name: str = Field(..., min_length=1, description="Logical project name.")
    controller: str = Field(
        default="unknown",
        description="Target controller profile identifier (defaults to conservative 'unknown').",
    )
    symbols: dict[str, str] = Field(
        default_factory=dict,
        description="Optional address-to-label map (e.g., {'I1': 'Start_PB', 'Q1': 'Motor'}).",
    )
    program: LadderProgramBody = Field(default_factory=LadderProgramBody)
