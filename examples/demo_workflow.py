"""Offline Python workflow demo: load IR, validate, explain, simulate, and preview GUI steps."""

from __future__ import annotations

from pathlib import Path

from zelio_mcp.adapters.zelio_soft.workflow import execute_gui_project_workflow
from zelio_mcp.ladder.explainer import explain_ladder_ir
from zelio_mcp.ladder.ir import LadderProjectIR
from zelio_mcp.server import create_server
from zelio_mcp.simulator.engine import SimulationStepInput, simulate_ladder_ir
from zelio_mcp.validators.ladder_validator import validate_ladder_ir


def main() -> None:
    _, container = create_server()

    status = container.adapter.get_status()
    version = container.adapter.get_version()
    print("=== 1. Zelio Soft 2 Status & Version ===")
    print(f"Installed: {status.installed} | Running: {status.running} | Path: {status.app_path}")
    print(f"Version: {version.version} (source={version.source})\n")

    ir_path = Path(__file__).with_name("pump_delay_sr2.json")
    ir = LadderProjectIR.model_validate_json(ir_path.read_text(encoding="utf-8"))

    print("=== 2. Ladder Validation ===")
    val = validate_ladder_ir(ir)
    print(val.summary, "\n")

    print("=== 3. Ladder ASCII Explanation ===")
    exp = explain_ladder_ir(ir)
    for rung in exp.rungs:
        print(rung.ascii_diagram)
        print(f"  {rung.condition_summary} -> {rung.action_summary}")
    print()

    print("=== 4. Independent Simulation Trace ===")
    sim = simulate_ladder_ir(
        ir,
        steps=[
            SimulationStepInput(inputs={"I1": True, "I2": False}, dt_ms=1000, note="Press Start"),
            SimulationStepInput(inputs={"I1": False, "I2": False}, dt_ms=1000, note="Release"),
            SimulationStepInput(inputs={"I1": False, "I2": True}, dt_ms=100, note="Press Stop"),
        ],
    )
    print(f"Engine: {sim.simulator_engine}")
    print(f"Notice: {sim.disclaimer}")
    for trace in sim.traces:
        print(
            f"  step={trace.step_index} t={trace.time_ms}ms ({trace.note}) "
            f"M1={trace.internal_relays['M1']} T1.done={trace.timers['T1'].done} "
            f"Q1={trace.outputs['Q1']}"
        )
    print()

    print("=== 5. GUI Project Workflow (dry_run=True) ===")
    gui = execute_gui_project_workflow(container.adapter, ir, dry_run=True)
    for step in gui.steps:
        print(f"  [{step.step_number}] ({step.automation_mode}) {step.description}")


if __name__ == "__main__":
    main()
