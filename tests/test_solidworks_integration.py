"""Real SOLIDWORKS 2023 COM integration tests (Sketches, Surface Loft, Thicken & Solid)."""

from __future__ import annotations

from pathlib import Path

import pytest

from mesh2cad.cli import run_mvp_pipeline
from mesh2cad.models import LengthUnit


@pytest.mark.solidworks
def test_closed_airfoil_solid_loft_in_solidworks(tmp_path: Path) -> None:
    from samples.generate_fiberglass_suite import make_level2_sports_hydrofoil_fin

    stl_path = make_level2_sports_hydrofoil_fin(tmp_path / "hydrofoil_fin.stl")
    proj_dir = tmp_path / "fin_project"

    res = run_mvp_pipeline(
        input_mesh=stl_path,
        project_dir=proj_dir,
        unit=LengthUnit.MM,
        unit_confirmed=True,
        alignment="none",
        axis="Z",
        num_sections=6,
        strategy="adaptive",
        build_solidworks=True,
        create_2d_sketches=True,
        create_3d_curves=False,
        reconstruction_mode="solid_loft",
        sw_visible=False,
    )

    sw = res["solidworks"]
    assert sw is not None
    assert sw.success is True
    assert sw.verified_reopen is True
    assert sw.file_exists is True
    assert sw.solid_body_count >= 1
    assert sw.solid_volume_mm3 is not None and sw.solid_volume_mm3 > 10_000.0
    assert "LOFT_SOLID_001" in "\n".join(sw.feature_tree_tail)

    insp = res["inspection"]
    assert insp is not None
    assert insp.mean_abs_deviation_mm < 0.5
    assert insp.within_tolerance_fraction > 0.80


@pytest.mark.solidworks
def test_open_fiberglass_shell_surface_and_thicken_in_solidworks(tmp_path: Path) -> None:
    from samples.generate_fiberglass_suite import make_level1_auto_hood_scoop

    stl_path = make_level1_auto_hood_scoop(tmp_path / "hood_scoop.stl")
    proj_dir = tmp_path / "scoop_project"

    res = run_mvp_pipeline(
        input_mesh=stl_path,
        project_dir=proj_dir,
        unit=LengthUnit.MM,
        unit_confirmed=True,
        alignment="none",
        axis="Z",
        num_sections=6,
        strategy="adaptive",
        build_solidworks=True,
        create_2d_sketches=True,
        create_3d_curves=False,
        reconstruction_mode="surface_thicken",
        thicken_mm=3.0,
        sw_visible=False,
    )

    sw = res["solidworks"]
    assert sw is not None
    assert sw.success is True
    assert sw.verified_reopen is True
    assert sw.solid_body_count >= 1
    assert sw.solid_volume_mm3 is not None and sw.solid_volume_mm3 > 10_000.0
    tree = "\n".join(sw.feature_tree_tail)
    assert "LOFT_SURFACE_001" in tree
    assert "THICKEN_SOLID_001" in tree

    insp = res["inspection"]
    assert insp is not None
    assert insp.mean_abs_deviation_mm < 0.6
