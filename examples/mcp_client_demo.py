"""End-to-end MCP STDIO client demo talking to the real mcp-for-zelio server."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client


async def run_demo() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    server_params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "zelio_mcp"],
        cwd=repo_root,
    )

    async with (
        stdio_client(server_params) as (read_stream, write_stream),
        ClientSession(read_stream, write_stream) as session,
    ):
        init = await session.initialize()
        print(f"Connected to {init.server_info.name} v{init.server_info.version}")

        tools = await session.list_tools()
        print("Discovered tools:", ", ".join(t.name for t in tools.tools))

        status = await session.call_tool("zelio_get_status", {})
        status_data = status.structured_content or json.loads(status.content[0].text)
        print("Zelio status:", status_data["message"])

        gen = await session.call_tool(
            "ladder_generate",
            {
                "requirements": "Count batch of 3 parts with counter and reset",
                "project_name": "batch_demo",
                "controller": "zelio_sr2_12io",
            },
        )
        gen_data = gen.structured_content or json.loads(gen.content[0].text)
        ir = gen_data["ir"]

        sim = await session.call_tool(
            "ladder_simulate",
            {
                "ir": ir,
                "steps": [
                    {"inputs": {"I1": True, "I2": False}, "dt_ms": 50},
                    {"inputs": {"I1": False, "I2": False}, "dt_ms": 50},
                    {"inputs": {"I1": True, "I2": False}, "dt_ms": 50},
                    {"inputs": {"I1": False, "I2": False}, "dt_ms": 50},
                    {"inputs": {"I1": True, "I2": False}, "dt_ms": 50},
                ],
            },
        )
        sim_data = sim.structured_content or json.loads(sim.content[0].text)
        print("Simulation final_outputs:", sim_data["final_outputs"])
        print("Simulation final_counters:", sim_data["final_counters"])


if __name__ == "__main__":
    asyncio.run(run_demo())
