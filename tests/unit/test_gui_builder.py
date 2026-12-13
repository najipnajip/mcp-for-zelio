"""Unit tests for GUI Ladder compiler, palette coordinates, and build_ir_in_gui."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from tests.fixtures.mock_backend import MockDesktopBackend

from zelio_mcp.adapters.zelio_soft.adapter import ZelioSoftAdapter
from zelio_mcp.adapters.zelio_soft.gui_builder import (
    _palette_coords,
    build_ir_in_gui,
    compile_ir_to_grid_plan,
)
from zelio_mcp.config import ZelioMcpSettings
from zelio_mcp.ladder.generator import generate_ladder_ir
from zelio_mcp.ladder.ir import (
    LadderProgramBody,
    LadderProjectIR,
    LadderRung,
    NormallyOpenContact,
    OutputCoil,
)


@dataclass
class MockGuiDriver:
    """In-memory GuiLadderDriver for testing build_ir_in_gui offline."""

    consistency_ok: bool = True
    consistency_issues: list[str] = field(default_factory=list)
    opened_module: str | None = None
    drags: list[tuple[str, int, str, int, int]] = field(default_factory=list)
    nc_toggles: list[tuple[int, int]] = field(default_factory=list)
    clicks: list[tuple[int, int]] = field(default_factory=list)
    configured_timers: list[tuple[int, int, str, int]] = field(default_factory=list)
    configured_counters: list[tuple[int, int, str, int]] = field(default_factory=list)
    comments: list[tuple[int, int, str]] = field(default_factory=list)
    scrolls: list[int] = field(default_factory=list)
    saved_paths: list[Path] = field(default_factory=list)

    def open_editor_for_module(self, module_reference: str) -> tuple[int, int, int, int]:
        self.opened_module = module_reference
        return (3, 204, 1889, 789)

    def scroll_to_row(self, top_row: int) -> int:
        self.scrolls.append(top_row)
        return max(1, top_row)

    def drag_palette_element(
        self,
        *,
        prefix: str,
        index: int,
        role: Literal["contact", "coil", "set_coil", "reset_coil", "timer", "counter"],
        dest_x: int,
        dest_y: int,
    ) -> None:
        self.drags.append((prefix, index, role, dest_x, dest_y))

    def set_contact_normally_closed(self, cell_x: int, cell_y: int) -> None:
        self.nc_toggles.append((cell_x, cell_y))

    def click_point(self, x: int, y: int) -> None:
        self.clicks.append((x, y))

    def configure_timer(
        self,
        cell_x: int,
        cell_y: int,
        *,
        mode: str,
        preset_ms: int,
    ) -> None:
        self.configured_timers.append((cell_x, cell_y, mode, preset_ms))

    def configure_counter(
        self,
        cell_x: int,
        cell_y: int,
        *,
        mode: str,
        preset: int,
    ) -> None:
        self.configured_counters.append((cell_x, cell_y, mode, preset))

    def set_row_comment(self, cell_x: int, cell_y: int, comment: str) -> None:
        self.comments.append((cell_x, cell_y, comment))

    def run_consistency_check(self) -> tuple[bool, list[str]]:
        return self.consistency_ok, list(self.consistency_issues)

    def save_project_as(self, target_path: Path) -> None:
        target_path.write_bytes(b"ZM2_MOCK_SAVED")
        self.saved_paths.append(target_path)


def _make_exe(tmp_path: Path) -> Path:
    exe = tmp_path / "ZelioSoft2 V5.4.2" / "Zelio2.exe"
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(b"MZ")
    return exe


def test_compile_latch_plan_and_palette_coords() -> None:
    gen = generate_ladder_ir(
        requirements="Start stop latch",
        project_name="latch",
        controller="unknown",
    )
    assert gen.ir is not None
    ops, rows_used, warnings = compile_ir_to_grid_plan(gen.ir)
    assert rows_used == 2
    assert warnings == []
    op_types = [o.op for o in ops]
    assert "place_contact" in op_types
    assert "set_nc" in op_types
    assert "wire_v" in op_types
    assert "wire_h" in op_types
    assert op_types[-1] == "place_coil"

    # Verify M/T/C second-column offset math
    assert _palette_coords("M", 1, "contact", 0, 0) == (55, 32)
    assert _palette_coords("M", 29, "coil", 0, 0) == (466, 32)
    assert _palette_coords("T", 15, "reset_coil", 0, 0) == (438, 32)
    assert _palette_coords("C", 15, "reset_coil", 0, 0) == (498, 32)


def test_compile_rejects_over_5_series_contacts() -> None:
    ir = LadderProjectIR(
        project_name="too_wide",
        controller="unknown",
        program=LadderProgramBody(
            rungs=[
                LadderRung(
                    id=1,
                    elements=[NormallyOpenContact(address=f"I{i}") for i in range(1, 7)]
                    + [OutputCoil(address="Q1")],
                )
            ]
        ),
    )
    res = build_ir_in_gui(
        ZelioSoftAdapter(ZelioMcpSettings(), MockDesktopBackend()),
        ZelioMcpSettings(),
        ir,
        dry_run=True,
    )
    assert res.ok is False
    assert res.error is not None
    assert "5-contact" in res.error.message


def test_build_in_gui_safety_backup_and_mock_execution(tmp_path: Path) -> None:
    exe = _make_exe(tmp_path)
    ws = tmp_path / "ws"
    shots = tmp_path / "shots"
    ws.mkdir()
    existing = ws / "latch.zm2"
    existing.write_bytes(b"OLD_ZM2")

    settings = ZelioMcpSettings(
        app_path=exe,
        workspace_dir=ws,
        screenshot_dir=shots,
        launch_timeout_seconds=1.0,
    )
    backend = MockDesktopBackend(window_titles_by_pid={4242: ["ZelioSoft 2"]})
    adapter = ZelioSoftAdapter(settings, backend)

    gen = generate_ladder_ir(
        requirements="Start stop latch",
        project_name="latch",
        controller="unknown",
    )
    assert gen.ir is not None

    # Path traversal blocked
    escape = build_ir_in_gui(
        adapter,
        settings,
        gen.ir,
        output_zm2_relative_path="../evil.zm2",
        dry_run=True,
    )
    assert escape.ok is False
    assert escape.error is not None
    assert escape.error.code == "project_access_error"

    # Existing .zm2 without overwrite=True blocked when confirm=True
    blocked = build_ir_in_gui(
        adapter,
        settings,
        gen.ir,
        output_zm2_relative_path="latch.zm2",
        confirm=True,
        overwrite=False,
    )
    assert blocked.ok is False
    assert blocked.confirmation_required is True

    # Confirmed overwrite backs up existing file, drives GUI, verifies consistency, and saves
    driver = MockGuiDriver()
    res = build_ir_in_gui(
        adapter,
        settings,
        gen.ir,
        module_reference="SR2A101BD",
        output_zm2_relative_path="latch.zm2",
        confirm=True,
        overwrite=True,
        driver=driver,
    )
    assert res.ok is True
    assert res.executed is True
    assert res.consistency_ok is True
    assert res.backup_path is not None and Path(res.backup_path).is_file()
    assert res.saved_zm2_path == str((ws / "latch.zm2").resolve())
    assert (ws / "latch.zm2").read_bytes() == b"ZM2_MOCK_SAVED"
    assert driver.opened_module == "SR2A101BD"
    assert len(driver.drags) == 4  # I1, Q1(seal-in), I2, [Q1
    assert len(driver.nc_toggles) == 1  # I2 NC


def test_build_in_gui_configures_timer_and_counter_presets(tmp_path: Path) -> None:
    exe = _make_exe(tmp_path)
    ws = tmp_path / "ws"
    shots = tmp_path / "shots"
    ws.mkdir()

    settings = ZelioMcpSettings(
        app_path=exe,
        workspace_dir=ws,
        screenshot_dir=shots,
        launch_timeout_seconds=1.0,
    )
    backend = MockDesktopBackend(window_titles_by_pid={4242: ["ZelioSoft 2"]})
    adapter = ZelioSoftAdapter(settings, backend)

    timer_gen = generate_ladder_ir(
        requirements="Delay 2 seconds timer before energizing pump",
        project_name="pump_delay",
        controller="zelio_sr2_12io",
    )
    assert timer_gen.ir is not None
    driver_t = MockGuiDriver()
    res_t = build_ir_in_gui(
        adapter,
        settings,
        timer_gen.ir,
        module_reference="SR2B121BD",
        output_zm2_relative_path="pump_delay.zm2",
        confirm=True,
        driver=driver_t,
    )
    assert res_t.ok is True
    assert len(driver_t.configured_timers) == 1
    assert driver_t.configured_timers[0][2:] == ("on_delay", 2000)

    counter_gen = generate_ladder_ir(
        requirements="Count batch of 12 parts with counter and reset",
        project_name="batch_12",
        controller="zelio_sr2_12io",
    )
    assert counter_gen.ir is not None
    driver_c = MockGuiDriver()
    res_c = build_ir_in_gui(
        adapter,
        settings,
        counter_gen.ir,
        module_reference="SR2B121BD",
        output_zm2_relative_path="batch_12.zm2",
        confirm=True,
        driver=driver_c,
    )
    assert res_c.ok is True
    assert len(driver_c.configured_counters) == 1
    assert driver_c.configured_counters[0][2:] == ("up", 12)


def test_build_in_gui_auto_scrolls_beyond_7_rows(tmp_path: Path) -> None:
    from zelio_mcp.ladder.ir import ParallelBranchElement

    exe = _make_exe(tmp_path)
    ws = tmp_path / "ws"
    shots = tmp_path / "shots"
    ws.mkdir()

    settings = ZelioMcpSettings(
        app_path=exe,
        workspace_dir=ws,
        screenshot_dir=shots,
        launch_timeout_seconds=1.0,
    )
    backend = MockDesktopBackend(window_titles_by_pid={4242: ["ZelioSoft 2"]})
    adapter = ZelioSoftAdapter(settings, backend)

    # 8 single-row rungs + 1 parallel 2-row rung = 10 rows total (> 7 visible rows).
    rungs = [
        LadderRung(
            id=i,
            elements=[
                NormallyOpenContact(address=f"I{((i - 1) % 4) + 1}"),
                OutputCoil(address=f"M{i}"),
            ],
        )
        for i in range(1, 9)
    ]
    rungs.append(
        LadderRung(
            id=9,
            elements=[
                ParallelBranchElement(
                    branches=[
                        [NormallyOpenContact(address="M1")],
                        [NormallyOpenContact(address="M2")],
                    ]
                ),
                OutputCoil(address="Q1"),
            ],
        )
    )
    ir = LadderProjectIR(
        project_name="ten_rows",
        controller="zelio_sr2_12io",
        program=LadderProgramBody(rungs=rungs),
    )

    driver = MockGuiDriver()
    res = build_ir_in_gui(
        adapter,
        settings,
        ir,
        module_reference="SR2B121BD",
        output_zm2_relative_path="ten_rows.zm2",
        confirm=True,
        driver=driver,
    )
    assert res.ok is True
    assert res.rows_used == 10
    # Rows 1..7 no scroll; row 8 scrolls top=2, row 9 scrolls top=3, row 10 scrolls top=4.
    assert driver.scrolls == [2, 3, 4]
    # All drop Y coordinates stay inside the 7-row visible grid (top=204..204+789).
    for _, _, _, _, dy in driver.drags:
        assert 204 < dy < 204 + 789


def test_build_in_gui_supports_parallel_coils_and_comments(tmp_path: Path) -> None:
    exe = _make_exe(tmp_path)
    ws = tmp_path / "ws"
    shots = tmp_path / "shots"
    ws.mkdir()

    settings = ZelioMcpSettings(
        app_path=exe,
        workspace_dir=ws,
        screenshot_dir=shots,
        launch_timeout_seconds=1.0,
    )
    backend = MockDesktopBackend(window_titles_by_pid={4242: ["ZelioSoft 2"]})
    adapter = ZelioSoftAdapter(settings, backend)

    ir = LadderProjectIR(
        project_name="dual_coil",
        controller="zelio_sr2_12io",
        program=LadderProgramBody(
            rungs=[
                LadderRung(
                    id=1,
                    description="Start drives pump Q1 and indicator Q2",
                    elements=[
                        NormallyOpenContact(address="I1"),
                        OutputCoil(address="Q1"),
                        OutputCoil(address="Q2"),
                    ],
                )
            ]
        ),
    )

    driver = MockGuiDriver()
    res = build_ir_in_gui(
        adapter,
        settings,
        ir,
        module_reference="SR2A101BD",
        output_zm2_relative_path="dual_coil.zm2",
        confirm=True,
        driver=driver,
    )
    assert res.ok is True
    assert res.rows_used == 2
    assert len(driver.drags) == 3  # I1, Q1 (row 1), Q2 (row 2)
    assert driver.drags[1][2] == "coil" and driver.drags[2][2] == "coil"
    assert len(driver.clicks) == 5  # 4 wire_h (cols 2..5) + 1 wire_v (after_col 5)
    assert len(driver.comments) == 1
    assert driver.comments[0][2] == "Start drives pump Q1 and indicator Q2"
