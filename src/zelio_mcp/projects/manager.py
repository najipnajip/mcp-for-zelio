"""Project discovery, read-only metadata inspection, and safe backup manager."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from zelio_mcp.config import ZelioMcpSettings
from zelio_mcp.core.exceptions import ProjectAccessError
from zelio_mcp.core.models import (
    CreateBackupResult,
    ListProjectsResult,
    OrganizeProjectsResult,
    PlannedProjectMove,
    ProjectFileEntry,
    ProjectInfoResult,
    ToolErrorDetail,
)

logger = logging.getLogger("zelio_mcp.projects.manager")

KNOWN_ZELIO_EXTENSIONS: dict[str, str] = {
    ".zm2": "Zelio Soft 2 ladder/FBD project file (proprietary format; read-only).",
    ".z2b": "Zelio Soft 2 backup/archive file (proprietary format; read-only).",
    ".az2": "Zelio Soft 2 modem phonebook file (proprietary format; read-only).",
    ".json": "JSON file (may hold MCP for Zelio ladder IR or metadata).",
}

_FORMAT_CATEGORIES: dict[str, str] = {
    ".zm2": "zelio_project",
    ".z2b": "zelio_backup",
    ".az2": "zelio_phonebook",
    ".json": "json_document",
}

_SAFE_LABEL_RE = re.compile(r"[^A-Za-z0-9._-]+")


class ProjectManager:
    """Safely lists, inspects metadata, and backs up files inside the workspace."""

    def __init__(self, settings: ZelioMcpSettings) -> None:
        self._settings = settings

    @property
    def workspace_root(self) -> Path:
        return self._settings.workspace_dir.expanduser().resolve()

    @property
    def backup_root(self) -> Path:
        return self._settings.resolve_backup_dir()

    def _resolve_target_dir(self, subdirectory: str | None = None) -> Path:
        root = self.workspace_root
        if not subdirectory:
            return root
        candidate = (root / subdirectory).resolve()
        if not candidate.is_relative_to(root):
            raise ProjectAccessError(
                "Requested subdirectory escapes the configured project workspace.",
                details={"workspace_dir": str(root), "subdirectory": subdirectory},
            )
        return candidate

    def _resolve_project_file(self, relative_path: str) -> Path:
        if not relative_path or not relative_path.strip():
            raise ProjectAccessError("A non-empty relative file path is required.")
        root = self.workspace_root
        candidate = (root / relative_path).resolve()
        if not candidate.is_relative_to(root):
            raise ProjectAccessError(
                "Requested file path escapes the configured project workspace.",
                details={"workspace_dir": str(root), "relative_path": relative_path},
            )
        return candidate

    @staticmethod
    def _compute_sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(65536), b""):
                digest.update(chunk)
        return digest.hexdigest()

    @staticmethod
    def _inspect_header_and_json(
        path: Path, ext: str
    ) -> tuple[str, dict[str, Any] | None, list[str]]:
        limitations: list[str] = []
        with path.open("rb") as handle:
            header = handle.read(8)

        if header.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
            container_hint = "OLE2 Compound Binary"
        elif header.startswith(b"PK\x03\x04"):
            container_hint = "ZIP Archive"
        elif ext == ".json":
            container_hint = "UTF-8 JSON Text"
        else:
            container_hint = "Binary / Unspecified Format"

        json_summary: dict[str, Any] | None = None
        if ext == ".json":
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    program = data.get("program")
                    rungs = program.get("rungs") if isinstance(program, dict) else None
                    json_summary = {
                        "top_level_keys": sorted(data.keys()),
                        "project_name": data.get("project_name"),
                        "controller": data.get("controller"),
                        "program_type": (
                            program.get("type") if isinstance(program, dict) else None
                        ),
                        "rung_count": len(rungs) if isinstance(rungs, list) else None,
                    }
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                limitations.append(f"JSON file could not be parsed: {exc}")
        elif ext in {".zm2", ".z2b", ".az2"}:
            limitations.append(
                f"'{ext}' is a proprietary Schneider Electric binary format; "
                "internal PLC program contents are not parsed or modified by MCP for Zelio."
            )
        else:
            limitations.append(
                "Unrecognized file extension; treated as read-only opaque file."
            )

        return container_hint, json_summary, limitations

    def list_projects(
        self,
        *,
        subdirectory: str | None = None,
        recursive: bool = True,
        extension_filter: str | None = None,
        max_files: int = 200,
        include_backups: bool = False,
    ) -> ListProjectsResult:
        """List files in the configured project workspace without modifying them."""
        try:
            target_dir = self._resolve_target_dir(subdirectory)
        except ProjectAccessError as exc:
            return ListProjectsResult(
                ok=False,
                workspace_dir=str(self.workspace_root),
                exists=self.workspace_root.exists(),
                message=exc.message,
                error=ToolErrorDetail(code=exc.code, message=exc.message, details=exc.details),
            )

        if not target_dir.exists():
            return ListProjectsResult(
                ok=True,
                workspace_dir=str(target_dir),
                exists=False,
                total_files=0,
                files=[],
                warnings=[
                    (
                        "Configured workspace directory does not exist yet. "
                        "Set ZELIO_MCP_WORKSPACE_DIR or create the folder to store project files."
                    )
                ],
                message=f"Workspace directory '{target_dir}' does not exist.",
            )

        if not target_dir.is_dir():
            return ListProjectsResult(
                ok=False,
                workspace_dir=str(target_dir),
                exists=True,
                message=f"Configured workspace path '{target_dir}' is not a directory.",
                error=ToolErrorDetail(
                    code="project_access_error",
                    message="Workspace path is not a directory.",
                ),
            )

        norm_ext: str | None = None
        if extension_filter:
            norm_ext = (
                extension_filter.lower()
                if extension_filter.startswith(".")
                else f".{extension_filter.lower()}"
            )

        clamped_max = max(1, min(max_files, 1000))
        iterator = target_dir.rglob("*") if recursive else target_dir.iterdir()
        entries: list[ProjectFileEntry] = []
        warnings: list[str] = []
        unknown_extensions: set[str] = set()
        backup_dir = self.backup_root

        for path in sorted(iterator, key=lambda p: p.as_posix().lower()):
            if not path.is_file():
                continue
            if not include_backups and path.resolve().is_relative_to(backup_dir):
                continue

            ext = path.suffix.lower()
            if norm_ext and ext != norm_ext:
                continue

            if len(entries) >= clamped_max:
                warnings.append(f"File listing truncated at max_files={clamped_max}.")
                break

            try:
                stat = path.stat()
                rel = path.relative_to(self.workspace_root).as_posix()
            except OSError as exc:
                warnings.append(f"Skipped '{path.name}': {exc}")
                continue

            known_note = KNOWN_ZELIO_EXTENSIONS.get(ext)
            is_known = known_note is not None
            if not is_known and ext:
                unknown_extensions.add(ext)

            entries.append(
                ProjectFileEntry(
                    name=path.name,
                    relative_path=rel,
                    extension=ext,
                    size_bytes=stat.st_size,
                    modified_at=datetime.fromtimestamp(stat.st_mtime, tz=UTC),
                    is_known_zelio_format=is_known,
                    format_note=known_note
                    or "Unrecognized or generic file format (left untouched).",
                )
            )

        if unknown_extensions:
            warnings.append(
                "Detected non-Zelio or unrecognized extensions (reported read-only): "
                + ", ".join(sorted(unknown_extensions))
            )

        return ListProjectsResult(
            ok=True,
            workspace_dir=str(target_dir),
            exists=True,
            total_files=len(entries),
            files=entries,
            warnings=warnings,
            message=f"Found {len(entries)} file(s) in '{target_dir}'.",
        )

    def get_project_info(self, relative_path: str) -> ProjectInfoResult:
        """Read metadata, SHA-256 checksum, and format limitations for a workspace file."""
        try:
            target = self._resolve_project_file(relative_path)
        except ProjectAccessError as exc:
            return ProjectInfoResult(
                ok=False,
                relative_path=relative_path,
                exists=False,
                message=exc.message,
                error=ToolErrorDetail(code=exc.code, message=exc.message, details=exc.details),
            )

        if not target.exists():
            return ProjectInfoResult(
                ok=False,
                relative_path=relative_path,
                absolute_path=str(target),
                exists=False,
                message=f"Project file '{relative_path}' was not found in workspace.",
                error=ToolErrorDetail(
                    code="project_not_found",
                    message=f"File does not exist: {relative_path}",
                ),
            )

        if not target.is_file():
            return ProjectInfoResult(
                ok=False,
                relative_path=relative_path,
                absolute_path=str(target),
                exists=True,
                message=f"Path '{relative_path}' is not a regular file.",
                error=ToolErrorDetail(
                    code="project_access_error",
                    message="Target path is not a file.",
                ),
            )

        stat = target.stat()
        ext = target.suffix.lower()
        sha256 = self._compute_sha256(target)
        container_hint, json_summary, limitations = self._inspect_header_and_json(target, ext)
        format_category = _FORMAT_CATEGORIES.get(ext, "unknown")
        rel_clean = target.relative_to(self.workspace_root).as_posix()

        return ProjectInfoResult(
            ok=True,
            relative_path=rel_clean,
            absolute_path=str(target),
            exists=True,
            extension=ext,
            size_bytes=stat.st_size,
            created_at=datetime.fromtimestamp(stat.st_ctime, tz=UTC),
            modified_at=datetime.fromtimestamp(stat.st_mtime, tz=UTC),
            sha256=sha256,
            format_category=format_category,
            is_modifiable_by_mcp=False,
            container_hint=container_hint,
            json_summary=json_summary,
            limitations=limitations,
            message=f"Read metadata for '{rel_clean}' ({stat.st_size} bytes, {format_category}).",
        )

    def create_backup(
        self,
        relative_path: str,
        *,
        label: str | None = None,
        dry_run: bool = False,
    ) -> CreateBackupResult:
        """Create a timestamped backup copy in backup_dir and verify SHA-256 integrity."""
        try:
            source = self._resolve_project_file(relative_path)
        except ProjectAccessError as exc:
            return CreateBackupResult(
                ok=False,
                backed_up=False,
                dry_run=dry_run,
                source_path=relative_path,
                message=exc.message,
                error=ToolErrorDetail(code=exc.code, message=exc.message, details=exc.details),
            )

        if not source.is_file():
            return CreateBackupResult(
                ok=False,
                backed_up=False,
                dry_run=dry_run,
                source_path=str(source),
                message=f"Cannot back up missing or non-file target '{relative_path}'.",
                error=ToolErrorDetail(
                    code="project_not_found",
                    message=f"File does not exist: {relative_path}",
                ),
            )

        source_hash = self._compute_sha256(source)
        size_bytes = source.stat().st_size

        stamp = datetime.now(tz=UTC).strftime("%Y%m%d_%H%M%S")
        suffix_label = ""
        if label:
            sanitized = _SAFE_LABEL_RE.sub("_", label.strip()).strip("._-")
            if sanitized:
                suffix_label = f"_{sanitized}"

        backup_root = self.backup_root
        rel_parent = source.relative_to(self.workspace_root).parent
        target_dir = (backup_root / rel_parent).resolve()
        if not target_dir.is_relative_to(backup_root):
            return CreateBackupResult(
                ok=False,
                backed_up=False,
                dry_run=dry_run,
                source_path=str(source),
                message="Resolved backup destination escapes backup directory.",
                error=ToolErrorDetail(code="project_access_error", message="Invalid backup path."),
            )

        base_name = f"{source.stem}_{stamp}{suffix_label}{source.suffix}"
        dest = target_dir / base_name
        counter = 1
        while dest.exists():
            dest = target_dir / f"{source.stem}_{stamp}{suffix_label}_{counter}{source.suffix}"
            counter += 1

        if dry_run:
            return CreateBackupResult(
                ok=True,
                backed_up=False,
                dry_run=True,
                source_path=str(source),
                backup_path=str(dest),
                size_bytes=size_bytes,
                source_sha256=source_hash,
                integrity_verified=False,
                message=f"Dry run: would create verified backup at '{dest}'.",
            )

        target_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, dest)
        backup_hash = self._compute_sha256(dest)
        verified = backup_hash == source_hash

        return CreateBackupResult(
            ok=verified,
            backed_up=True,
            dry_run=False,
            source_path=str(source),
            backup_path=str(dest),
            size_bytes=dest.stat().st_size,
            source_sha256=source_hash,
            backup_sha256=backup_hash,
            integrity_verified=verified,
            message=(
                f"Created verified backup at '{dest}' (SHA-256 matched)."
                if verified
                else f"Backup created at '{dest}' but SHA-256 verification failed!"
            ),
            error=(
                None
                if verified
                else ToolErrorDetail(
                    code="integrity_check_failed",
                    message="Backup SHA-256 mismatch against source file.",
                )
            ),
        )

    def organize_projects(
        self,
        relative_paths: list[str],
        target_subdirectory: str,
        *,
        dry_run: bool = False,
        confirm: bool = False,
        overwrite: bool = False,
        create_backups: bool = True,
    ) -> OrganizeProjectsResult:
        """Organize workspace files into a subdirectory with dry_run, confirm, and backups."""
        target_clean = target_subdirectory.strip()
        if not target_clean:
            return OrganizeProjectsResult(
                ok=False,
                dry_run=dry_run,
                target_subdirectory=target_subdirectory,
                message="A non-empty target_subdirectory is required.",
                error=ToolErrorDetail(
                    code="project_access_error",
                    message="target_subdirectory cannot be empty.",
                ),
            )

        if not relative_paths:
            return OrganizeProjectsResult(
                ok=False,
                dry_run=dry_run,
                target_subdirectory=target_clean,
                message="Provide at least one relative file path to organize.",
                error=ToolErrorDetail(
                    code="invalid_input",
                    message="relative_paths list cannot be empty.",
                ),
            )

        try:
            target_dir = self._resolve_target_dir(target_clean)
        except ProjectAccessError as exc:
            return OrganizeProjectsResult(
                ok=False,
                dry_run=dry_run,
                target_subdirectory=target_clean,
                message=exc.message,
                error=ToolErrorDetail(code=exc.code, message=exc.message, details=exc.details),
            )

        backup_root = self.backup_root
        if target_dir == self.workspace_root or target_dir.is_relative_to(backup_root):
            return OrganizeProjectsResult(
                ok=False,
                dry_run=dry_run,
                target_subdirectory=target_clean,
                message="target_subdirectory must be a non-backup subfolder inside the workspace.",
                error=ToolErrorDetail(
                    code="project_access_error",
                    message="Invalid destination folder inside workspace.",
                ),
            )

        planned: list[tuple[Path, Path, PlannedProjectMove]] = []
        seen_dests: set[Path] = set()
        warnings: list[str] = []

        for raw_rel in relative_paths:
            try:
                src = self._resolve_project_file(raw_rel)
            except ProjectAccessError as exc:
                return OrganizeProjectsResult(
                    ok=False,
                    dry_run=dry_run,
                    target_subdirectory=target_clean,
                    message=exc.message,
                    error=ToolErrorDetail(code=exc.code, message=exc.message, details=exc.details),
                )

            if src.is_relative_to(backup_root):
                return OrganizeProjectsResult(
                    ok=False,
                    dry_run=dry_run,
                    target_subdirectory=target_clean,
                    message=f"Refusing to move file from backup directory: '{raw_rel}'.",
                    error=ToolErrorDetail(
                        code="project_access_error",
                        message="Backup directory files cannot be reorganized.",
                    ),
                )

            if not src.is_file():
                return OrganizeProjectsResult(
                    ok=False,
                    dry_run=dry_run,
                    target_subdirectory=target_clean,
                    message=f"Cannot organize missing or non-file target '{raw_rel}'.",
                    error=ToolErrorDetail(
                        code="project_not_found",
                        message=f"File does not exist: {raw_rel}",
                    ),
                )

            dest = (target_dir / src.name).resolve()
            if not dest.is_relative_to(self.workspace_root):
                return OrganizeProjectsResult(
                    ok=False,
                    dry_run=dry_run,
                    target_subdirectory=target_clean,
                    message="Resolved destination escapes workspace root.",
                    error=ToolErrorDetail(
                        code="project_access_error",
                        message="Destination must remain inside workspace.",
                    ),
                )
            if dest in seen_dests:
                return OrganizeProjectsResult(
                    ok=False,
                    dry_run=dry_run,
                    target_subdirectory=target_clean,
                    message=f"Filename collision in batch for '{src.name}'.",
                    error=ToolErrorDetail(
                        code="invalid_input",
                        message=f"Multiple sources share filename '{src.name}'.",
                    ),
                )
            seen_dests.add(dest)

            already_there = dest == src.resolve()
            if dest.exists() and not already_there and not overwrite:
                return OrganizeProjectsResult(
                    ok=False,
                    dry_run=dry_run,
                    confirmation_required=True,
                    target_subdirectory=target_clean,
                    message=(
                        f"Destination '{dest.relative_to(self.workspace_root).as_posix()}' "
                        "already exists. Pass overwrite=True with confirm=True to replace."
                    ),
                    error=ToolErrorDetail(
                        code="confirmation_required",
                        message="Existing destination file requires overwrite=True.",
                    ),
                )

            src_rel = src.relative_to(self.workspace_root).as_posix()
            dst_rel = dest.relative_to(self.workspace_root).as_posix()
            if already_there:
                warnings.append(f"Skipped '{src_rel}' (already inside '{target_clean}').")
            planned.append(
                (
                    src,
                    dest,
                    PlannedProjectMove(
                        source_relative_path=src_rel,
                        destination_relative_path=dst_rel,
                        size_bytes=src.stat().st_size,
                        sha256=self._compute_sha256(src),
                        already_in_target=already_there,
                    ),
                )
            )

        planned_models = [item[2] for item in planned]
        if dry_run:
            return OrganizeProjectsResult(
                ok=True,
                moved=False,
                dry_run=True,
                target_subdirectory=target_clean,
                moved_count=0,
                moves=planned_models,
                warnings=warnings,
                message=(
                    f"Dry run: validated {len(planned_models)} file move(s) "
                    f"into '{target_clean}'."
                ),
            )

        if not confirm:
            return OrganizeProjectsResult(
                ok=False,
                moved=False,
                dry_run=False,
                confirmation_required=True,
                target_subdirectory=target_clean,
                moves=planned_models,
                warnings=warnings,
                message=(
                    f"Refused to move {len(planned_models)} file(s) into '{target_clean}' "
                    "without confirm=True."
                ),
                error=ToolErrorDetail(
                    code="confirmation_required",
                    message="Re-run with confirm=True to move workspace files.",
                ),
            )

        backup_paths: list[str] = []
        target_dir.mkdir(parents=True, exist_ok=True)
        for _src, dest, move_info in planned:
            if move_info.already_in_target:
                continue
            if create_backups:
                bk = self.create_backup(
                    move_info.source_relative_path,
                    label="pre_organize",
                    dry_run=False,
                )
                if not bk.ok or not bk.backup_path:
                    return OrganizeProjectsResult(
                        ok=False,
                        moved=False,
                        target_subdirectory=target_clean,
                        moves=planned_models,
                        backup_paths=backup_paths,
                        warnings=warnings,
                        message=(
                            f"Aborted before moving '{move_info.source_relative_path}': "
                            f"{bk.message}"
                        ),
                        error=bk.error,
                    )
                move_info.backup_path = bk.backup_path
                backup_paths.append(bk.backup_path)
            if dest.exists() and overwrite:
                dest_rel = dest.relative_to(self.workspace_root).as_posix()
                if create_backups:
                    bk_dst = self.create_backup(dest_rel, label="pre_organize_dest", dry_run=False)
                    if bk_dst.ok and bk_dst.backup_path:
                        backup_paths.append(bk_dst.backup_path)
                dest.unlink()

        moved_count = 0
        for src, dest, move_info in planned:
            if move_info.already_in_target:
                continue
            shutil.move(str(src), str(dest))
            moved_count += 1

        return OrganizeProjectsResult(
            ok=True,
            moved=moved_count > 0,
            dry_run=False,
            target_subdirectory=target_clean,
            moved_count=moved_count,
            moves=planned_models,
            backup_paths=backup_paths,
            warnings=warnings,
            message=f"Organized {moved_count} file(s) into '{target_clean}'.",
        )
