# Windows Setup Guide (Milestone 1)

## 1. Prerequisites

1. Windows 10 or Windows 11.
2. [`uv`](https://docs.astral.sh/uv/) installed (`uv --version`).
3. Python 3.11+ (if not installed globally, `uv sync` uses `.python-version` to provision Python 3.11 automatically).
4. *(Optional for live desktop inspection)* A legitimate local installation of Schneider Electric **Zelio Soft 2**.

## 2. Create Environment & Run Tests

From the repository root:

```powershell
uv sync --extra dev
uv run pytest -v
```

All unit tests and the MCP STDIO integration test run cleanly without requiring Zelio Soft 2 to be open.

## 3. Verifying Auto-Discovery on Your Machine

To verify that `mcp-for-zelio` detects your local Zelio Soft 2 installation without launching the GUI:

```powershell
uv run python -c "from zelio_mcp.server import create_server; _, c = create_server(); print(c.adapter.get_status().model_dump_json(indent=2)); print(c.adapter.get_version().model_dump_json(indent=2))"
```

If `Zelio2.exe` is in a non-standard directory, set `ZELIO_MCP_APP_PATH`:

```powershell
$env:ZELIO_MCP_APP_PATH = "C:\Program Files (x86)\Schneider Electric\Zelio2\ZelioSoft2 V5.4.2\Zelio2.exe"
```

## 4. Troubleshooting

- **STDIO JSON parse errors in an MCP client:** Ensure nothing prints to `stdout` when starting the server. `mcp-for-zelio` routes all Python logs to `stderr`.
- **UI inspection returns few or no controls:** Legacy Win32 applications may expose only a subset of controls to Windows UI Automation (`uia`). `zelio_inspect_ui` automatically falls back to `win32` when `uia` finds no elements and reports inaccessible nodes explicitly.
- **Workspace directory missing:** If `ZELIO_MCP_WORKSPACE_DIR` does not exist yet, `zelio_list_projects` returns `exists: false` with a warning rather than creating folders unexpectedly.
