"""Tests for System 10 — CAD Inspection & Deviation Analysis."""

from __future__ import annotations

from pathlib import Path

import trimesh

from mesh2cad.inspection import inspect_cad_vs_mesh
from mesh2cad.project import ProjectWorkspace


def test_inspection_detects_exact_match_and_offset(tmp_path: Path) -> None:
    ws = ProjectWorkspace(tmp_path / "proj_insp")
    ws.initialize()

    ref_mesh = trimesh.creation.box(extents=[50.0, 30.0, 20.0])
    ref_path = ws.subdir("02_Cleaned_Mesh") / "ref.stl"
    ref_mesh.export(str(ref_path))

    # Identical CAD mesh -> near-zero deviation
    cad_same = ws.subdir("07_Inspection") / "cad_same.stl"
    ref_mesh.export(str(cad_same))
    rep_ok = inspect_cad_vs_mesh(
        ref_mesh,
        reference_mesh_path=ref_path,
        cad_mesh_path=cad_same,
        tolerance_mm=0.05,
        sample_count=2000,
        workspace=ws,
    )
    assert rep_ok.passed is True
    assert rep_ok.mean_abs_deviation_mm < 1e-4
    assert rep_ok.heatmap_data_path is not None and Path(rep_ok.heatmap_data_path).exists()

    # Shifted CAD mesh (+3 mm X) -> fails 0.05 mm tolerance
    cad_shifted_mesh = ref_mesh.copy()
    cad_shifted_mesh.apply_translation([3.0, 0.0, 0.0])
    cad_shifted = ws.subdir("07_Inspection") / "cad_shift.stl"
    cad_shifted_mesh.export(str(cad_shifted))
    rep_bad = inspect_cad_vs_mesh(
        ref_mesh,
        reference_mesh_path=ref_path,
        cad_mesh_path=cad_shifted,
        tolerance_mm=0.05,
        sample_count=2000,
        workspace=ws,
    )
    assert rep_bad.passed is False
    assert rep_bad.max_deviation_mm > 2.9
