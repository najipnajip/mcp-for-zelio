"""Central registry for Zelio MCP tools, resources, and prompts."""

from __future__ import annotations

import json
from dataclasses import dataclass

from mcp.server import MCPServer

from zelio_mcp import __version__
from zelio_mcp.adapters.zelio_soft.adapter import ZelioSoftAdapter
from zelio_mcp.config import ZelioMcpSettings
from zelio_mcp.desktop.protocols import DesktopBackend
from zelio_mcp.ladder.profiles import list_controller_profiles
from zelio_mcp.projects.manager import ProjectManager
from zelio_mcp.tools.app_tools import register_app_tools
from zelio_mcp.tools.ladder_tools import register_ladder_tools
from zelio_mcp.tools.project_tools import register_project_tools


@dataclass
class AppContainer:
    """Dependency container shared across registered MCP tools and resources."""

    settings: ZelioMcpSettings
    backend: DesktopBackend
    adapter: ZelioSoftAdapter
    project_manager: ProjectManager


def register_resources_and_prompts(
    server: MCPServer, container: AppContainer
) -> tuple[list[str], list[str]]:
    """Register initial read-only MCP resources and workflow prompts."""

    @server.resource(
        "zelio://config/status",
        name="zelio_config_status",
        title="MCP for Zelio Configuration Summary",
        description="Current non-sensitive configuration and resolved workspace/executable paths.",
        mime_type="application/json",
    )
    def get_config_status() -> str:
        payload = {
            "server_version": __version__,
            "configured_app_path": container.settings.configured_app_path_str(),
            "workspace_dir": str(container.project_manager.workspace_root),
            "screenshot_dir": str(container.settings.screenshot_dir.expanduser().resolve()),
            "log_level": container.settings.log_level,
            "launch_timeout_seconds": container.settings.launch_timeout_seconds,
            "ui_inspect_max_depth": container.settings.ui_inspect_max_depth,
            "ui_inspect_max_elements": container.settings.ui_inspect_max_elements,
        }
        return json.dumps(payload, indent=2)

    @server.resource(
        "zelio://safety/policy",
        name="zelio_safety_policy",
        title="MCP for Zelio Safety Policy",
        description="Operational boundaries and hardware/file safety rules for MCP for Zelio.",
        mime_type="text/markdown",
    )
    def get_safety_policy() -> str:
        return (
            "# MCP for Zelio Safety Policy (Milestone 1)\n\n"
            "- Software-only development mode; no physical PLC communication.\n"
            "- No arbitrary shell command execution tool is exposed.\n"
            "- Proprietary Zelio Soft 2 project files (.zm2, .z2b) are treated read-only.\n"
            "- Independent simulation and generated logic require human engineering review.\n"
        )

    @server.resource(
        "zelio://ladder/profiles",
        name="zelio_ladder_profiles",
        title="Supported Ladder Controller Profiles",
        description=(
            "Available controller profiles, address ranges, and supported instruction sets."
        ),
        mime_type="application/json",
    )
    def get_ladder_profiles() -> str:
        profiles_data = [
            {
                "profile_id": p.profile_id,
                "display_name": p.display_name,
                "description": p.description,
                "supported_elements": sorted(p.supported_elements),
                "supported_timer_modes": sorted(p.supported_timer_modes),
                "supported_counter_modes": sorted(p.supported_counter_modes),
                "address_ranges": {
                    prefix: f"{rng.prefix}{rng.min_index}..{rng.prefix}{rng.max_index}"
                    for prefix, rng in sorted(p.address_ranges.items())
                },
                "max_rungs": p.max_rungs,
            }
            for p in list_controller_profiles()
        ]
        return json.dumps(profiles_data, indent=2)

    @server.prompt(
        name="zelio_diagnostics_prompt",
        title="Zelio Soft 2 Environment Diagnostics",
        description=(
            "Guided prompt to inspect Zelio Soft 2 installation, UI accessibility, "
            "and workspace projects."
        ),
    )
    def zelio_diagnostics_prompt() -> str:
        return (
            "Please check the local Zelio Soft 2 environment using the Milestone 1 MCP tools:\n"
            "1. Call `zelio_get_status` and `zelio_get_version` to confirm installation "
            "and running state.\n"
            "2. Call `zelio_list_projects` to inspect files in the configured project workspace.\n"
            "3. If Zelio Soft 2 is running, call `zelio_inspect_ui` to report accessible UI "
            "controls and note any controls that are not exposed by Windows UI Automation.\n"
            "Summarize all findings clearly without modifying any project files."
        )

    return (
        ["zelio://config/status", "zelio://safety/policy", "zelio://ladder/profiles"],
        ["zelio_diagnostics_prompt"],
    )


def register_all(server: MCPServer, container: AppContainer) -> dict[str, list[str]]:
    """Register all Zelio MCP tools, resources, and prompts."""
    tools: list[str] = []
    tools.extend(register_app_tools(server, container.adapter))
    tools.extend(register_project_tools(server, container.project_manager))
    tools.extend(register_ladder_tools(server, container.settings))
    resources, prompts = register_resources_and_prompts(server, container)
    return {
        "tools": tools,
        "resources": resources,
        "prompts": prompts,
    }
