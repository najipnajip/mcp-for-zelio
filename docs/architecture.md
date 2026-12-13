# MCP for Zelio Architecture

MCP for Zelio separates vendor-independent PLC logic from Windows desktop automation using an adapter-based modular architecture.

```text
AI Client (Claude Desktop / MCP STDIO Host)
        |  MCP / STDIO (JSON-RPC)
        v
MCP Interface Layer (src/zelio_mcp/server.py, tools/)
        |
        +----------------------------------+
        |                                  |
        v                                  v
Ladder & Simulation Core            Desktop & Project Layer
- ladder/ir.py & profiles.py        - desktop/protocols.py & win32_backend.py
- ladder/generator.py               - adapters/zelio_soft/adapter.py
- ladder/explainer.py & exporter.py - adapters/zelio_soft/mapper.py & workflow.py
- validators/ladder_validator.py    - projects/manager.py
- simulator/engine.py
```

## Architectural Principles
1. **Adapter isolation:** Generic ladder IR, validation, and simulation have zero dependency on `pywinauto`, `pyautogui`, or Zelio Soft 2 being installed.
2. **Protocol-backed testability:** `DesktopBackend` (`desktop/protocols.py`) decouples OS process/UIA/Win32 operations so unit tests run deterministically with `MockDesktopBackend`.
3. **STDIO safety:** All logging writes strictly to `stderr` (`core/logging.py`), keeping `stdout` clean for MCP JSON-RPC framing.
4. **Safe-by-default:** No shell execution tool is exposed, proprietary `.zm2`/`.z2b`/`.az2` files are read-only, file paths are confined to configured workspace/screenshot/backup roots, and consequential GUI/overwrite actions require `confirm=True`.
