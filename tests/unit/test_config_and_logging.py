"""Unit tests for configuration loading and stderr-only logging."""

from __future__ import annotations

from pathlib import Path

from zelio_mcp.config import ZelioMcpSettings
from zelio_mcp.core.logging import configure_logging


def test_settings_resolve_explicit_app_path(tmp_path: Path) -> None:
    exe = tmp_path / "ZelioSoft2 V5.4.2" / "Zelio2.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"stub")

    settings = ZelioMcpSettings(app_path=exe, workspace_dir=tmp_path)
    assert settings.resolve_app_path() == exe
    assert settings.configured_app_path_str() == str(exe)


def test_settings_missing_explicit_path_returns_none(tmp_path: Path) -> None:
    missing = tmp_path / "missing.exe"
    settings = ZelioMcpSettings(app_path=missing, workspace_dir=tmp_path)
    assert settings.resolve_app_path() is None
    assert settings.configured_app_path_str() == str(missing)


def test_configure_logging_writes_to_stderr_and_file_never_stdout(
    tmp_path: Path, capsys
) -> None:
    log_path = tmp_path / "logs" / "zelio.log"
    logger = configure_logging(level="DEBUG", log_file=log_path)
    logger.info("hello-stderr-test")

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "hello-stderr-test" in captured.err
    assert log_path.is_file()
    assert "hello-stderr-test" in log_path.read_text(encoding="utf-8")
