# Troubleshooting Guide

## 1. MCP Client Fails with JSON Parse Errors on STDIO
- **Cause:** Non-JSON text written to `stdout`.
- **Check:** Ensure no custom scripts print to `stdout` when running `mcp-for-zelio`. All `zelio_mcp` logs go to `stderr` (`ZELIO_MCP_LOG_LEVEL`, `ZELIO_MCP_LOG_FILE`).

## 2. `zelio_get_status` Reports `installed: false`
- **Cause:** `Zelio2.exe` is installed outside standard `Program Files (x86)\Schneider Electric\Zelio2\*\Zelio2.exe` paths.
- **Fix:** Set `ZELIO_MCP_APP_PATH` explicitly to your `Zelio2.exe` location.

## 3. `zelio_invoke_control` Does Not Trigger a Dialog Button
- **Cause:** Some MFC `#32770` owner-drawn buttons (such as `57600` on `Welcome`) ignore `click_input()` when focus has just changed.
- **Fix:** Use `action="invoke"` (UIA `InvokePattern`) when targeting buttons by `automation_id`, and ensure the button is enabled first (e.g., `12324` `Next >` is disabled until a module is selected).

## 4. `zelio_list_projects` Reports `exists: false`
- **Cause:** Default workspace `~/Documents/ZelioProjects` does not exist yet.
- **Fix:** Create the directory or set `ZELIO_MCP_WORKSPACE_DIR` to your existing projects folder.

## 5. `ladder_generate` Falls Back Instead of Creating Timers/Counters
- **Cause:** Default `controller="unknown"` intentionally disables extended instructions for safety.
- **Fix:** Pass `controller="zelio_sr2_12io"`, `"zelio_sr3_26io"`, or `"generic_ladder"` when your target controller supports timers and counters.
