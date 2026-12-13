# MCP for Zelio Tool, Resource & Prompt Reference

## 1. Application & GUI Tools (`src/zelio_mcp/tools/app_tools.py`)

| Tool | Purpose | Key Safety / Notes |
| :--- | :--- | :--- |
| `zelio_get_status` | Detect `Zelio2.exe` install path, running PIDs, and visible windows | Read-only; filters hidden GDI+/IME windows |
| `zelio_get_version` | Read version via PE metadata, window title, or install folder | Read-only; reports detection source |
| `zelio_launch` | Launch `Zelio2.exe` directly without a shell | Supports `dry_run=True`; avoids duplicate launch |
| `zelio_inspect_ui` | Traverse accessible UIA controls (with Win32 fallback) | Read-only; reports `inaccessible_count` |
| `zelio_take_screenshot` | Capture PNG screenshot of main window to `ZELIO_MCP_SCREENSHOT_DIR` | Path-traversal protected |
| `zelio_focus_window` | Verify PID, restore if minimized, and bring window to focus | Verifies target window belongs to `Zelio2.exe` |
| `zelio_invoke_control` | Match control by UIA/Win32 attributes or `menu_path` | Requires `confirm=True`; blocks destructive keywords unless `allow_destructive=True` |
| `zelio_prepare_gui_project` | Validate IR, map to Zelio Ladder steps, optionally open `Create new program` wizard | Requires `confirm=True`; refuses invalid IR by default |
| `zelio_build_in_gui` | Compile IR to grid ops and automate live Zelio Soft 2 wizard, ladder grid entry, consistency check, and `.zm2` Save As | Requires `confirm=True`; backs up existing `.zm2` before overwrite |

## 2. Project Management Tools (`src/zelio_mcp/tools/project_tools.py`)

| Tool | Purpose | Key Safety / Notes |
| :--- | :--- | :--- |
| `zelio_list_projects` | List workspace files and metadata | Read-only; blocks path traversal; hides `.zelio_backups` by default |
| `zelio_get_project_info` | Read size, timestamps, SHA-256, container hint, JSON summary, and limits | Read-only; marks `.zm2`/`.z2b`/`.az2` non-modifiable |
| `zelio_create_backup` | Copy workspace file to `ZELIO_MCP_BACKUP_DIR` with SHA-256 check | Never overwrites existing backups |
| `zelio_organize_projects` | Move workspace `.zm2`/`.json` files into a structured subfolder | Supports `dry_run=True`, requires `confirm=True`, creates SHA-256 pre-move backups |

## 3. Ladder Logic & Simulation Tools (`src/zelio_mcp/tools/ladder_tools.py`)

| Tool | Purpose | Key Safety / Notes |
| :--- | :--- | :--- |
| `ladder_generate` | Build Ladder IR from requirements (incl. blinker, star-delta, toggle, traffic light) or explicit `rungs` | Auto-validates against controller profile (`unknown` by default) |
| `ladder_validate` | Check addresses, coils, timers, counters, rung structure, unreachable logic, unused symbols | Returns `errors`, `warnings`, `info` |
| `ladder_explain` | Generate rung-by-rung explanation, ASCII ladder diagram, and I/O summary | Includes safety review disclaimer |
| `ladder_export_ir` | Export validated IR as `.json` inside `ZELIO_MCP_WORKSPACE_DIR` | Blocks invalid IR & non-`.json`; overwrite requires `overwrite=True` + `confirm=True` |
| `ladder_load_ir` | Load and parse `.json` Ladder IR from `ZELIO_MCP_WORKSPACE_DIR` | Read-only; blocks path traversal & non-`.json`; returns structured IR + validation summary |
| `ladder_simulate` | Run scan-cycle simulation across input steps (`on_delay`, `off_delay`, `pulse`, `up`/`down` counters) | Independent engine; refuses invalid IR by default |

## 4. Resources & Prompts

- `zelio://config/status` — Resolved paths and runtime configuration summary
- `zelio://safety/policy` — Operational and hardware safety boundaries
- `zelio://ladder/profiles` — Controller profiles (`unknown`, `generic_ladder`, `zelio_sr2_12io`, `zelio_sr3_26io`)
- `zelio_diagnostics_prompt` — Guided diagnostic prompt for local environment inspection
