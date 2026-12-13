# Testing Guide

## Running the Full Test Suite

```powershell
uv run pytest -v
```

Linting:

```powershell
uv run ruff check src tests
```

## Test Organization

- `tests/unit/` — Fast, offline tests requiring **no** running Zelio Soft 2 window (`MockDesktopBackend` in `tests/fixtures/mock_backend.py`):
  - `test_config_and_logging.py` — env settings and `stderr`-only logging
  - `test_zelio_adapter.py` — status, version precedence, launch, UI inspection, screenshots, and control safety guards
  - `test_project_manager.py` — listing, metadata, SHA-256 checksums, non-overwriting backups, path traversal protection
  - `test_ladder_validator.py` — profile restrictions, invalid addresses, duplicate/conflicting coils, rung structure, unreachable logic, unused variables
  - `test_ladder_tools_core.py` — generator, ASCII explainer, safe `.json` exporter
  - `test_simulator.py` — latch, `on_delay`/`off_delay`/`pulse` timers, `up`/`down` edge counters, invalid IR refusal
  - `test_gui_workflow.py` — IR-to-Zelio compatibility mapper and `zelio_prepare_gui_project` safety gates
- `tests/integration/test_mcp_stdio.py` — Spawns `python -m zelio_mcp` over a real MCP STDIO transport (`mcp.client.stdio`) and verifies tool/resource/prompt discovery and end-to-end tool calls.
