"""Unit tests for Ladder IR generator, explainer, and safe exporter."""

from __future__ import annotations

from pathlib import Path

from zelio_mcp.config import ZelioMcpSettings
from zelio_mcp.ladder.explainer import explain_ladder_ir
from zelio_mcp.ladder.exporter import export_ladder_ir
from zelio_mcp.ladder.generator import generate_ladder_ir
from zelio_mcp.ladder.loader import load_ladder_ir


def test_generate_start_stop_and_timer_fallback_on_unknown() -> None:
    res = generate_ladder_ir(
        requirements="Motor start stop latch with pushbutton",
        project_name="motor_latch",
        controller="unknown",
    )
    assert res.ok is True
    assert res.pattern_used == "start_stop_latch"
    assert res.validation is not None and res.validation.valid is True

    timer_unknown = generate_ladder_ir(
        requirements="Delay 5 seconds before starting pump timer",
        project_name="pump_delay",
        controller="unknown",
    )
    assert timer_unknown.ok is True
    assert timer_unknown.pattern_used == "start_stop_latch_fallback"
    assert timer_unknown.validation is not None and timer_unknown.validation.valid is True
    assert any("does not support timers" in n for n in timer_unknown.notes)


def test_generate_timer_and_counter_on_zelio_profile() -> None:
    timer_res = generate_ladder_ir(
        requirements="Turn on pump after 3.5 seconds timer delay",
        project_name="pump_timer",
        controller="zelio_sr2_12io",
    )
    assert timer_res.ok is True
    assert timer_res.pattern_used == "on_delay_timer_sequence"
    assert timer_res.validation is not None and timer_res.validation.valid is True
    assert timer_res.ir is not None
    assert len(timer_res.ir.program.rungs) == 3

    counter_res = generate_ladder_ir(
        requirements="Count batch of 12 parts with counter and reset",
        project_name="box_counter",
        controller="zelio_sr2_12io",
    )
    assert counter_res.ok is True
    assert counter_res.pattern_used == "counter_batch"
    assert counter_res.validation is not None and counter_res.validation.valid is True


def test_explain_ladder_ir_produces_ascii_and_io_summary() -> None:
    gen = generate_ladder_ir(
        requirements="Start stop latch",
        project_name="conveyor",
        controller="unknown",
    )
    assert gen.ir is not None
    explanation = explain_ladder_ir(gen.ir)
    assert explanation.ok is True
    assert len(explanation.rungs) == 1
    assert "R01:" in explanation.rungs[0].ascii_diagram
    assert explanation.io_summary["inputs"] == ["I1", "I2"]
    assert explanation.io_summary["outputs"] == ["Q1"]


def test_export_ladder_ir_safety_and_overwrite_confirmation(tmp_path: Path) -> None:
    settings = ZelioMcpSettings(workspace_dir=tmp_path)
    gen = generate_ladder_ir(
        requirements="Guard interlock",
        project_name="safety_gate",
        controller="unknown",
    )
    assert gen.ir is not None

    # Rejects proprietary .zm2 extension
    bad_ext = export_ladder_ir(gen.ir, settings=settings, relative_path="gate.zm2")
    assert bad_ext.ok is False
    assert bad_ext.error is not None
    assert bad_ext.error.code == "safety_policy_error"

    # Rejects path traversal
    escape = export_ladder_ir(gen.ir, settings=settings, relative_path="../evil.json")
    assert escape.ok is False
    assert escape.error is not None
    assert escape.error.code == "project_access_error"

    # Dry run does not write file
    dry = export_ladder_ir(gen.ir, settings=settings, relative_path="gate.json", dry_run=True)
    assert dry.ok is True
    assert dry.exported is False
    assert not (tmp_path / "gate.json").exists()

    # Initial export succeeds
    first = export_ladder_ir(gen.ir, settings=settings, relative_path="gate.json")
    assert first.ok is True
    assert first.exported is True
    assert (tmp_path / "gate.json").is_file()

    # Overwrite without confirm=True is blocked
    blocked = export_ladder_ir(
        gen.ir, settings=settings, relative_path="gate.json", overwrite=True, confirm=False
    )
    assert blocked.ok is False
    assert blocked.confirmation_required is True

    # Overwrite with overwrite=True and confirm=True succeeds
    confirmed = export_ladder_ir(
        gen.ir, settings=settings, relative_path="gate.json", overwrite=True, confirm=True
    )
    assert confirmed.ok is True
    assert confirmed.exported is True


def test_load_ladder_ir_roundtrip_and_safety_checks(tmp_path: Path) -> None:
    settings = ZelioMcpSettings(workspace_dir=tmp_path)
    gen = generate_ladder_ir(
        requirements="Start stop latch",
        project_name="load_gate",
        controller="unknown",
    )
    assert gen.ir is not None
    exported = export_ladder_ir(gen.ir, settings=settings, relative_path="sub/load_gate.json")
    assert exported.ok is True

    # Valid roundtrip load
    loaded = load_ladder_ir(settings=settings, relative_path="sub/load_gate.json")
    assert loaded.ok is True
    assert loaded.loaded is True
    assert loaded.project_name == "load_gate"
    assert loaded.controller == "unknown"
    assert loaded.rung_count == 1
    assert loaded.sha256 is not None and len(loaded.sha256) == 64
    assert loaded.ir is not None
    assert loaded.validation is not None and loaded.validation.valid is True

    # Blocks non-.json, path traversal, and missing files
    bad_ext = load_ladder_ir(settings=settings, relative_path="gate.zm2")
    assert bad_ext.ok is False and bad_ext.error is not None
    assert bad_ext.error.code == "safety_policy_error"

    escape = load_ladder_ir(settings=settings, relative_path="../secret.json")
    assert escape.ok is False and escape.error is not None
    assert escape.error.code == "project_access_error"

    missing = load_ladder_ir(settings=settings, relative_path="missing.json")
    assert missing.ok is False and missing.error is not None
    assert missing.error.code == "project_not_found"

    # Malformed JSON and invalid schema return structured errors
    (tmp_path / "broken.json").write_text("{bad json", encoding="utf-8")
    bad_json = load_ladder_ir(settings=settings, relative_path="broken.json")
    assert bad_json.ok is False and bad_json.error is not None
    assert bad_json.error.code == "invalid_json"

    (tmp_path / "bad_schema.json").write_text('{"foo": 1}', encoding="utf-8")
    bad_schema = load_ladder_ir(settings=settings, relative_path="bad_schema.json")
    assert bad_schema.ok is False and bad_schema.error is not None
    assert bad_schema.error.code == "ir_schema_error"

    # Semantically invalid IR (timer on conservative 'unknown' controller)
    timer_ir = generate_ladder_ir(
        requirements="Delay 3 seconds",
        project_name="timer_draft",
        controller="zelio_sr2_12io",
    ).ir
    assert timer_ir is not None
    draft_ir = timer_ir.model_copy(update={"controller": "unknown"})
    export_draft = export_ladder_ir(
        draft_ir, settings=settings, relative_path="draft.json", allow_invalid=True
    )
    assert export_draft.ok is True

    draft_ok = load_ladder_ir(settings=settings, relative_path="draft.json", allow_invalid=True)
    assert draft_ok.ok is True and draft_ok.loaded is True
    assert draft_ok.validation is not None and draft_ok.validation.valid is False

    draft_strict = load_ladder_ir(
        settings=settings, relative_path="draft.json", allow_invalid=False
    )
    assert draft_strict.ok is False and draft_strict.loaded is False
    assert draft_strict.error is not None and draft_strict.error.code == "validation_failed"


def test_generate_industrial_patterns_and_toggle_simulation() -> None:
    from zelio_mcp.simulator.engine import SimulationStepInput, simulate_ladder_ir

    # 1. Blinker oscillator
    blinker = generate_ladder_ir(
        requirements="Blink warning lamp every 2 seconds",
        project_name="beacon",
        controller="zelio_sr2_12io",
    )
    assert blinker.pattern_used == "blinker_oscillator"
    assert blinker.validation is not None and blinker.validation.valid is True

    # 2. Star-delta motor starter
    star_delta = generate_ladder_ir(
        requirements="Star-delta motor starter 5 seconds",
        project_name="pump_sd",
        controller="zelio_sr2_12io",
    )
    assert star_delta.pattern_used == "star_delta_starter"
    assert star_delta.validation is not None and star_delta.validation.valid is True

    # 3. Traffic light sequence (even when mentioning timer)
    traffic = generate_ladder_ir(
        requirements="Lampu lalu lintas siklus berulang menggunakan timer",
        project_name="tl_demo",
        controller="zelio_sr2_12io",
    )
    assert traffic.pattern_used == "traffic_light_sequence"
    assert traffic.validation is not None and traffic.validation.valid is True

    # 4. Single-button toggle flip-flop works even on conservative 'unknown' profile
    toggle = generate_ladder_ir(
        requirements="Single button toggle output lamp",
        project_name="toggle_q1",
        controller="unknown",
    )
    assert toggle.pattern_used == "toggle_flip_flop"
    assert toggle.ir is not None
    assert toggle.validation is not None and toggle.validation.valid is True
    sim = simulate_ladder_ir(
        toggle.ir,
        steps=[
            SimulationStepInput(inputs={"I1": True}, dt_ms=100, repeat=2),   # 1st press -> Q1 ON
            SimulationStepInput(inputs={"I1": False}, dt_ms=100, repeat=1),  # release -> stays ON
            SimulationStepInput(inputs={"I1": True}, dt_ms=100, repeat=1),   # 2nd press -> Q1 OFF
        ],
    )
    assert [t.outputs["Q1"] for t in sim.traces] == [True, True, True, False]
