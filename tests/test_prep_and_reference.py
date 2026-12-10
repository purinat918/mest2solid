"""Tests for System 03 (Mesh Preparation) and System 05 (Reference Curves)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import trimesh

from mesh2cad.intake import intake_file
from mesh2cad.models import ToleranceProfile
from mesh2cad.prep import prepare_mesh
from mesh2cad.project import ProjectWorkspace
from mesh2cad.reference import generate_reference_curves


def test_prep_preserves_original_and_aligns_z0(tmp_path: Path) -> None:
    stl_src = tmp_path / "tilted_box.stl"
    box = trimesh.creation.box(extents=[50.0, 20.0, 10.0])
    R = trimesh.transformations.rotation_matrix(np.radians(25.0), [1.0, 1.0, 0.0])
    box.apply_transform(R)
    box.apply_translation([12.0, -7.0, 30.0])
    box.export(str(stl_src))
    orig_bytes = stl_src.read_bytes()

    ws = ProjectWorkspace(tmp_path / "proj_prep")
    rec, mesh = intake_file(stl_src, workspace=ws, unit_confirmed=True, generate_preview=False)
    assert mesh is not None

    aligned, prep_rep = prepare_mesh(
        mesh,
        original_mesh_path=rec.original_copy_path,
        workspace=ws,
        alignment="z_up_pca",
        seat_on_z0=True,
    )

    # Original file must be untouched
    assert Path(rec.original_copy_path).read_bytes() == orig_bytes
    assert Path(prep_rep.cleaned_mesh_path).exists()
    assert Path(prep_rep.aligned_mesh_path).exists()
    assert abs(prep_rep.bounding_box_after_mm.min_xyz_mm[2]) < 1e-4
    # Longest dimension aligns along X
    dims = prep_rep.bounding_box_after_mm.dimensions_mm
    assert abs(dims[0] - 50.0) < 0.2


def test_adaptive_sections_and_circle_spline_fit(tmp_path: Path) -> None:
    # Stepped cylinder: radius 25 for z in [0,15], radius 12 for z in [15,40]
    ws = ProjectWorkspace(tmp_path / "proj_slice")
    ws.initialize()
    c1 = trimesh.creation.cylinder(radius=25.0, height=15.0, sections=64)
    c1.apply_translation([0.0, 0.0, 7.5])
    c2 = trimesh.creation.cylinder(radius=12.0, height=25.0, sections=64)
    c2.apply_translation([0.0, 0.0, 27.5])
    part = trimesh.util.concatenate([c1, c2])
    mesh_path = ws.subdir("02_Cleaned_Mesh") / "stepped.stl"
    part.export(str(mesh_path))

    refs = generate_reference_curves(
        part,
        source_mesh_path=mesh_path,
        workspace=ws,
        axis="Z",
        num_sections=8,
        strategy="adaptive",
        tolerances=ToleranceProfile(curve_fit_tolerance_mm=0.1),
    )

    assert refs.total_planes == 8
    assert refs.total_curves >= 8
    assert any(c.primitive_fit == "circle" for c in refs.curves)
    for c in refs.curves:
        assert c.is_closed is True
        assert c.fit_max_error_mm < 0.5
        if c.primitive_fit == "circle":
            assert c.circle_radius_mm is not None
            assert abs(c.circle_radius_mm - 25.0) < 0.3 or abs(c.circle_radius_mm - 12.0) < 0.3


def test_open_shell_contour_direction_consistency(tmp_path: Path) -> None:
    from samples.generate_fiberglass_suite import make_level1_auto_hood_scoop

    stl_path = make_level1_auto_hood_scoop(tmp_path / "hood_scoop.stl")
    mesh = trimesh.load(str(stl_path), force="mesh")
    refs = generate_reference_curves(
        mesh,
        source_mesh_path=stl_path,
        axis="Z",
        num_sections=6,
        strategy="adaptive",
        tolerances=ToleranceProfile(curve_fit_tolerance_mm=0.1),
    )
    assert len(refs.curves) == 6
    # All open contours should run consistently left-to-right (u increasing) to avoid twisted Lofts
    for c in refs.curves:
        assert c.is_closed is False
        assert c.sampled_points_2d_mm[-1][0] > c.sampled_points_2d_mm[0][0]


def test_recommend_section_axis_picks_longest_span() -> None:
    from mesh2cad.reference import recommend_section_axis

    m_x = trimesh.creation.box(extents=[160.0, 40.0, 20.0])
    assert recommend_section_axis(m_x) == "X"
    m_z = trimesh.creation.box(extents=[40.0, 20.0, 160.0])
    assert recommend_section_axis(m_z) == "Z"


def test_taubin_smoothing_preserves_open_boundaries_and_checkpoints(tmp_path: Path) -> None:
    from samples.generate_fiberglass_suite import make_level4_sports_shinguard_noisy

    stl_path = make_level4_sports_shinguard_noisy(tmp_path / "noisy_scan.stl")
    ws = ProjectWorkspace(tmp_path / "proj_noisy")
    rec, mesh = intake_file(stl_path, workspace=ws, unit_confirmed=True, generate_preview=False)
    assert mesh is not None

    aligned, rep = prepare_mesh(
        mesh,
        original_mesh_path=rec.original_copy_path,
        workspace=ws,
        alignment="z_up_pca",
        smooth_iterations=4,
    )
    assert rep.smooth_iterations == 4
    assert rep.small_components_removed == 2
    assert "prepare" in ws.list_checkpoints()
    # Boundary dimensions should stay close to original 220 mm length (no boundary collapse)
    assert aligned.bounds[1][0] - aligned.bounds[0][0] > 210.0


def test_spine_radial_slicing_handles_u_arch_fender_flare(tmp_path: Path) -> None:
    from samples.generate_fiberglass_suite import make_level3_auto_fender_flare

    stl_path = make_level3_auto_fender_flare(tmp_path / "fender.stl")
    ws = ProjectWorkspace(tmp_path / "proj_arch")
    rec, mesh = intake_file(stl_path, workspace=ws, unit_confirmed=True, generate_preview=False)
    assert mesh is not None

    aligned, prep_rep = prepare_mesh(mesh, rec.original_copy_path, ws, alignment="z_up_pca")
    refs = generate_reference_curves(
        aligned,
        prep_rep.aligned_mesh_path,
        workspace=ws,
        axis="SPINE",
        num_sections=8,
        tolerances=ToleranceProfile(curve_fit_tolerance_mm=0.2),
    )
    assert refs.axis == "SPINE"
    assert refs.total_planes == 8
    assert refs.total_curves == 8
    assert all(c.axis == "CUSTOM" for c in refs.curves)


def test_resample_curve_uniform_spacing_and_endpoints() -> None:
    from mesh2cad.models import SectionCurve2D
    from mesh2cad.sw_bridge import _resample_curve_uniform

    # Unevenly clustered open polyline along a quarter circle (radius 50 mm)
    ang = np.concatenate([np.linspace(0, 0.3, 30), np.linspace(0.3, np.pi / 2, 6)])
    pts3 = [(50.0 * np.cos(a), 50.0 * np.sin(a), 0.0) for a in ang]
    curve = SectionCurve2D(
        curve_id="T_C01",
        plane_name="P",
        axis="CUSTOM",
        offset_mm=0.0,
        plane_origin_mm=(0.0, 0.0, 0.0),
        plane_normal=(0.0, 0.0, 1.0),
        plane_u_axis=(1.0, 0.0, 0.0),
        plane_v_axis=(0.0, 1.0, 0.0),
        is_closed=False,
        raw_point_count=len(pts3),
        chord_length_mm=70.0,
        fit_max_error_mm=0.0,
        sampled_points_2d_mm=[(p[0], p[1]) for p in pts3],
        sampled_points_3d_mm=pts3,
    )
    out = _resample_curve_uniform(curve, 48)
    p = np.asarray(out.sampled_points_3d_mm)
    assert len(p) == 48
    assert np.allclose(p[0], pts3[0]) and np.allclose(p[-1], pts3[-1])
    seg = np.linalg.norm(np.diff(p, axis=0), axis=1)
    assert seg.max() / seg.min() < 1.05  # evenly spaced by arc length


def test_auto_decimation_triggers_above_threshold_and_preserves_dimensions(tmp_path: Path) -> None:
    # Icosphere subdivision 6 has 81,920 faces (> 60,000 threshold)
    sphere = trimesh.creation.icosphere(subdivisions=6, radius=40.0)
    stl_src = tmp_path / "dense_scan.stl"
    sphere.export(str(stl_src))

    ws = ProjectWorkspace(tmp_path / "proj_decimate")
    rec, mesh = intake_file(stl_src, workspace=ws, unit_confirmed=True, generate_preview=False)
    assert mesh is not None
    assert len(mesh.faces) == 81_920

    aligned, rep = prepare_mesh(
        mesh,
        original_mesh_path=rec.original_copy_path,
        workspace=ws,
        alignment="none",
        seat_on_z0=False,
        smooth_iterations=2,
        auto_decimate=True,
    )
    assert rep.decimated is True
    assert rep.target_faces_applied == 50_000
    assert rep.faces_before == 81_920
    assert rep.faces_after <= 50_500
    dims = rep.bounding_box_after_mm.dimensions_mm
    assert all(abs(d - 80.0) < 0.5 for d in dims)

    # Disabling auto_decimate should keep all faces
    ws_no = ProjectWorkspace(tmp_path / "proj_no_decimate")
    rec2, mesh2 = intake_file(stl_src, workspace=ws_no, unit_confirmed=True, generate_preview=False)
    assert mesh2 is not None
    _, rep_no = prepare_mesh(
        mesh2,
        original_mesh_path=rec2.original_copy_path,
        workspace=ws_no,
        alignment="none",
        seat_on_z0=False,
        auto_decimate=False,
    )
    assert rep_no.decimated is False
    assert rep_no.target_faces_applied is None
    assert rep_no.faces_after == 81_920

