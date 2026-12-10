"""System 03 — Mesh Preparation (Non-Destructive).

Cleans duplicate vertices, degenerate/duplicate triangles, tiny stray noise
components, repairs normals/holes, optionally simplifies, and aligns the mesh
to CAD-friendly principal axes while keeping 01_Original_Mesh untouched.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import numpy as np
import trimesh

from .analyzer import compute_bounding_box
from .models import MeshPrepReport, ToleranceProfile
from .project import ProjectWorkspace


def _plane_normal_from_largest_flat(mesh: trimesh.Trimesh) -> np.ndarray | None:
    """Estimate dominant truly-planar face normal weighted by face area."""
    if len(mesh.faces) == 0:
        return None
    normals = mesh.face_normals
    areas = mesh.area_faces
    # Quantize normals to ~0.7-degree bins so gently curved skins aren't mistaken for flat bases
    bins = np.round(normals * 80.0).astype(int)
    unique_bins, inverse = np.unique(bins, axis=0, return_inverse=True)
    bin_areas = np.bincount(inverse, weights=areas)
    best_idx = int(np.argmax(bin_areas))
    if float(bin_areas[best_idx] / (np.sum(areas) + 1e-12)) < 0.05:
        return None
    mask = inverse == best_idx
    mean_n = np.sum(normals[mask] * areas[mask, None], axis=0)
    norm_len = float(np.linalg.norm(mean_n))
    return mean_n / norm_len if norm_len > 1e-9 else None


def _rotation_between_vectors(v_from: np.ndarray, v_to: np.ndarray) -> np.ndarray:
    """Return 3x3 rotation matrix aligning unit vector v_from onto v_to."""
    a = v_from / (np.linalg.norm(v_from) + 1e-12)
    b = v_to / (np.linalg.norm(v_to) + 1e-12)
    c = float(np.dot(a, b))
    if c > 1.0 - 1e-9:
        return np.eye(3)
    if c < -1.0 + 1e-9:
        ortho = np.array([1.0, 0.0, 0.0]) if abs(a[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
        axis = np.cross(a, ortho)
        axis /= np.linalg.norm(axis)
        return trimesh.transformations.rotation_matrix(np.pi, axis)[:3, :3]
    v = np.cross(a, b)
    s = float(np.linalg.norm(v))
    vx = np.array([[0.0, -v[2], v[1]], [v[2], 0.0, -v[0]], [-v[1], v[0], 0.0]])
    return np.eye(3) + vx + (vx @ vx) * ((1.0 - c) / (s * s))


def compute_alignment_transform(
    mesh: trimesh.Trimesh,
    method: Literal["none", "pca", "z_up_pca", "custom_matrix"] = "pca",
    seat_on_z0: bool = True,
    custom_matrix: np.ndarray | None = None,
) -> np.ndarray:
    """Compute a deterministic 4x4 alignment transform matrix (in mm)."""
    T = np.eye(4, dtype=float)
    if method == "none":
        return T

    if method == "custom_matrix":
        if custom_matrix is None or custom_matrix.shape != (4, 4):
            raise ValueError("custom_matrix must be a 4x4 numpy array.")
        return custom_matrix.copy()

    verts = mesh.vertices
    center = np.mean(verts, axis=0)
    centered = verts - center

    if method == "z_up_pca":
        z_dir = _plane_normal_from_largest_flat(mesh)
        if z_dir is not None:
            # Prefer pointing largest flat face downward (-Z) so part sits upright on Z=0
            z_target = np.array([0.0, 0.0, -1.0])
            R1 = _rotation_between_vectors(z_dir, z_target)
            rot_pts = (R1 @ centered.T).T
            cov_xy = np.cov(rot_pts[:, :2].T)
            eigvals, eigvecs = np.linalg.eigh(cov_xy)
            major_xy = eigvecs[:, int(np.argmax(eigvals))]
            angle = -float(np.arctan2(major_xy[1], major_xy[0]))
            ca, sa = np.cos(angle), np.sin(angle)
            R2 = np.array([[ca, -sa, 0.0], [sa, ca, 0.0], [0.0, 0.0, 1.0]])
            R = R2 @ R1
        else:
            method = "pca"

    if method == "pca":
        cov = np.cov(centered.T)
        eigvals, eigvecs = np.linalg.eigh(cov)
        order = np.argsort(eigvals)[::-1]  # largest variance -> X, mid -> Y, smallest -> Z
        R = eigvecs[:, order].T
        if np.linalg.det(R) < 0:
            R[2, :] *= -1.0

    T[:3, :3] = R
    T[:3, 3] = -(R @ center)

    if seat_on_z0:
        transformed = (R @ verts.T).T + T[:3, 3]
        min_z = float(np.min(transformed[:, 2]))
        T[2, 3] -= min_z
    return T


def _clamp_scanner_outliers(mesh: trimesh.Trimesh) -> int:
    """Pull isolated 3D-scanner spike vertices back toward local 1-ring plane."""
    if len(mesh.vertices) < 12:
        return 0
    neighbors = mesh.vertex_neighbors
    verts = mesh.vertices
    offsets = np.zeros(len(verts), dtype=float)
    centroids = verts.copy()
    for i, nbrs in enumerate(neighbors):
        if len(nbrs) >= 3:
            c = np.mean(verts[nbrs], axis=0)
            centroids[i] = c
            offsets[i] = float(np.linalg.norm(verts[i] - c))
    med = float(np.median(offsets))
    p95 = float(np.percentile(offsets, 95))
    thresh = max(p95 * 1.5, med * 3.0, 1e-4)
    spikes = np.where(offsets > thresh)[0]
    if len(spikes) > 0:
        verts[spikes] = 0.25 * verts[spikes] + 0.75 * centroids[spikes]
    return int(len(spikes))


def _taubin_smooth_preserve_boundaries(mesh: trimesh.Trimesh, iterations: int) -> None:
    """Smooth 3D scan noise without shrinking open boundary edge rims."""
    if iterations <= 0 or len(mesh.faces) == 0:
        return
    _clamp_scanner_outliers(mesh)

    edges = mesh.edges_sorted
    uniq_edges, counts = np.unique(edges, axis=0, return_counts=True)
    boundary_verts = np.unique(uniq_edges[counts == 1].ravel())
    saved_boundary = mesh.vertices[boundary_verts].copy() if len(boundary_verts) > 0 else None

    trimesh.smoothing.filter_taubin(mesh, lamb=0.5, nu=-0.53, iterations=iterations)

    if saved_boundary is not None and len(boundary_verts) > 0:
        # Gentle tangential smoothing along boundary chain for high-noise scans while keeping corners
        if iterations >= 4 and len(boundary_verts) >= 6:
            b_set = set(int(v) for v in boundary_verts)
            b_adj: dict[int, list[int]] = {int(v): [] for v in boundary_verts}
            for u, w in uniq_edges[counts == 1]:
                iu, iw = int(u), int(w)
                if iu in b_set and iw in b_set:
                    b_adj[iu].append(iw)
                    b_adj[iw].append(iu)
            b_pts = saved_boundary.copy()
            idx_map = {int(v): k for k, v in enumerate(boundary_verts)}
            for _ in range(min(3, iterations // 2)):
                next_pts = b_pts.copy()
                for v_id, nbrs in b_adj.items():
                    if len(nbrs) == 2:
                        p_prev = b_pts[idx_map[nbrs[0]]]
                        p_curr = b_pts[idx_map[v_id]]
                        p_next = b_pts[idx_map[nbrs[1]]]
                        v1 = p_curr - p_prev
                        v2 = p_next - p_curr
                        n1, n2 = np.linalg.norm(v1), np.linalg.norm(v2)
                        if n1 > 1e-6 and n2 > 1e-6:
                            cos_a = float(np.dot(v1, v2) / (n1 * n2))
                            # Preserve sharp corners (> 40 deg bend)
                            if cos_a > np.cos(np.radians(40.0)):
                                next_pts[idx_map[v_id]] = 0.5 * p_curr + 0.25 * (p_prev + p_next)
                b_pts = next_pts
            mesh.vertices[boundary_verts] = b_pts
        else:
            mesh.vertices[boundary_verts] = saved_boundary


DEFAULT_AUTO_DECIMATE_THRESHOLD = 60_000
DEFAULT_AUTO_DECIMATE_TARGET = 50_000


def prepare_mesh(
    mesh: trimesh.Trimesh,
    original_mesh_path: str | Path,
    workspace: ProjectWorkspace,
    tolerances: ToleranceProfile | None = None,
    alignment: Literal["none", "pca", "z_up_pca", "custom_matrix"] = "pca",
    seat_on_z0: bool = True,
    fill_holes: bool = True,
    smooth_iterations: int = 0,
    target_faces: int | None = None,
    auto_decimate: bool = True,
    min_component_ratio: float = 0.015,
    custom_matrix: np.ndarray | None = None,
) -> tuple[trimesh.Trimesh, MeshPrepReport]:
    """Clean, repair, optionally simplify, and align a copy of the mesh."""
    _ = tolerances or ToleranceProfile()
    cleaned_dir = workspace.subdir("02_Cleaned_Mesh")

    work = mesh.copy()
    v_before = int(len(work.vertices))
    f_before = int(len(work.faces))

    # 1. Remove duplicate vertices and degenerate / duplicate faces
    work.merge_vertices(merge_tex=True, merge_norm=True)
    v_after_merge = int(len(work.vertices))
    dup_removed = max(0, v_before - v_after_merge)

    valid_mask = work.nondegenerate_faces()
    degen_removed = int(np.sum(~valid_mask))
    if degen_removed > 0:
        work.update_faces(valid_mask)

    unique_mask = work.unique_faces()
    if int(np.sum(~unique_mask)) > 0:
        work.update_faces(unique_mask)

    work.remove_unreferenced_vertices()

    # 2. Remove tiny isolated disconnected noise shells
    small_removed = 0
    try:
        parts = work.split(only_watertight=False)
        if len(parts) > 1:
            total_f = len(work.faces)
            kept = [
                p
                for p in parts
                if len(p.faces) >= max(10, int(total_f * min_component_ratio))
            ]
            if kept and len(kept) < len(parts):
                small_removed = len(parts) - len(kept)
                work = trimesh.util.concatenate(kept)
    except Exception:
        pass

    # 3. Repair normals & small holes
    normals_fixed = False
    try:
        work.fix_normals()
        normals_fixed = True
    except Exception:
        pass

    holes_filled = 0
    if fill_holes and not work.is_watertight:
        before_open = int(np.sum(np.unique(work.edges_sorted, axis=0, return_counts=True)[1] == 1))
        try:
            work.fill_holes()
            after_open = int(np.sum(np.unique(work.edges_sorted, axis=0, return_counts=True)[1] == 1))
            if after_open < before_open:
                holes_filled = before_open - after_open
        except Exception:
            pass

    # 4. Feature-preserving quadric simplification (auto-decimate huge scans before smoothing)
    resolved_target: int | None = None
    if target_faces is not None:
        if target_faces >= 100 and target_faces < len(work.faces):
            resolved_target = int(target_faces)
    elif auto_decimate and len(work.faces) > DEFAULT_AUTO_DECIMATE_THRESHOLD:
        resolved_target = DEFAULT_AUTO_DECIMATE_TARGET

    decimated = False
    target_faces_applied: int | None = None
    if resolved_target is not None and resolved_target < len(work.faces):
        try:
            faces_pre_decimate = int(len(work.faces))
            work = work.simplify_quadric_decimation(face_count=resolved_target)
            work.remove_unreferenced_vertices()
            work.fix_normals()
            if len(work.faces) < faces_pre_decimate:
                decimated = True
                target_faces_applied = resolved_target
        except Exception:
            pass

    # 5. Volume-preserving Taubin scan-noise smoothing (pins open boundary edges)
    if smooth_iterations > 0:
        try:
            _taubin_smooth_preserve_boundaries(work, smooth_iterations)
            work.fix_normals()
        except Exception:
            pass

    cleaned_path = cleaned_dir / "cleaned_mesh.stl"
    work.export(str(cleaned_path))

    # 5. Alignment
    T = compute_alignment_transform(
        work,
        method=alignment,
        seat_on_z0=seat_on_z0,
        custom_matrix=custom_matrix,
    )
    aligned = work.copy()
    if not np.allclose(T, np.eye(4)):
        aligned.apply_transform(T)

    aligned_path = cleaned_dir / "aligned_mesh.stl"
    aligned.export(str(aligned_path))

    bbox_after = compute_bounding_box(aligned)
    report = MeshPrepReport(
        original_mesh_path=str(original_mesh_path),
        cleaned_mesh_path=str(cleaned_path),
        aligned_mesh_path=str(aligned_path),
        vertices_before=v_before,
        vertices_after=int(len(aligned.vertices)),
        faces_before=f_before,
        faces_after=int(len(aligned.faces)),
        duplicate_vertices_removed=dup_removed,
        degenerate_faces_removed=degen_removed,
        small_components_removed=small_removed,
        normals_fixed=normals_fixed,
        holes_filled=holes_filled,
        smooth_iterations=smooth_iterations,
        decimated=decimated,
        target_faces_applied=target_faces_applied,
        alignment_method=alignment,
        alignment_matrix_4x4=[[float(x) for x in row] for row in T],
        bounding_box_after_mm=bbox_after,
    )

    rep_path = cleaned_dir / "prep_report.json"
    rep_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    workspace.update_artifact("cleaned_mesh", str(cleaned_path))
    workspace.update_artifact("aligned_mesh", str(aligned_path))
    workspace.update_artifact("prep_report", str(rep_path))
    workspace.save_checkpoint(
        "prepare",
        {
            "alignment": alignment,
            "seat_on_z0": seat_on_z0,
            "fill_holes": fill_holes,
            "smooth_iterations": smooth_iterations,
            "decimated": decimated,
            "target_faces_applied": target_faces_applied,
            "aligned_mesh_path": str(aligned_path),
        },
    )
    workspace.log_event(
        "prepare",
        "ok",
        {
            "faces_before": f_before,
            "faces_after": report.faces_after,
            "decimated": decimated,
            "alignment": alignment,
        },
    )
    return aligned, report
