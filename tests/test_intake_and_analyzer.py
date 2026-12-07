"""Tests for System 01 (File Intake) and System 02 (Mesh Analyzer)."""

from __future__ import annotations

from pathlib import Path

import trimesh

from mesh2cad.analyzer import analyze_mesh
from mesh2cad.intake import intake_file
from mesh2cad.models import InputKind, LengthUnit
from mesh2cad.project import PROJECT_SUBDIRS, ProjectWorkspace


def test_intake_stl_and_non_destructive_copy(tmp_path: Path) -> None:
    stl_src = tmp_path / "box_input.stl"
    box = trimesh.creation.box(extents=[40.0, 20.0, 10.0])
    box.export(str(stl_src))

    ws = ProjectWorkspace(tmp_path / "proj_box")
    rec, mesh = intake_file(
        stl_src,
        workspace=ws,
        declared_unit=LengthUnit.MM,
        unit_confirmed=False,
        generate_preview=True,
    )

    assert rec.input_kind == InputKind.MESH
    assert rec.unit_warning is not None
    assert Path(rec.original_copy_path).exists()
    for sub in PROJECT_SUBDIRS:
        assert (ws.root / sub).is_dir()
    assert mesh is not None
    assert len(mesh.faces) == 12


def test_intake_detects_step_as_cad_brep(tmp_path: Path) -> None:
    step_file = tmp_path / "part.step"
    step_file.write_text("ISO-10303-21;\nEND-ISO-10303-21;\n", encoding="utf-8")

    ws = ProjectWorkspace(tmp_path / "proj_step")
    rec, mesh = intake_file(step_file, workspace=ws, generate_preview=False)
    assert rec.input_kind == InputKind.CAD_BREP
    assert mesh is None


def test_analyzer_box_dimensions_and_planar_hints(tmp_path: Path) -> None:
    stl_src = tmp_path / "flange.stl"
    cyl = trimesh.creation.cylinder(radius=15.0, height=30.0, sections=48)
    cyl.export(str(stl_src))

    ws = ProjectWorkspace(tmp_path / "proj_cyl")
    rec, mesh = intake_file(
        stl_src, workspace=ws, unit_confirmed=True, generate_preview=False
    )
    assert mesh is not None
    report = analyze_mesh(mesh, rec.original_copy_path, workspace=ws)

    dims = report.bounding_box.dimensions_mm
    assert abs(dims[0] - 30.0) < 0.2
    assert abs(dims[1] - 30.0) < 0.2
    assert abs(dims[2] - 30.0) < 0.2
    assert report.quality.is_watertight is True
    assert report.volume_mm3 is not None
    assert report.quality.non_manifold_edges == 0
    kinds = {h.kind for h in report.primitive_hints}
    assert "plane" in kinds
    assert "cylinder_candidate" in kinds
    assert (ws.root / "03_Analysis" / "analysis_report.json").exists()
