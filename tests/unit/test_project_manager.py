"""Unit tests for read-only ProjectManager."""

from __future__ import annotations

from pathlib import Path

from zelio_mcp.config import ZelioMcpSettings
from zelio_mcp.projects.manager import ProjectManager


def test_list_projects_missing_workspace_reports_cleanly(tmp_path: Path) -> None:
    missing = tmp_path / "nonexistent_workspace"
    manager = ProjectManager(ZelioMcpSettings(workspace_dir=missing))

    result = manager.list_projects()
    assert result.ok is True
    assert result.exists is False
    assert result.total_files == 0
    assert result.warnings


def test_list_projects_discovers_known_and_unknown_files_without_modifying(tmp_path: Path) -> None:
    ws = tmp_path / "projects"
    sub = ws / "sub"
    sub.mkdir(parents=True)

    zm2 = ws / "motor_start.zm2"
    zm2.write_bytes(b"\x00\x01ZELIO_BINARY_STUB")
    ir = sub / "pump.json"
    ir.write_text('{"project_name": "pump"}', encoding="utf-8")
    notes = ws / "notes.txt"
    notes.write_text("read-only note", encoding="utf-8")

    manager = ProjectManager(ZelioMcpSettings(workspace_dir=ws))
    result = manager.list_projects()

    assert result.ok is True
    assert result.exists is True
    assert result.total_files == 3

    by_name = {f.name: f for f in result.files}
    assert by_name["motor_start.zm2"].is_known_zelio_format is True
    assert by_name["pump.json"].relative_path == "sub/pump.json"
    assert by_name["notes.txt"].is_known_zelio_format is False
    assert any(".txt" in w for w in result.warnings)
    # Confirm binary stub was not altered.
    assert zm2.read_bytes() == b"\x00\x01ZELIO_BINARY_STUB"


def test_list_projects_extension_filter_and_non_recursive(tmp_path: Path) -> None:
    ws = tmp_path / "projects"
    sub = ws / "nested"
    sub.mkdir(parents=True)
    (ws / "a.zm2").write_bytes(b"1")
    (sub / "b.zm2").write_bytes(b"2")
    (ws / "c.json").write_text("{}", encoding="utf-8")

    manager = ProjectManager(ZelioMcpSettings(workspace_dir=ws))

    filtered = manager.list_projects(extension_filter="zm2", recursive=True)
    assert [f.name for f in filtered.files] == ["a.zm2", "b.zm2"]

    top_only = manager.list_projects(extension_filter=".zm2", recursive=False)
    assert [f.name for f in top_only.files] == ["a.zm2"]


def test_list_projects_blocks_path_traversal(tmp_path: Path) -> None:
    ws = tmp_path / "projects"
    ws.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("secret", encoding="utf-8")

    manager = ProjectManager(ZelioMcpSettings(workspace_dir=ws))
    result = manager.list_projects(subdirectory="..")

    assert result.ok is False
    assert result.error is not None
    assert result.error.code == "project_access_error"


def test_get_project_info_ole2_json_missing_and_traversal(tmp_path: Path) -> None:
    ws = tmp_path / "projects"
    ws.mkdir()
    zm2 = ws / "line1.zm2"
    zm2.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1PAYLOAD")
    ir = ws / "conveyor.json"
    ir.write_text(
        '{"project_name": "conveyor", "controller": "SR2B121BD", '
        '"program": {"type": "ladder", "rungs": [{"id": 1}]}}',
        encoding="utf-8",
    )

    manager = ProjectManager(ZelioMcpSettings(workspace_dir=ws))

    zm2_info = manager.get_project_info("line1.zm2")
    assert zm2_info.ok is True
    assert zm2_info.exists is True
    assert zm2_info.format_category == "zelio_project"
    assert zm2_info.container_hint == "OLE2 Compound Binary"
    assert zm2_info.is_modifiable_by_mcp is False
    assert len(zm2_info.sha256 or "") == 64

    json_info = manager.get_project_info("conveyor.json")
    assert json_info.ok is True
    assert json_info.json_summary is not None
    assert json_info.json_summary["project_name"] == "conveyor"
    assert json_info.json_summary["rung_count"] == 1

    missing_info = manager.get_project_info("missing.zm2")
    assert missing_info.ok is False
    assert missing_info.error is not None
    assert missing_info.error.code == "project_not_found"

    escape_info = manager.get_project_info("../outside.zm2")
    assert escape_info.ok is False
    assert escape_info.error is not None
    assert escape_info.error.code == "project_access_error"


def test_create_backup_verifies_sha256_and_avoids_overwrite(tmp_path: Path) -> None:
    ws = tmp_path / "projects"
    sub = ws / "lineA"
    sub.mkdir(parents=True)
    src = sub / "pump.zm2"
    src.write_bytes(b"ORIGINAL_ZELIO_BYTES")

    manager = ProjectManager(ZelioMcpSettings(workspace_dir=ws))

    dry = manager.create_backup("lineA/pump.zm2", label="pre edit", dry_run=True)
    assert dry.ok is True
    assert dry.dry_run is True
    assert dry.backed_up is False
    assert dry.backup_path is not None
    assert not Path(dry.backup_path).exists()

    first = manager.create_backup("lineA/pump.zm2", label="pre edit")
    assert first.ok is True
    assert first.backed_up is True
    assert first.integrity_verified is True
    assert first.source_sha256 == first.backup_sha256
    assert first.backup_path is not None and Path(first.backup_path).is_file()

    # Second backup in same second must not overwrite the first backup.
    second = manager.create_backup("lineA/pump.zm2", label="pre edit")
    assert second.ok is True
    assert second.backup_path != first.backup_path
    assert Path(second.backup_path).is_file()

    # Backups are hidden from default list_projects unless include_backups=True.
    listed_default = manager.list_projects()
    assert [f.name for f in listed_default.files] == ["pump.zm2"]

    listed_with_backups = manager.list_projects(include_backups=True)
    assert len(listed_with_backups.files) == 3

    # Source file remains byte-for-byte untouched.
    assert src.read_bytes() == b"ORIGINAL_ZELIO_BYTES"

    # Path traversal blocked.
    escape = manager.create_backup("../secret.zm2")
    assert escape.ok is False
    assert escape.error is not None
    assert escape.error.code == "project_access_error"


def test_organize_projects_safety_backups_and_moves(tmp_path: Path) -> None:
    ws = tmp_path / "projects"
    ws.mkdir()
    (ws / "a.zm2").write_bytes(b"ZM2_A")
    (ws / "b.json").write_text("{}", encoding="utf-8")

    manager = ProjectManager(ZelioMcpSettings(workspace_dir=ws))

    # Blocks escaping workspace and moving into backup folder
    bad_target = manager.organize_projects(["a.zm2"], "../outside", dry_run=True)
    assert bad_target.ok is False and bad_target.error is not None
    assert bad_target.error.code == "project_access_error"

    bk_target = manager.organize_projects(["a.zm2"], ".zelio_backups", dry_run=True)
    assert bk_target.ok is False and bk_target.error is not None
    assert bk_target.error.code == "project_access_error"

    # Dry run previews without moving
    dry = manager.organize_projects(["a.zm2", "b.json"], "archive/2026", dry_run=True)
    assert dry.ok is True and dry.moved is False and len(dry.moves) == 2
    assert (ws / "a.zm2").is_file()

    # Confirmation required when dry_run=False, confirm=False
    blocked = manager.organize_projects(["a.zm2", "b.json"], "archive/2026", confirm=False)
    assert blocked.ok is False and blocked.confirmation_required is True
    assert (ws / "a.zm2").is_file()

    # Confirm=True creates SHA-256 backups and moves cleanly
    done = manager.organize_projects(["a.zm2", "b.json"], "archive/2026", confirm=True)
    assert done.ok is True and done.moved is True and done.moved_count == 2
    assert len(done.backup_paths) == 2
    assert not (ws / "a.zm2").exists()
    assert (ws / "archive" / "2026" / "a.zm2").read_bytes() == b"ZM2_A"
    assert (ws / "archive" / "2026" / "b.json").is_file()

    # Collision check blocks overwrite unless overwrite=True
    (ws / "a.zm2").write_bytes(b"ZM2_NEW")
    collision = manager.organize_projects(["a.zm2"], "archive/2026", confirm=True, overwrite=False)
    assert collision.ok is False and collision.confirmation_required is True
