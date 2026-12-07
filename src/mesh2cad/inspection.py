"""System 10 — CAD Inspection & Mesh-to-CAD Deviation Analysis.

Measures geometric fidelity between the reconstructed SOLIDWORKS CAD body
(exported in mm) and the reference mesh, calculating Mean, RMS, Median, P95,
Maximum deviation, tolerance pass rate, bounding-box deltas, and storing
point-cloud deviation arrays for 3D Green/Yellow/Red heatmap visualization.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import trimesh

from .models import CADInspectionReport
from .project import ProjectWorkspace


def inspect_cad_vs_mesh(
    reference_mesh: trimesh.Trimesh,
    reference_mesh_path: str | Path,
    cad_mesh_path: str | Path,
    tolerance_mm: float = 0.50,
    sample_count: int = 8000,
    workspace: ProjectWorkspace | None = None,
) -> CADInspectionReport:
    """Compare reconstructed CAD tessellation against reference mesh in mm."""
    cad_path = Path(cad_mesh_path).resolve()
    if not cad_path.exists():
        raise FileNotFoundError(f"CAD verification mesh not found: {cad_path}")

    cad_mesh = trimesh.load(str(cad_path), force="mesh")
    if isinstance(cad_mesh, trimesh.Scene):
        cad_mesh = trimesh.util.concatenate(
            [g for g in cad_mesh.geometry.values() if isinstance(g, trimesh.Trimesh)]
        )
    if len(cad_mesh.faces) == 0:
        raise ValueError(f"CAD verification mesh has 0 faces: {cad_path}")

    # Deterministic surface sampling on reference mesh; measure exact point-to-triangle distance onto CAD
    rng_ref = np.random.default_rng(101)
    ref_pts, _ = trimesh.sample.sample_surface(reference_mesh, sample_count, seed=rng_ref)
    _, dists, _ = trimesh.proximity.closest_point(cad_mesh, ref_pts)
    dists = np.asarray(dists, dtype=float)

    mean_dev = float(np.mean(dists))
    rms_err = float(np.sqrt(np.mean(dists ** 2)))
    median_dev = float(np.median(dists))
    p95_dev = float(np.percentile(dists, 95))
    max_dev = float(np.max(dists))
    within_frac = float(np.mean(dists <= tolerance_mm))

    ref_dims = reference_mesh.bounds[1] - reference_mesh.bounds[0]
    cad_dims = cad_mesh.bounds[1] - cad_mesh.bounds[0]
    delta_dims = cad_dims - ref_dims

    vol_ref = (
        float(reference_mesh.volume)
        if (reference_mesh.is_watertight and reference_mesh.is_winding_consistent)
        else None
    )
    vol_cad = (
        float(cad_mesh.volume)
        if (cad_mesh.is_watertight and cad_mesh.is_winding_consistent)
        else None
    )

    passed = p95_dev <= tolerance_mm and within_frac >= 0.90

    heatmap_path: Path | None = None
    if workspace is not None:
        insp_dir = workspace.subdir("07_Inspection")
        heatmap_path = insp_dir / "deviation_heatmap.npz"
        np.savez_compressed(
            str(heatmap_path),
            points=ref_pts.astype(np.float32),
            distances_mm=dists.astype(np.float32),
        )

    summary = (
        f"Mean={mean_dev:.3f} mm | RMS={rms_err:.3f} mm | P95={p95_dev:.3f} mm | "
        f"Max={max_dev:.3f} mm | Within {tolerance_mm:.2f} mm: {within_frac * 100:.1f}% | "
        f"Result={'PASS' if passed else 'CHECK'}"
    )

    report = CADInspectionReport(
        reference_mesh_path=str(reference_mesh_path),
        cad_mesh_path=str(cad_path),
        sample_count=int(len(ref_pts)),
        tolerance_mm=float(tolerance_mm),
        mean_abs_deviation_mm=mean_dev,
        rms_error_mm=rms_err,
        median_deviation_mm=median_dev,
        p95_deviation_mm=p95_dev,
        max_deviation_mm=max_dev,
        within_tolerance_fraction=within_frac,
        bbox_mesh_mm=(float(ref_dims[0]), float(ref_dims[1]), float(ref_dims[2])),
        bbox_cad_mm=(float(cad_dims[0]), float(cad_dims[1]), float(cad_dims[2])),
        bbox_delta_mm=(float(delta_dims[0]), float(delta_dims[1]), float(delta_dims[2])),
        area_mesh_mm2=float(reference_mesh.area),
        area_cad_mm2=float(cad_mesh.area),
        volume_mesh_mm3=vol_ref,
        volume_cad_mm3=vol_cad,
        passed=passed,
        heatmap_data_path=str(heatmap_path) if heatmap_path else None,
        summary=summary,
    )

    if workspace is not None:
        rep_path = workspace.subdir("07_Inspection") / "inspection_report.json"
        rep_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
        workspace.update_artifact("inspection_report", str(rep_path))
        workspace.save_checkpoint("inspect", report.model_dump())
        workspace.log_event(
            "inspect",
            "ok" if passed else "warning",
            {
                "mean_mm": mean_dev,
                "p95_mm": p95_dev,
                "max_mm": max_dev,
                "within_pct": within_frac * 100.0,
                "passed": passed,
            },
        )
    return report
