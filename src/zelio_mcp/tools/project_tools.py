"""Read-only project inspection and backup MCP tools."""

from __future__ import annotations

import logging
from typing import Annotated

from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from zelio_mcp.core.models import (
    CreateBackupResult,
    ListProjectsResult,
    OrganizeProjectsResult,
    ProjectInfoResult,
    ToolErrorDetail,
)
from zelio_mcp.projects.manager import ProjectManager

logger = logging.getLogger("zelio_mcp.tools.projects")


def register_project_tools(server: MCPServer, project_manager: ProjectManager) -> list[str]:
    """Register project workspace tools on the MCP server."""

    @server.tool(
        name="zelio_list_projects",
        title="List Zelio Workspace Projects",
        description=(
            "List files and read-only metadata inside the configured Zelio project workspace. "
            "Never modifies proprietary Zelio Soft 2 project files and blocks path traversal."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    def zelio_list_projects(
        subdirectory: Annotated[
            str | None,
            Field(description="Optional relative subdirectory inside the configured workspace."),
        ] = None,
        recursive: Annotated[
            bool,
            Field(description="Whether to traverse subdirectories recursively."),
        ] = True,
        extension_filter: Annotated[
            str | None,
            Field(description="Optional file extension filter such as '.zm2' or 'zm2'."),
        ] = None,
        max_files: Annotated[
            int,
            Field(ge=1, le=1000, description="Maximum number of file entries to return (1-1000)."),
        ] = 200,
        include_backups: Annotated[
            bool,
            Field(description="Include files inside the .zelio_backups directory."),
        ] = False,
    ) -> ListProjectsResult:
        try:
            return project_manager.list_projects(
                subdirectory=subdirectory,
                recursive=recursive,
                extension_filter=extension_filter,
                max_files=max_files,
                include_backups=include_backups,
            )
        except Exception as exc:
            logger.exception("zelio_list_projects failed")
            return ListProjectsResult(
                ok=False,
                workspace_dir=str(project_manager.workspace_root),
                exists=False,
                message=f"Failed to list project files: {exc}",
                error=ToolErrorDetail(code="list_projects_failed", message=str(exc)),
            )

    @server.tool(
        name="zelio_get_project_info",
        title="Get Zelio Project Metadata",
        description=(
            "Inspect read-only metadata, SHA-256 checksum, container signature, and format "
            "limitations for a file inside the configured workspace without modifying it."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    def zelio_get_project_info(
        relative_path: Annotated[
            str,
            Field(description="Relative file path inside the configured workspace."),
        ],
    ) -> ProjectInfoResult:
        try:
            return project_manager.get_project_info(relative_path)
        except Exception as exc:
            logger.exception("zelio_get_project_info failed")
            return ProjectInfoResult(
                ok=False,
                relative_path=relative_path,
                exists=False,
                message=f"Failed to inspect project metadata: {exc}",
                error=ToolErrorDetail(code="project_info_failed", message=str(exc)),
            )

    @server.tool(
        name="zelio_create_backup",
        title="Create Verified Project Backup",
        description=(
            "Create a non-destructive timestamped backup copy of a workspace file inside the "
            "configured backup directory and verify SHA-256 integrity."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    def zelio_create_backup(
        relative_path: Annotated[
            str,
            Field(description="Relative path of the workspace file to back up."),
        ],
        label: Annotated[
            str | None,
            Field(description="Optional short descriptive label appended to backup filename."),
        ] = None,
        dry_run: Annotated[
            bool,
            Field(description="If true, compute source SHA-256 and target path without copying."),
        ] = False,
    ) -> CreateBackupResult:
        try:
            return project_manager.create_backup(
                relative_path,
                label=label,
                dry_run=dry_run,
            )
        except Exception as exc:
            logger.exception("zelio_create_backup failed")
            return CreateBackupResult(
                ok=False,
                backed_up=False,
                dry_run=dry_run,
                source_path=relative_path,
                message=f"Failed to create project backup: {exc}",
                error=ToolErrorDetail(code="backup_failed", message=str(exc)),
            )

    @server.tool(
        name="zelio_organize_projects",
        title="Organize Workspace Project Files",
        description=(
            "Move workspace files (.zm2/.json/etc.) into a structured workspace subfolder "
            "with dry_run preview, required confirm=True, and automatic SHA-256 pre-move backups."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    def zelio_organize_projects(
        relative_paths: Annotated[
            list[str],
            Field(description="List of relative file paths inside the configured workspace."),
        ],
        target_subdirectory: Annotated[
            str,
            Field(description="Target relative subfolder inside workspace (e.g. 'archive')."),
        ],
        dry_run: Annotated[
            bool,
            Field(description="Preview move plan and SHA-256 hashes without modifying files."),
        ] = False,
        confirm: Annotated[
            bool,
            Field(description="Explicit confirmation required to move workspace files."),
        ] = False,
        overwrite: Annotated[
            bool,
            Field(description="Replace destination files if they already exist (with backup)."),
        ] = False,
        create_backups: Annotated[
            bool,
            Field(description="Create verified backups before moving files (default True)."),
        ] = True,
    ) -> OrganizeProjectsResult:
        try:
            return project_manager.organize_projects(
                relative_paths=relative_paths,
                target_subdirectory=target_subdirectory,
                dry_run=dry_run,
                confirm=confirm,
                overwrite=overwrite,
                create_backups=create_backups,
            )
        except Exception as exc:
            logger.exception("zelio_organize_projects failed")
            return OrganizeProjectsResult(
                ok=False,
                moved=False,
                dry_run=dry_run,
                target_subdirectory=target_subdirectory,
                message=f"Failed to organize project files: {exc}",
                error=ToolErrorDetail(code="organize_failed", message=str(exc)),
            )

    return [
        "zelio_list_projects",
        "zelio_get_project_info",
        "zelio_create_backup",
        "zelio_organize_projects",
    ]
