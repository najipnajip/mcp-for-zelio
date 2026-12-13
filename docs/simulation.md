# Independent Ladder Logic Simulator (`ladder_simulate`)

> **Important Notice:** All simulation outputs are produced by the **independent MCP for Zelio software logic engine** (`mcp-for-zelio-independent-simulator`), **not** by the official Schneider Electric Zelio Soft 2 simulator or physical PLC hardware.

---

## 1. Execution Model

- **Validation gate:** `ladder_simulate` runs `validate_ladder_ir` first and refuses invalid IR unless `allow_invalid=True` is explicitly provided.
- **Scan-cycle order:** Each step applies `inputs` and executes `repeat` scan cycles of `dt_ms` simulated milliseconds. Rungs execute sequentially top-to-bottom (`id` order), evaluating series and parallel branches left-to-right.
- **Immediate coil visibility:** Standard `coil`, `set_coil`, and `reset_coil` updates apply immediately to the working bit table so downstream rungs in the same scan observe updated `M*` / `Q*` states.

---

## 2. Timer & Counter Behavior

- **`on_delay`:** Accumulates `dt_ms` up to `preset_ms` while rung power is `True`; sets `done=True` when `elapsed_ms >= preset_ms`; resets to `0` when rung power drops.
- **`off_delay`:** Sets `done=True` immediately while energized; counts `dt_ms` up to `preset_ms` after rung power drops, then clears `done=False`.
- **`pulse`:** Triggers on a rising edge of rung power and keeps `done=True` for `preset_ms`.
- **`up` counter:** Increments `count` on each rising edge of rung power (`done = count >= preset`).
- **`down` counter:** Initializes at `preset` and decrements on each rising edge (`done = count == 0`).
- **`reset_coil` on `T*` / `C*`:** Resets elapsed time / count and clears `done=False`.

---

## 3. Debugging Traces

Each `SimulationStepTrace` reports:
- `step_index`, `time_ms`, `dt_ms`, and optional `note`
- `inputs`, `outputs`, `internal_relays`, `timers`, `counters`
- `changed_bits` (diff compared to the previous scan)
- `rung_traces` (whether each rung was energized and exact coil/timer/counter actions taken)
