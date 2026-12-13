"""End-to-end integration tests over real MCP STDIO transport."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client


async def test_mcp_stdio_discovery_and_tool_invocation(tmp_path: Path) -> None:
    # Prepare isolated dummy Zelio installation and project workspace.
    exe = tmp_path / "ZelioSoft2 V5.4.2" / "Zelio2.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"MZ")

    ws = tmp_path / "workspace"
    ws.mkdir()
    (ws / "sample_conveyor.zm2").write_bytes(b"STUB_ZM2")

    env = dict(os.environ)
    env["ZELIO_MCP_APP_PATH"] = str(exe)
    env["ZELIO_MCP_WORKSPACE_DIR"] = str(ws)
    env["ZELIO_MCP_LOG_LEVEL"] = "WARNING"

    server_params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "zelio_mcp"],
        env=env,
    )

    async with (
        stdio_client(server_params) as (read_stream, write_stream),
        ClientSession(read_stream, write_stream) as session,
    ):
            init_result = await session.initialize()
            assert init_result.server_info.name == "mcp-for-zelio"

            # 1. Verify tool discovery.
            tools_res = await session.list_tools()
            tool_names = {t.name for t in tools_res.tools}
            assert {
                "zelio_get_status",
                "zelio_get_version",
                "zelio_launch",
                "zelio_inspect_ui",
                "zelio_take_screenshot",
                "zelio_focus_window",
                "zelio_invoke_control",
                "zelio_prepare_gui_project",
                "zelio_build_in_gui",
                "zelio_list_projects",
                "zelio_get_project_info",
                "zelio_create_backup",
                "zelio_organize_projects",
                "ladder_generate",
                "ladder_validate",
                "ladder_explain",
                "ladder_export_ir",
                "ladder_load_ir",
                "ladder_simulate",
            }.issubset(tool_names)

            # 2. Verify resource & prompt discovery.
            resources_res = await session.list_resources()
            resource_uris = {str(r.uri) for r in resources_res.resources}
            assert "zelio://config/status" in resource_uris
            assert "zelio://safety/policy" in resource_uris
            assert "zelio://ladder/profiles" in resource_uris

            prompts_res = await session.list_prompts()
            prompt_names = {p.name for p in prompts_res.prompts}
            assert "zelio_diagnostics_prompt" in prompt_names

            # 3. Verify tool invocation via MCP protocol.
            status_call = await session.call_tool("zelio_get_status", {})
            assert not status_call.is_error
            status_payload = status_call.structured_content or json.loads(
                status_call.content[0].text
            )
            assert status_payload["ok"] is True
            assert status_payload["installed"] is True
            assert status_payload["app_path"] == str(exe)

            version_call = await session.call_tool("zelio_get_version", {})
            assert not version_call.is_error
            version_payload = version_call.structured_content or json.loads(
                version_call.content[0].text
            )
            assert version_payload["version"] == "5.4.2"
            assert version_payload["source"] == "install_dir"

            launch_dry_call = await session.call_tool("zelio_launch", {"dry_run": True})
            assert not launch_dry_call.is_error
            launch_payload = launch_dry_call.structured_content or json.loads(
                launch_dry_call.content[0].text
            )
            assert launch_payload["ok"] is True
            assert launch_payload["dry_run"] is True
            assert launch_payload["launched"] is False

            projects_call = await session.call_tool("zelio_list_projects", {})
            assert not projects_call.is_error
            projects_payload = projects_call.structured_content or json.loads(
                projects_call.content[0].text
            )
            assert projects_payload["ok"] is True
            assert projects_payload["total_files"] == 1
            assert projects_payload["files"][0]["name"] == "sample_conveyor.zm2"

            # Verify Milestone 3 project info and verified backup over MCP STDIO.
            info_call = await session.call_tool(
                "zelio_get_project_info", {"relative_path": "sample_conveyor.zm2"}
            )
            assert not info_call.is_error
            info_payload = info_call.structured_content or json.loads(info_call.content[0].text)
            assert info_payload["ok"] is True
            assert info_payload["format_category"] == "zelio_project"
            assert info_payload["is_modifiable_by_mcp"] is False
            assert len(info_payload["sha256"]) == 64

            backup_call = await session.call_tool(
                "zelio_create_backup",
                {"relative_path": "sample_conveyor.zm2", "label": "mcp_test"},
            )
            assert not backup_call.is_error
            backup_payload = backup_call.structured_content or json.loads(
                backup_call.content[0].text
            )
            assert backup_payload["ok"] is True
            assert backup_payload["backed_up"] is True
            assert backup_payload["integrity_verified"] is True
            assert Path(backup_payload["backup_path"]).is_file()

            # Verify Milestone 4 ladder tools workflow over MCP STDIO.
            gen_call = await session.call_tool(
                "ladder_generate",
                {
                    "requirements": "Delay 2 seconds timer before energizing pump",
                    "project_name": "pump_seq",
                    "controller": "zelio_sr2_12io",
                },
            )
            assert not gen_call.is_error
            gen_payload = gen_call.structured_content or json.loads(gen_call.content[0].text)
            assert gen_payload["ok"] is True
            assert gen_payload["validation"]["valid"] is True

            ir_dict = gen_payload["ir"]
            val_call = await session.call_tool("ladder_validate", {"ir": ir_dict})
            assert not val_call.is_error
            val_payload = val_call.structured_content or json.loads(val_call.content[0].text)
            assert val_payload["valid"] is True

            # Deliberately introduce an error (duplicate coil Q1) and validate.
            broken_ir = json.loads(json.dumps(ir_dict))
            broken_ir["program"]["rungs"].append(
                {
                    "id": 99,
                    "description": "Duplicate coil fault",
                    "elements": [
                        {"type": "normally_open", "address": "I3"},
                        {"type": "coil", "address": "Q1"},
                    ],
                }
            )
            broken_val = await session.call_tool("ladder_validate", {"ir": broken_ir})
            broken_payload = broken_val.structured_content or json.loads(
                broken_val.content[0].text
            )
            assert broken_payload["valid"] is False
            assert any(e["code"] == "duplicate_output_coil" for e in broken_payload["errors"])

            explain_call = await session.call_tool("ladder_explain", {"ir": ir_dict})
            explain_payload = explain_call.structured_content or json.loads(
                explain_call.content[0].text
            )
            assert explain_payload["ok"] is True
            assert len(explain_payload["rungs"]) == 3

            export_call = await session.call_tool(
                "ladder_export_ir",
                {"ir": ir_dict, "relative_path": "pump_seq.json"},
            )
            export_payload = export_call.structured_content or json.loads(
                export_call.content[0].text
            )
            assert export_payload["ok"] is True
            assert export_payload["exported"] is True
            assert (ws / "pump_seq.json").is_file()

            load_call = await session.call_tool(
                "ladder_load_ir",
                {"relative_path": "pump_seq.json"},
            )
            assert not load_call.is_error
            load_payload = load_call.structured_content or json.loads(load_call.content[0].text)
            assert load_payload["ok"] is True
            assert load_payload["loaded"] is True
            assert load_payload["project_name"] == "pump_seq"
            assert load_payload["ir"]["program"]["rungs"] == ir_dict["program"]["rungs"]

            org_call = await session.call_tool(
                "zelio_organize_projects",
                {
                    "relative_paths": ["pump_seq.json"],
                    "target_subdirectory": "archive",
                    "dry_run": True,
                },
            )
            assert not org_call.is_error
            org_payload = org_call.structured_content or json.loads(org_call.content[0].text)
            assert org_payload["ok"] is True
            assert org_payload["dry_run"] is True
            assert len(org_payload["moves"]) == 1

            # Verify Milestone 5 independent simulation over MCP STDIO.
            sim_call = await session.call_tool(
                "ladder_simulate",
                {
                    "ir": ir_dict,
                    "steps": [
                        {"inputs": {"I1": True, "I2": False}, "dt_ms": 1000, "repeat": 2},
                        {"inputs": {"I1": False, "I2": True}, "dt_ms": 100, "repeat": 1},
                    ],
                },
            )
            assert not sim_call.is_error
            sim_payload = sim_call.structured_content or json.loads(sim_call.content[0].text)
            assert sim_payload["ok"] is True
            assert sim_payload["simulator_engine"] == "mcp-for-zelio-independent-simulator"
            assert "NOT by the official Schneider Electric Zelio Soft 2 simulator" in (
                sim_payload["disclaimer"]
            )
            assert [t["outputs"]["Q1"] for t in sim_payload["traces"]] == [False, True, False]

            # Verify Milestone 6 GUI compatibility workflow (dry_run) over MCP STDIO.
            gui_call = await session.call_tool(
                "zelio_prepare_gui_project",
                {"ir": ir_dict, "dry_run": True},
            )
            assert not gui_call.is_error
            gui_payload = gui_call.structured_content or json.loads(gui_call.content[0].text)
            assert gui_payload["ok"] is True
            assert gui_payload["dry_run"] is True
            assert gui_payload["compatibility"]["compatible"] is True
            assert len(gui_payload["steps"]) == 5

            build_dry = await session.call_tool(
                "zelio_build_in_gui",
                {
                    "ir": ir_dict,
                    "module_reference": "SR2B121BD",
                    "output_zm2_relative_path": "pump_seq.zm2",
                    "dry_run": True,
                },
            )
            assert not build_dry.is_error
            build_payload = build_dry.structured_content or json.loads(build_dry.content[0].text)
            assert build_payload["ok"] is True
            assert build_payload["dry_run"] is True
            assert build_payload["rows_used"] >= 3
            assert len(build_payload["operations"]) >= 5

            # Verify Milestone 2 tools return structured errors gracefully when app isn't running.
            shot_call = await session.call_tool("zelio_take_screenshot", {})
            assert not shot_call.is_error
            shot_payload = shot_call.structured_content or json.loads(shot_call.content[0].text)
            assert shot_payload["ok"] is False
            assert shot_payload["error"]["code"] == "application_not_running"

            invoke_call = await session.call_tool(
                "zelio_invoke_control", {"automation_id": "57600", "dry_run": True}
            )
            assert not invoke_call.is_error
            invoke_payload = invoke_call.structured_content or json.loads(
                invoke_call.content[0].text
            )
            assert invoke_payload["ok"] is False
            assert invoke_payload["error"]["code"] == "application_not_running"

            # 4. Verify resource read & prompt retrieval.
            config_read = await session.read_resource("zelio://config/status")
            config_json = json.loads(config_read.contents[0].text)
            assert config_json["workspace_dir"] == str(ws.resolve())

            prompt_res = await session.get_prompt("zelio_diagnostics_prompt", {})
            assert len(prompt_res.messages) >= 1
