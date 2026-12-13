# MCP for Zelio Examples

Ready-to-run examples demonstrating the Ladder IR format, independent simulator, and MCP STDIO client integration.

## Files
- [conveyor_latch.json](conveyor_latch.json) — Minimal start-stop seal-in latch (`controller: "unknown"`)
- [pump_delay_sr2.json](pump_delay_sr2.json) — 3-rung on-delay pump timer sequence (`controller: "zelio_sr2_12io"`)
- [demo_workflow.py](demo_workflow.py) — Python API demo (status, validation, ASCII explanation, simulation, and GUI workflow dry-run)
- [mcp_client_demo.py](mcp_client_demo.py) — Full MCP STDIO client demo connecting to `python -m zelio_mcp`

## Run the Demos

```powershell
uv run python examples/demo_workflow.py
uv run python examples/mcp_client_demo.py
```
