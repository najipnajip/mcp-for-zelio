# Ladder Logic Intermediate Representation (IR) Specification

**MCP for Zelio** uses a vendor-independent JSON **Ladder IR** (`schema_version = "1.0"`) so PLC logic can be generated, validated, explained, and simulated independently of Schneider Electric Zelio Soft 2.

---

## 1. Document Structure

```json
{
  "schema_version": "1.0",
  "project_name": "conveyor_control",
  "controller": "unknown",
  "symbols": {
    "I1": "Start_PB",
    "I2": "Stop_NC",
    "Q1": "Motor_Contactor"
  },
  "program": {
    "type": "ladder",
    "rungs": [
      {
        "id": 1,
        "description": "Motor start-stop seal-in latch",
        "elements": [
          {
            "type": "parallel",
            "branches": [
              [{"type": "normally_open", "address": "I1"}],
              [{"type": "normally_open", "address": "Q1"}]
            ]
          },
          {"type": "normally_closed", "address": "I2"},
          {"type": "coil", "address": "Q1"}
        ]
      }
    ]
  }
}
```

---

## 2. Supported Element Types

| `type` | Role | Required Fields |
| :--- | :--- | :--- |
| `normally_open` | NO contact (conducts when bit is `True`) | `address` |
| `normally_closed` | NC contact (conducts when bit is `False`) | `address` |
| `coil` | Standard non-retentive output coil | `address` |
| `set_coil` | Latching SET coil | `address` |
| `reset_coil` | Unlatching RESET coil (for `Q`/`M`/`T`/`C`) | `address` |
| `timer` | Timer block (`on_delay`, `off_delay`, `pulse`) | `address` (`T*`), `preset_ms > 0` |
| `counter` | Counter block (`up`, `down`) | `address` (`C*`), `preset >= 1` |
| `parallel` | Parallel OR branches (each branch is a series list) | `branches` |

Series connections are represented sequentially in `elements` (or inside each branch list).

---

## 3. Controller Profiles (`zelio://ladder/profiles`)

MCP for Zelio **never** assumes an `"unknown"` controller supports extended instructions:

| Profile ID | Inputs | Outputs | Relays | Timers | Counters | Extended Instructions (`set_coil`, `reset_coil`, `timer`, `counter`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `unknown` | `I1..I6` | `Q1..Q4` | `M1..M8` | — | — | **Disabled** (NO/NC, `coil`, `parallel` only) |
| `generic_ladder` | `I1..I16` | `Q1..Q12` | `M1..M56` | `T1..T28` | `C1..C28` | Enabled |
| `zelio_sr2_12io` (alias `SR2B121BD`) | `I1..I8` | `Q1..Q4` | `M1..M28` | `T1..T16` | `C1..C16` | Enabled |
| `zelio_sr3_26io` (alias `SR3B261BD`) | `I1..I16` | `Q1..Q10` | `M1..M56` | `T1..T28` | `C1..C28` | Enabled |

---

## 4. Validation Rules & Severities (`ladder_validate`)

- **Error (`valid = false`):**
  - Unknown/unsupported instructions for the active controller profile
  - Malformed or out-of-range addresses, or writing a coil to an input (`I*`)
  - Duplicate standard output coils (`Q*`/`M*`), duplicate timer/counter definitions
  - Conflicting output types (`coil` mixed with `set_coil`/`reset_coil`), simultaneous SET+RESET in the same rung
  - Invalid timer/counter presets (`<= 0`) or mismatched block addresses
  - Structural errors: empty program/rung/branch, missing output element, contact placed after output coil, excessive nesting depth
- **Warning (`valid = true` with review required):**
  - Contradictory series contacts (`NO(X)` and `NC(X)` in series — unreachable logic)
  - Unconditional output (no input contacts)
  - Unmatched `set_coil` / `reset_coil`
  - Unused declared symbol, written internal variable never read, or internal variable read but never driven
- **Info:**
  - Conservative `"unknown"` profile notice and output feedback (`Q*` read as contact for seal-in)

---

## 5. Export & Load Safety (`ladder_export_ir`, `ladder_load_ir`)

- **Export (`ladder_export_ir`):** Validates IR before writing (rejects invalid IR unless `allow_invalid=True`).
- Writes/reads **only** `.json` files inside `ZELIO_MCP_WORKSPACE_DIR` (blocks path traversal and proprietary extensions such as `.zm2`/`.z2b`).
- Refuses to overwrite an existing `.json` file unless both `overwrite=True` and `confirm=True` are explicitly provided.
- **Load (`ladder_load_ir`):** Read-only JSON parsing + Pydantic schema validation + optional static validation (`validate=True`, `allow_invalid=True` by default for drafts) returning the parsed `ir` object ready for `ladder_simulate`, `ladder_explain`, or `zelio_build_in_gui`.
