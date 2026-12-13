"""MCP STDIO server entrypoint for MCP for Zelio."""

from __future__ import annotations

import logging

from mcp.server import MCPServer

from zelio_mcp import __version__
from zelio_mcp.adapters.zelio_soft.adapter import ZelioSoftAdapter
from zelio_mcp.config import ZelioMcpSettings
from zelio_mcp.core.logging import configure_logging
from zelio_mcp.desktop.protocols import DesktopBackend
from zelio_mcp.desktop.win32_backend import WindowsDesktopBackend
from zelio_mcp.projects.manager import ProjectManager
from zelio_mcp.tools.registry import AppContainer, register_all

logger = logging.getLogger("zelio_mcp.server")

SERVER_INSTRUCTIONS = (
    "MCP for Zelio provides read-only desktop inspection, safe application launching, "
    "and workspace project listing for Schneider Electric Zelio Soft 2. "
    "It is an independent open-source assistant and is not affiliated with Schneider Electric. "
    "Do not attempt to modify proprietary project files or connect to physical PLC hardware."
)


def create_server(
    settings: ZelioMcpSettings | None = None,
    backend: DesktopBackend | None = None,
) -> tuple[MCPServer, AppContainer]:
    """Create and configure an MCP for Zelio server instance with registered capabilities."""
    resolved_settings = settings or ZelioMcpSettings()
    resolved_backend = backend or WindowsDesktopBackend()
    adapter = ZelioSoftAdapter(resolved_settings, resolved_backend)
    project_manager = ProjectManager(resolved_settings)

    container = AppContainer(
        settings=resolved_settings,
        backend=resolved_backend,
        adapter=adapter,
        project_manager=project_manager,
    )

    server = MCPServer(
        name="mcp-for-zelio",
        title="MCP for Zelio",
        description="Independent MCP server for Schneider Electric Zelio Soft 2 workflows.",
        instructions=SERVER_INSTRUCTIONS,
        version=__version__,
        log_level=resolved_settings.log_level,
    )
    registered = register_all(server, container)
    logger.info(
        "Initialized mcp-for-zelio v%s (tools=%d, resources=%d, prompts=%d)",
        __version__,
        len(registered["tools"]),
        len(registered["resources"]),
        len(registered["prompts"]),
    )
    return server, container


def main() -> None:
    """Start the MCP for Zelio server over STDIO transport."""
    settings = ZelioMcpSettings()
    configure_logging(level=settings.log_level, log_file=settings.log_file)
    server, _ = create_server(settings=settings)
    logger.info("Starting MCP for Zelio STDIO transport")
    try:
        server.run(transport="stdio")
    except KeyboardInterrupt:
        logger.info("MCP for Zelio server stopped by keyboard interrupt")
    except Exception:
        logger.exception("MCP for Zelio server terminated with an unexpected error")
        raise


if __name__ == "__main__":
    main()
