# MCP for Zelio

An independent, open-source **Model Context Protocol (MCP)** server (STDIO transport) for AI-assisted workflows with **Schneider Electric Zelio Soft 2** on Windows.

> **Disclaimer:** MCP for Zelio is an independent open-source project and is **not** affiliated with, endorsed by, or sponsored by Schneider Electric. It is not a replacement for engineering review, safety validation, or official PLC programming tools. Users must obtain and license Zelio Soft 2 independently.

---

## Current Status — MVP Complete (Milestones 1–6)

Implemented and verified:
- **Milestone 1 (Foundation):** Python 3.11+ (`uv`), MCP STDIO server (`mcp` SDK `MCPServer`), stderr-only logging, Windows `Zelio2.exe` auto-discovery, PE version inspection, and read-only workspace listing.
- **Milestone 2 (Desktop Integration):**
  - Live window filtering for MFC/GDI+ apps, window PNG screenshot capture (`zelio_take_screenshot`), window focus (`zelio_focus_window`), and safe-by-default control invocation (`zelio_invoke_control`)
  - Documented live `ZelioSoft 2 V5.4.2` UIA/Win32 control findings in [docs/desktop-integration.md](docs/desktop-integration.md)
- **Milestone 3 (Project Intelligence):**
  - Read-only project metadata inspection (`zelio_get_project_info`) with SHA-256 checksum, container header hint, JSON IR summary, and explicit format limitations
  - Non-destructive, SHA-256-verified timestamped backups (`zelio_create_backup`) and safe folder organization (`zelio_organize_projects`)
  - Documented file-format policy in [docs/project-intelligence.md](docs/project-intelligence.md)
- **Milestone 4 (Ladder Logic Engine):**
  - Vendor-independent Ladder IR with controller profiles (`unknown`, `generic_ladder`, `zelio_sr2_12io`, `zelio_sr3_26io`)
  - Static Logic Validator (`ladder_validate`), offline generator (`ladder_generate`), ASCII explainer (`ladder_explain`), and safe `.json` exporter/loader (`ladder_export_ir`, `ladder_load_ir`)
  - Full IR specification in [docs/ladder-ir-spec.md](docs/ladder-ir-spec.md)
- **Milestone 5 (Simulation):**
  - Independent software scan-cycle PLC simulator (`ladder_simulate`) supporting input sequences, `Q`/`M` coils, `set_coil`/`reset_coil`, `on_delay`/`off_delay`/`pulse` timers, `up`/`down` edge-triggered counters, `changed_bits` diffs, and per-rung execution traces
  - Clearly distinguished from the official Zelio Soft 2 simulator; see [docs/simulation.md](docs/simulation.md)
- **Milestone 6 (Zelio GUI Integration):**
  - IR-to-Zelio compatibility mapper, safe GUI project wizard (`zelio_prepare_gui_project`), and automated Ladder grid builder + Save As `.zm2` (`zelio_build_in_gui`) using `confirm=True` and pre-overwrite backup
  - Compatibility limitations documented in [docs/gui-integration.md](docs/gui-integration.md)

### Available MCP Capabilities
- **Tools (19):**
  - Application & GUI: `zelio_get_status`, `zelio_get_version`, `zelio_launch`, `zelio_inspect_ui`, `zelio_take_screenshot`, `zelio_focus_window`, `zelio_invoke_control`, `zelio_prepare_gui_project`, `zelio_build_in_gui`
  - Projects: `zelio_list_projects`, `zelio_get_project_info`, `zelio_create_backup`, `zelio_organize_projects`
  - Ladder & Simulation: `ladder_generate`, `ladder_validate`, `ladder_explain`, `ladder_export_ir`, `ladder_load_ir`, `ladder_simulate`
- **Resources (3):** `zelio://config/status`, `zelio://safety/policy`, `zelio://ladder/profiles`
- **Prompts (1):** `zelio_diagnostics_prompt`

---

## Requirements

- **OS:** Windows 10 / 11
- **Python:** 3.11+ (managed automatically by `uv`)
- **Package manager:** [`uv`](https://docs.astral.sh/uv/)
- **Optional for live desktop tools:** Schneider Electric Zelio Soft 2 (e.g., `C:\Program Files (x86)\Schneider Electric\Zelio2\ZelioSoft2 V5.4.2\Zelio2.exe`)

---

## Installation & Testing

```powershell
uv sync --extra dev
uv run pytest -v
```

---

## Running the MCP Server (STDIO)

```powershell
uv run mcp-for-zelio
```

Or via module execution:

```powershell
uv run python -m zelio_mcp
```

### Configuration Environment Variables

| Variable | Default | Description |
| :--- | :--- | :--- |
| `ZELIO_MCP_APP_PATH` | Auto-discovered | Explicit path to `Zelio2.exe` |
| `ZELIO_MCP_WORKSPACE_DIR` | `~/Documents/ZelioProjects` | Local folder for PLC project files |
| `ZELIO_MCP_SCREENSHOT_DIR` | `~/Documents/ZelioProjects/screenshots` | Directory for captured PNG screenshots |
| `ZELIO_MCP_BACKUP_DIR` | `<workspace>/.zelio_backups` | Directory for verified project backups |
| `ZELIO_MCP_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, or `ERROR` (logged to `stderr`) |
| `ZELIO_MCP_LOG_FILE` | Unset | Optional file path for persistent logs |
| `ZELIO_MCP_LAUNCH_TIMEOUT_SECONDS` | `15.0` | Window detection wait timeout after launch |
| `ZELIO_MCP_UI_INSPECT_MAX_DEPTH` | `3` | Default UI tree depth limit |
| `ZELIO_MCP_UI_INSPECT_MAX_ELEMENTS` | `100` | Default max UI elements returned |

---

## MCP Client Configuration Example

For Claude Desktop or another STDIO MCP client (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "mcp-for-zelio": {
      "command": "uv",
      "args": [
        "--directory",
        "C:/path/to/mcp-for-zelio",
        "run",
        "mcp-for-zelio"
      ],
      "env": {
        "ZELIO_MCP_APP_PATH": "C:/Program Files (x86)/Schneider Electric/Zelio2/ZelioSoft2 V5.4.2/Zelio2.exe",
        "ZELIO_MCP_WORKSPACE_DIR": "C:/Users/yourname/Documents/ZelioProjects",
        "ZELIO_MCP_SCREENSHOT_DIR": "C:/Users/yourname/Documents/ZelioProjects/screenshots",
        "ZELIO_MCP_LOG_LEVEL": "INFO"
      }
    }
  }
}
```

## Documentation

- [Windows Setup & Client Configuration](docs/setup-windows.md)
- [Architecture Overview](docs/architecture.md)
- [MCP Tool, Resource & Prompt Reference](docs/tool-reference.md)
- [Ladder IR Specification](docs/ladder-ir-spec.md)
- [Independent Simulator Guide](docs/simulation.md)
- [Desktop Integration & UI Findings](docs/desktop-integration.md)
- [GUI Project Creation Workflow](docs/gui-integration.md)
- [Project Intelligence & Format Policy](docs/project-intelligence.md)
- [Testing Guide](docs/testing.md)
- [Troubleshooting Guide](docs/troubleshooting.md)
- [Legal Disclaimer](docs/legal-disclaimer.md)

---

## License & Third-Party Inventory

Original project code is licensed under the **MIT License** ([LICENSE](LICENSE)).
See [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) and [docs/legal-disclaimer.md](docs/legal-disclaimer.md) for the complete dependency inventory and proprietary-software notice.

Core runtime dependencies:
- `mcp` (MIT) — Model Context Protocol Python SDK
- `pydantic` / `pydantic-settings` (MIT) — schema validation and configuration
- `psutil` (BSD-3-Clause) — process discovery
- `pywinauto` (BSD-3-Clause) / `pywin32` (PSF) — Windows UI Automation & Win32 access
- `pillow` (MIT-CMU) — screenshot image capture and PNG encoding
- `pyautogui` (BSD) — GUI drag/click automation support dependency
