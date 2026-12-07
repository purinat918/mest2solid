"""System 02 — Mesh Analyzer.

Computes bounding box, geometric statistics, topology/defect quality checks,
dihedral curvature distribution, and deterministic planar/cylindrical region
hints from a triangle mesh in millimeters (mm).
"""

from __future__ import annotations

from collections import deque
from pathlib import Path

import numpy as np
import trimesh
from scipy.spatial import cKDTree

from .models import (
    BoundingBoxInfo,
    LengthUnit,
    MeshAnalysisReport,
    MeshQualityMetrics,
    PrimitiveHint,
    ToleranceProfile,
)
from .project import ProjectWorkspace


def compute_bounding_box(mesh: trimesh.Trimesh) -> BoundingBoxInfo:
    """Compute axis-aligned bounding box metrics in mm."""
    bmin, bmax = mesh.bounds
    dims = bmax - bmin
    center = 0.5 * (bmin + bmax)
    diag = float(np.linalg.norm(dims))
    return BoundingBoxInfo(
        min_xyz_mm=(float(bmin[0]), float(bmin[1]), float(bmin[2])),
        max_xyz_mm=(float(bmax[0]), float(bmax[1]), float(bmax[2])),
        dimensions_mm=(float(dims[0]), float(dims[1]), float(dims[2])),
        center_mm=(float(center[0]), float(center[1]), float(center[2])),
        diagonal_mm=diag,
    )


def _edge_topology_counts(mesh: trimesh.Trimesh) -> tuple[int, int]:
    """Return (open_boundary_edges, non_manifold_edges)."""
    edges = mesh.edges_sorted
    if len(edges) == 0:
        return 0, 0
    _, counts = np.unique(edges, axis=0, return_counts=True)
    open_edges = int(np.sum(counts == 1))
    non_manifold = int(np.sum(counts > 2))
    return open_edges, non_manifold


def _duplicate_vertex_estimate(vertices: np.ndarray, tol: float) -> int:
    """Estimate near-duplicate vertices within Euclidean tolerance (mm)."""
    if len(vertices) < 2:
        return 0
    tree = cKDTree(vertices)
    pairs = tree.query_pairs(r=tol)
    if not pairs:
        return 0
    # Approximate count of redundant vertices
    seen = set()
    dup = 0
    for i, j in pairs:
        if j not in seen:
            seen.add(j)
            dup += 1
    return dup


def _compute_quality(
    raw_mesh: trimesh.Trimesh,
    topo_mesh: trimesh.Trimesh,
    diag_mm: float,
) -> MeshQualityMetrics:
    open_edges, non_manifold = _edge_topology_counts(topo_mesh)
    dup_tol = max(1e-5, diag_mm * 1e-6)
    dup_est = _duplicate_vertex_estimate(topo_mesh.vertices, dup_tol)

    areas = raw_mesh.area_faces
    degenerate = int(np.sum(areas <= 1e-9))

    edge_lengths = topo_mesh.edges_unique_length
    if len(edge_lengths) > 0:
        emin = float(np.min(edge_lengths))
        emed = float(np.median(edge_lengths))
        emax = float(np.max(edge_lengths))
    else:
        emin = emed = emax = 0.0

    # Triangle aspect ratios: max_edge / (2 * inradius) ~= max_edge * perimeter / (4 * area)
    tris = raw_mesh.vertices[raw_mesh.faces]
    e0 = np.linalg.norm(tris[:, 1] - tris[:, 0], axis=1)
    e1 = np.linalg.norm(tris[:, 2] - tris[:, 1], axis=1)
    e2 = np.linalg.norm(tris[:, 0] - tris[:, 2], axis=1)
    max_e = np.maximum(e0, np.maximum(e1, e2))
    perim = e0 + e1 + e2
    safe_area = np.maximum(areas, 1e-12)
    aspect = (max_e * perim) / (4.0 * safe_area)
    aspect_p95 = float(np.percentile(aspect, 95)) if len(aspect) > 0 else 0.0

    try:
        comp_labels = trimesh.graph.connected_component_labels(topo_mesh.face_adjacency)
        num_components = int(len(np.unique(comp_labels))) if len(comp_labels) else 1
    except Exception:
        num_components = 1

    return MeshQualityMetrics(
        is_watertight=bool(topo_mesh.is_watertight),
        is_winding_consistent=bool(topo_mesh.is_winding_consistent),
        open_boundary_edges=open_edges,
        non_manifold_edges=non_manifold,
        duplicate_vertices_estimate=dup_est,
        degenerate_faces=degenerate,
        euler_number=int(topo_mesh.euler_number),
        connected_components=num_components,
        edge_length_min_mm=emin,
        edge_length_median_mm=emed,
        edge_length_max_mm=emax,
        aspect_ratio_p95=aspect_p95,
    )


def _detect_primitive_hints(
    mesh: trimesh.Trimesh,
    tolerances: ToleranceProfile,
) -> tuple[list[PrimitiveHint], dict[str, float]]:
    """Cluster adjacent faces into planar vs cylindrical vs freeform regions."""
    n_faces = len(mesh.faces)
    if n_faces == 0:
        return [], {}

    normals = mesh.face_normals
    areas = mesh.area_faces
    total_area = float(np.sum(areas)) + 1e-12
    centroids = mesh.triangles_center

    adj = mesh.face_adjacency
    angles = mesh.face_adjacency_angles
    if len(angles) > 0:
        curvature_summary = {
            "dihedral_angle_median_deg": float(np.degrees(np.median(angles))),
            "dihedral_angle_p90_deg": float(np.degrees(np.percentile(angles, 90))),
            "dihedral_angle_p95_deg": float(np.degrees(np.percentile(angles, 95))),
            "sharp_edge_fraction": float(np.mean(angles > np.radians(30.0))),
        }
    else:
        curvature_summary = {
            "dihedral_angle_median_deg": 0.0,
            "dihedral_angle_p90_deg": 0.0,
            "dihedral_angle_p95_deg": 0.0,
            "sharp_edge_fraction": 0.0,
        }

    # Build adjacency list filtered by small dihedral angle for planar patches
    neighbors: list[list[int]] = [[] for _ in range(n_faces)]
    planar_cos = np.cos(np.radians(5.0))
    for (f1, f2) in adj:
        if float(np.dot(normals[f1], normals[f2])) >= planar_cos:
            neighbors[int(f1)].append(int(f2))
            neighbors[int(f2)].append(int(f1))

    visited = np.zeros(n_faces, dtype=bool)
    hints: list[PrimitiveHint] = []
    planar_faces_mask = np.zeros(n_faces, dtype=bool)

    for seed in range(n_faces):
        if visited[seed]:
            continue
        comp: list[int] = []
        q = deque([seed])
        visited[seed] = True
        while q:
            cur = q.popleft()
            comp.append(cur)
            for nxt in neighbors[cur]:
                if not visited[nxt]:
                    visited[nxt] = True
                    q.append(nxt)

        comp_arr = np.asarray(comp, dtype=int)
        comp_area = float(np.sum(areas[comp_arr]))
        area_frac = comp_area / total_area
        if area_frac < 0.015 or len(comp_arr) < 2:
            continue

        # Area-weighted normal and plane offset check
        w_normals = normals[comp_arr] * areas[comp_arr, None]
        mean_n = np.sum(w_normals, axis=0)
        norm_len = float(np.linalg.norm(mean_n))
        if norm_len < 1e-9:
            continue
        mean_n /= norm_len
        pts = centroids[comp_arr]
        origin = np.average(pts, axis=0, weights=areas[comp_arr])
        residuals = np.abs((pts - origin) @ mean_n)
        rmse = float(np.sqrt(np.mean(residuals ** 2)))
        if rmse <= tolerances.planar_residual_tolerance_mm * 2.0:
            planar_faces_mask[comp_arr] = True
            conf = float(np.clip(1.0 - rmse / max(tolerances.planar_residual_tolerance_mm * 4.0, 1e-6), 0.3, 1.0))
            hints.append(
                PrimitiveHint(
                    kind="plane",
                    description=f"Planar region (~{area_frac * 100:.1f}% area, {len(comp_arr)} faces)",
                    normal_or_axis=(float(mean_n[0]), float(mean_n[1]), float(mean_n[2])),
                    confidence=conf,
                    area_fraction=area_frac,
                )
            )

    # Check remaining curved faces in smooth patches (dihedral < 25 deg) for cylinder candidates
    rem_neighbors: list[list[int]] = [[] for _ in range(n_faces)]
    smooth_cos = np.cos(np.radians(25.0))
    for (f1, f2) in adj:
        i1, i2 = int(f1), int(f2)
        if not planar_faces_mask[i1] and not planar_faces_mask[i2]:
            if float(np.dot(normals[i1], normals[i2])) >= smooth_cos:
                rem_neighbors[i1].append(i2)
                rem_neighbors[i2].append(i1)

    vis2 = planar_faces_mask.copy()
    freeform_area = 0.0
    for seed in range(n_faces):
        if vis2[seed]:
            continue
        comp = []
        q = deque([seed])
        vis2[seed] = True
        while q:
            cur = q.popleft()
            comp.append(cur)
            for nxt in rem_neighbors[cur]:
                if not vis2[nxt]:
                    vis2[nxt] = True
                    q.append(nxt)
        comp_arr = np.asarray(comp, dtype=int)
        comp_area = float(np.sum(areas[comp_arr]))
        area_frac = comp_area / total_area
        if area_frac < 0.03 or len(comp_arr) < 12:
            freeform_area += comp_area
            continue

        # SVD on patch normals: cylinder normals lie in a plane orthogonal to cylinder axis
        patch_n = normals[comp_arr]
        _, svals, vt = np.linalg.svd(patch_n, full_matrices=False)
        axis = vt[-1]  # direction of smallest normal variance
        axis /= np.linalg.norm(axis) + 1e-12
        axis_alignment = float(svals[-1] / (svals[0] + 1e-12))

        if axis_alignment < 0.12 and float(svals[1] / (svals[0] + 1e-12)) > 0.25:
            # Project centroids onto plane orthogonal to axis and fit circle center via algebraic least squares
            pts = centroids[comp_arr]
            ref = np.array([1.0, 0.0, 0.0]) if abs(axis[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
            u = np.cross(axis, ref)
            u /= np.linalg.norm(u)
            v = np.cross(axis, u)
            uv = np.column_stack([pts @ u, pts @ v])
            A = np.column_stack([2.0 * uv[:, 0], 2.0 * uv[:, 1], np.ones(len(uv))])
            b = uv[:, 0] ** 2 + uv[:, 1] ** 2
            sol, *_ = np.linalg.lstsq(A, b, rcond=None)
            cx, cy, c0 = sol
            r_sq = c0 + cx ** 2 + cy ** 2
            if r_sq > 1e-6:
                r_est = float(np.sqrt(r_sq))
                dists = np.linalg.norm(uv - np.array([cx, cy]), axis=1)
                rad_rmse = float(np.sqrt(np.mean((dists - r_est) ** 2)))
                if rad_rmse <= tolerances.cylinder_residual_tolerance_mm * 3.0:
                    conf = float(np.clip(1.0 - rad_rmse / max(tolerances.cylinder_residual_tolerance_mm * 5.0, 1e-6), 0.3, 0.98))
                    hints.append(
                        PrimitiveHint(
                            kind="cylinder_candidate",
                            description=f"Cylindrical region R~={r_est:.2f} mm (~{area_frac * 100:.1f}% area)",
                            normal_or_axis=(float(axis[0]), float(axis[1]), float(axis[2])),
                            confidence=conf,
                            area_fraction=area_frac,
                            estimated_radius_mm=r_est,
                        )
                    )
                    continue

        freeform_area += comp_area

    if freeform_area / total_area >= 0.05:
        hints.append(
            PrimitiveHint(
                kind="freeform",
                description=f"Curved / freeform regions (~{(freeform_area / total_area) * 100:.1f}% area)",
                confidence=0.85,
                area_fraction=freeform_area / total_area,
            )
        )

    hints.sort(key=lambda h: h.area_fraction, reverse=True)
    return hints[:15], curvature_summary


def analyze_mesh(
    mesh: trimesh.Trimesh,
    source_mesh_path: str | Path,
    tolerances: ToleranceProfile | None = None,
    workspace: ProjectWorkspace | None = None,
) -> MeshAnalysisReport:
    """Run System 02 analysis and optionally persist 03_Analysis/analysis_report.json."""
    tol = tolerances or ToleranceProfile()
    # STL files store unshared triangle soup; weld exact coincident vertices on a topology copy
    # so adjacency, watertightness, curvature, and primitive clustering reflect real geometry.
    topo_mesh = mesh.copy()
    topo_mesh.merge_vertices(merge_tex=True, merge_norm=True)

    bbox = compute_bounding_box(topo_mesh)
    quality = _compute_quality(mesh, topo_mesh, bbox.diagonal_mm)
    hints, curv = _detect_primitive_hints(topo_mesh, tol)

    vol = float(topo_mesh.volume) if (quality.is_watertight and quality.is_winding_consistent) else None
    warnings: list[str] = []
    if not quality.is_watertight:
        warnings.append(f"Mesh is NOT watertight ({quality.open_boundary_edges} open boundary edges).")
    if quality.non_manifold_edges > 0:
        warnings.append(f"Found {quality.non_manifold_edges} non-manifold edges; mesh cleaning recommended.")
    if quality.degenerate_faces > 0:
        warnings.append(f"Found {quality.degenerate_faces} zero-area / degenerate triangles.")
    if not quality.is_winding_consistent:
        warnings.append("Triangle winding / normals are inconsistent; repair normals before slicing.")

    plane_frac = sum(h.area_fraction for h in hints if h.kind == "plane")
    cyl_frac = sum(h.area_fraction for h in hints if h.kind == "cylinder_candidate")
    if plane_frac > 0.65:
        strategy = "Parametric / Planar-Extrude First + Section Verification"
    elif plane_frac + cyl_frac > 0.55:
        strategy = "Hybrid Primitive Fitting (Planes/Cylinders) + Section Loft"
    else:
        strategy = "Adaptive Curvature Sectioning + B-Spline Loft/Boundary Surfaces"

    report = MeshAnalysisReport(
        source_mesh_path=str(source_mesh_path),
        unit=LengthUnit.MM,
        vertex_count=int(len(topo_mesh.vertices)),
        triangle_count=int(len(mesh.faces)),
        surface_area_mm2=float(topo_mesh.area),
        volume_mm3=vol,
        bounding_box=bbox,
        quality=quality,
        curvature_summary=curv,
        primitive_hints=hints,
        recommended_strategy=strategy,
        warnings=warnings,
    )

    if workspace is not None:
        out = workspace.subdir("03_Analysis") / "analysis_report.json"
        out.write_text(report.model_dump_json(indent=2), encoding="utf-8")
        workspace.update_artifact("analysis_report", str(out))
        workspace.log_event(
            "analyze",
            "ok",
            {
                "triangles": report.triangle_count,
                "watertight": quality.is_watertight,
                "strategy": strategy,
            },
        )
    return report
