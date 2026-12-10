"""System 05 — Reference Generator (Sections, Contours, B-Splines & Circles).

Extracts uniform or curvature-adaptive cross-sections from a triangle mesh,
stitches raw intersection segments into ordered closed/open contours, detects
exact circles within engineering tolerance, and fits smooth B-spline curves
ready for SOLIDWORKS 2D/3D sketch and reference curve automation.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import networkx as nx
import numpy as np
import trimesh
from scipy.interpolate import splprep, splev
from scipy.spatial import cKDTree

from .models import ReferenceCurveSet, SectionCurve2D, ToleranceProfile
from .project import ProjectWorkspace

AXIS_BASIS: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]] = {
    # normal, u_axis, v_axis matching SOLIDWORKS standard plane orientations:
    # Right Plane (+X normal), Top Plane (+Y normal), Front Plane (+Z normal)
    "X": (
        np.array([1.0, 0.0, 0.0]),
        np.array([0.0, 0.0, -1.0]),
        np.array([0.0, 1.0, 0.0]),
    ),
    "Y": (
        np.array([0.0, 1.0, 0.0]),
        np.array([1.0, 0.0, 0.0]),
        np.array([0.0, 0.0, -1.0]),
    ),
    "Z": (
        np.array([0.0, 0.0, 1.0]),
        np.array([1.0, 0.0, 0.0]),
        np.array([0.0, 1.0, 0.0]),
    ),
}


def recommend_section_axis(mesh: trimesh.Trimesh) -> Literal["X", "Y", "Z"]:
    """Pick the axis with the longest bounding-box span as the default Loft axis."""
    dims = mesh.bounds[1] - mesh.bounds[0]
    idx = int(np.argmax(dims))
    return ("X", "Y", "Z")[idx]  # type: ignore[return-value]


def compute_plane_offsets(
    mesh: trimesh.Trimesh,
    axis: Literal["X", "Y", "Z"] = "Z",
    num_sections: int = 10,
    strategy: Literal["uniform", "adaptive"] = "adaptive",
    end_margin_fraction: float = 0.003,
) -> list[float]:
    """Compute section plane positions (mm) along the requested world axis."""
    if num_sections < 2:
        raise ValueError("num_sections must be >= 2.")

    ax_idx = {"X": 0, "Y": 1, "Z": 2}[axis]
    bmin, bmax = mesh.bounds
    lo = float(bmin[ax_idx])
    hi = float(bmax[ax_idx])
    span = hi - lo
    if span <= 1e-6:
        raise ValueError(f"Mesh has zero span along {axis} axis.")

    margin = span * end_margin_fraction
    start = lo + margin
    end = hi - margin

    if strategy == "uniform":
        return [float(v) for v in np.linspace(start, end, num_sections)]

    # Adaptive complexity-driven placement:
    # Combine axial dihedral curvature density + cross-sectional span change
    n_bins = max(40, num_sections * 5)
    edges = np.linspace(start, end, n_bins + 1)
    mids = 0.5 * (edges[:-1] + edges[1:])
    normal, _, _ = AXIS_BASIS[axis]

    # Signal 1: mesh dihedral angle energy in each slab
    centers_ax = mesh.triangles_center[:, ax_idx]
    adj = mesh.face_adjacency
    angles = mesh.face_adjacency_angles
    slab_curv = np.zeros(n_bins, dtype=float)
    if len(adj) > 0:
        adj_ax = 0.5 * (centers_ax[adj[:, 0]] + centers_ax[adj[:, 1]])
        bin_idx = np.clip(np.searchsorted(edges, adj_ax, side="right") - 1, 0, n_bins - 1)
        np.add.at(slab_curv, bin_idx, angles ** 2)
    if np.max(slab_curv) > 0:
        slab_curv = slab_curv / (np.max(slab_curv) + 1e-12)

    # Signal 2: cross-sectional segment count / total perimeter variation across probe slices
    probe_lengths = np.zeros(n_bins, dtype=float)
    for idx, z_val in enumerate(mids):
        origin = normal * float(z_val)
        segs = trimesh.intersections.mesh_plane(mesh, normal, origin)
        if len(segs) > 0:
            probe_lengths[idx] = float(np.sum(np.linalg.norm(segs[:, 1] - segs[:, 0], axis=1)))
    grad = np.abs(np.gradient(probe_lengths))
    if np.max(grad) > 0:
        grad = grad / (np.max(grad) + 1e-12)

    # Baseline floor ensures flat regions still retain minimum structural support
    density = 0.20 + 0.45 * slab_curv + 0.35 * grad
    cdf = np.concatenate([[0.0], np.cumsum(density)])
    cdf /= cdf[-1]

    quantiles = np.linspace(0.0, 1.0, num_sections)
    offsets = np.interp(quantiles, cdf, edges)
    return [float(v) for v in offsets]


def _stitch_segments_2d(
    segments_2d: np.ndarray,
    merge_tol_mm: float,
    min_length_mm: float = 0.5,
) -> list[tuple[np.ndarray, bool]]:
    """Stitch unordered 2D line segments into ordered closed/open polylines."""
    if len(segments_2d) == 0:
        return []

    pts = segments_2d.reshape(-1, 2)
    tree = cKDTree(pts)
    clusters = tree.query_ball_tree(tree, r=max(merge_tol_mm, 1e-6))

    parent = list(range(len(pts)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for i, nbrs in enumerate(clusters):
        for j in nbrs:
            if j > i:
                union(i, j)

    roots = [find(i) for i in range(len(pts))]
    unique_roots, inverse = np.unique(roots, return_inverse=True)

    # Compute cluster centroids
    node_coords = np.zeros((len(unique_roots), 2), dtype=float)
    counts = np.bincount(inverse)
    np.add.at(node_coords, inverse, pts)
    node_coords /= counts[:, None]

    G = nx.Graph()
    for node_id in range(len(unique_roots)):
        G.add_node(node_id)

    for seg_idx in range(len(segments_2d)):
        u = int(inverse[2 * seg_idx])
        v = int(inverse[2 * seg_idx + 1])
        if u != v:
            G.add_edge(u, v)

    contours: list[tuple[np.ndarray, bool]] = []
    visited_edges: set[tuple[int, int]] = set()

    def edge_key(a: int, b: int) -> tuple[int, int]:
        return (a, b) if a < b else (b, a)

    for comp_nodes in nx.connected_components(G):
        sub = G.subgraph(comp_nodes)
        if sub.number_of_edges() == 0:
            continue

        # Walk chains starting from odd-degree vertices first (open contours), then closed loops
        odd_nodes = [n for n, d in sub.degree() if d % 2 == 1]
        start_candidates = odd_nodes if odd_nodes else sorted(comp_nodes)

        for start in start_candidates:
            for nbr in list(sub.neighbors(start)):
                ek = edge_key(start, nbr)
                if ek in visited_edges:
                    continue
                path = [start, nbr]
                visited_edges.add(ek)
                prev, cur = start, nbr
                while True:
                    next_candidates = [
                        w
                        for w in sub.neighbors(cur)
                        if w != prev and edge_key(cur, w) not in visited_edges
                    ]
                    if not next_candidates:
                        # Check if loop closes back onto start
                        if len(path) >= 3 and sub.has_edge(cur, start) and edge_key(cur, start) not in visited_edges:
                            visited_edges.add(edge_key(cur, start))
                            path.append(start)
                        break
                    nxt = next_candidates[0]
                    visited_edges.add(edge_key(cur, nxt))
                    path.append(nxt)
                    if nxt == start:
                        break
                    prev, cur = cur, nxt

                is_closed = len(path) >= 4 and path[0] == path[-1]
                coords = node_coords[path[:-1] if is_closed else path]
                if len(coords) < (3 if is_closed else 2):
                    continue

                # Compute arc length
                diffs = np.diff(
                    np.vstack([coords, coords[0]]) if is_closed else coords, axis=0
                )
                length = float(np.sum(np.linalg.norm(diffs, axis=1)))
                if length < min_length_mm:
                    continue

                # Normalize closed loop orientation to CCW
                if is_closed:
                    x, y = coords[:, 0], coords[:, 1]
                    signed_area = 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))
                    if signed_area < 0:
                        coords = coords[::-1]

                contours.append((coords, is_closed))

    # Largest contours first
    contours.sort(
        key=lambda item: float(
            np.sum(
                np.linalg.norm(
                    np.diff(np.vstack([item[0], item[0][0]]) if item[1] else item[0], axis=0),
                    axis=1,
                )
            )
        ),
        reverse=True,
    )
    return contours


def _align_contour_to_reference(
    pts_2d: np.ndarray,
    is_closed: bool,
    ref_pts_2d: np.ndarray | None,
) -> np.ndarray:
    """Align contour direction (open) or seam start index (closed) to prevent Loft twist."""
    if len(pts_2d) < 2:
        return pts_2d

    if is_closed:
        if ref_pts_2d is None or len(ref_pts_2d) == 0:
            # Canonical deterministic start: minimum-U vertex
            start_idx = int(np.argmin(pts_2d[:, 0]))
        else:
            ref_start = ref_pts_2d[0]
            start_idx = int(np.argmin(np.linalg.norm(pts_2d - ref_start, axis=1)))
        return np.roll(pts_2d, -start_idx, axis=0)

    # Open contour: orient start->end consistently with previous plane's contour
    if ref_pts_2d is None or len(ref_pts_2d) < 2:
        if pts_2d[-1, 0] < pts_2d[0, 0]:
            return pts_2d[::-1].copy()
        return pts_2d

    fwd_cost = float(
        np.linalg.norm(pts_2d[0] - ref_pts_2d[0])
        + np.linalg.norm(pts_2d[-1] - ref_pts_2d[-1])
    )
    rev_cost = float(
        np.linalg.norm(pts_2d[-1] - ref_pts_2d[0])
        + np.linalg.norm(pts_2d[0] - ref_pts_2d[-1])
    )
    if rev_cost < fwd_cost:
        return pts_2d[::-1].copy()
    return pts_2d


def _try_fit_circle(
    pts_2d: np.ndarray,
    is_closed: bool,
    tol_mm: float,
) -> tuple[bool, tuple[float, float] | None, float | None, float | None]:
    """Detect if a closed 2D contour is a circle within tolerance."""
    if not is_closed or len(pts_2d) < 8:
        return False, None, None, None

    A = np.column_stack([2.0 * pts_2d[:, 0], 2.0 * pts_2d[:, 1], np.ones(len(pts_2d))])
    b = pts_2d[:, 0] ** 2 + pts_2d[:, 1] ** 2
    try:
        sol, *_ = np.linalg.lstsq(A, b, rcond=None)
    except Exception:
        return False, None, None, None
    cx, cy, c0 = float(sol[0]), float(sol[1]), float(sol[2])
    r_sq = c0 + cx * cx + cy * cy
    if r_sq <= 1e-6:
        return False, None, None, None
    radius = float(np.sqrt(r_sq))
    radii = np.linalg.norm(pts_2d - np.array([cx, cy]), axis=1)
    err = np.abs(radii - radius)
    rmse = float(np.sqrt(np.mean(err ** 2)))
    max_err = float(np.max(err))

    # Verify full angular span around center (at least 300 degrees)
    angles = np.sort(np.arctan2(pts_2d[:, 1] - cy, pts_2d[:, 0] - cx))
    gaps = np.diff(np.concatenate([angles, [angles[0] + 2.0 * np.pi]]))
    max_gap = float(np.max(gaps))

    if max_err <= max(tol_mm * 2.0, radius * 0.01) and max_gap < np.radians(60.0):
        return True, (cx, cy), radius, rmse
    return False, None, None, None


def _resample_and_fit_spline(
    pts_2d: np.ndarray,
    is_closed: bool,
    tol_mm: float,
    max_points: int = 48,
) -> tuple[np.ndarray, int, list[float], list[tuple[float, float]], float, float]:
    """Resample contour and fit a smooth B-spline, returning sampled pts and B-spline params."""
    closed_pts = np.vstack([pts_2d, pts_2d[0]]) if is_closed else pts_2d
    seg_lens = np.linalg.norm(np.diff(closed_pts, axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg_lens)])
    total_len = float(cum[-1])

    # Remove zero-length consecutive duplicates
    keep = np.concatenate([[True], seg_lens > 1e-7])
    clean_pts = closed_pts[keep]
    if is_closed and len(clean_pts) > 3:
        # Remove closing point for periodic splprep unless open
        pass

    target_n = int(np.clip(np.ceil(total_len / max(tol_mm * 15.0, 0.5)), 12, max_points))

    if len(clean_pts) < 4:
        return pts_2d, 1, [], [(float(p[0]), float(p[1])) for p in pts_2d], total_len, 0.0

    # Arc-length parameterization before smoothing spline
    unique_u = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(clean_pts, axis=0), axis=1))])
    if unique_u[-1] <= 1e-7:
        return pts_2d, 1, [], [(float(p[0]), float(p[1])) for p in pts_2d], total_len, 0.0
    unique_u /= unique_u[-1]

    # Resample uniformly along polyline first so noisy dense scan triangles don't skew spline knots
    dense_n = min(max(len(clean_pts), 64), 240)
    u_dense = np.linspace(0.0, 1.0, dense_n, endpoint=not is_closed)
    x_dense = np.interp(u_dense, unique_u, clean_pts[:, 0])
    y_dense = np.interp(u_dense, unique_u, clean_pts[:, 1])
    if is_closed:
        x_dense = np.append(x_dense, x_dense[0])
        y_dense = np.append(y_dense, y_dense[0])

    s_val = len(x_dense) * ((tol_mm * 0.6) ** 2)
    try:
        k = min(3, len(x_dense) - 1)
        tck, _ = splprep([x_dense, y_dense], s=s_val, k=k, per=1 if is_closed else 0)
        u_out = np.linspace(0.0, 1.0, target_n, endpoint=not is_closed)
        sx, sy = splev(u_out, tck)
        sampled_2d = np.column_stack([sx, sy])

        # Evaluate fit error against the actual contour polyline segments (not just vertices)
        u_eval = np.linspace(0.0, 1.0, len(x_dense))
        ex, ey = splev(u_eval, tck)
        eval_pts = np.column_stack([ex, ey])
        try:
            from shapely import LineString, points as shp_points

            ref_line = LineString(closed_pts if is_closed else pts_2d)
            max_err = float(np.max(ref_line.distance(shp_points(eval_pts))))
        except Exception:
            tree = cKDTree(pts_2d)
            dists, _ = tree.query(eval_pts)
            max_err = float(np.max(dists))

        knots = [float(kv) for kv in tck[0]]
        ctrl_2d = [(float(cx), float(cy)) for cx, cy in zip(tck[1][0], tck[1][1])]
        degree = int(tck[2])
        return sampled_2d, degree, knots, ctrl_2d, total_len, max_err
    except Exception:
        # Fallback to arc-length resampled polyline
        u_out = np.linspace(0.0, 1.0, min(target_n, len(clean_pts)), endpoint=not is_closed)
        sx = np.interp(u_out, unique_u, clean_pts[:, 0])
        sy = np.interp(u_out, unique_u, clean_pts[:, 1])
        sampled_2d = np.column_stack([sx, sy])
        return sampled_2d, 1, [], [(float(p[0]), float(p[1])) for p in sampled_2d], total_len, 0.0


def _build_orthonormal_frame(normal: np.ndarray, hint_up: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return unit (normal, u_axis, v_axis) right-handed frame."""
    n = normal / (np.linalg.norm(normal) + 1e-12)
    ref = hint_up if hint_up is not None else np.array([0.0, 0.0, 1.0])
    if abs(float(np.dot(n, ref))) > 0.92:
        ref = np.array([0.0, 1.0, 0.0]) if abs(n[1]) < 0.9 else np.array([1.0, 0.0, 0.0])
    u = np.cross(ref, n)
    u /= np.linalg.norm(u) + 1e-12
    v = np.cross(n, u)
    v /= np.linalg.norm(v) + 1e-12
    return n, u, v


def compute_spine_planes(
    mesh: trimesh.Trimesh,
    num_sections: int = 10,
    end_margin_fraction: float = 0.005,
) -> list[tuple[float, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray | None]]:
    """Compute custom curved/radial section planes along a mesh's arch or centerline spine.

    Returns list of (param_value, origin_mm, normal, u_axis, v_axis, radial_filter_dir_or_None).
    """
    if num_sections < 2:
        raise ValueError("num_sections must be >= 2.")

    verts = mesh.vertices
    bmin, bmax = mesh.bounds
    dims = bmax - bmin
    order = np.argsort(dims)[::-1]
    ax0, ax1, ax2 = int(order[0]), int(order[1]), int(order[2])

    # Bin along longest axis (ax0) to estimate centerline spine in 3D
    lo0, hi0 = float(bmin[ax0]), float(bmax[ax0])
    n_slabs = 20
    edges = np.linspace(lo0, hi0, n_slabs + 1)
    slab_pts: list[np.ndarray] = []
    for k in range(n_slabs):
        mask = (verts[:, ax0] >= edges[k]) & (verts[:, ax0] <= edges[k + 1])
        if np.sum(mask) >= 3:
            slab_pts.append(np.mean(verts[mask], axis=0))

    # Check if the part forms a U-arch in the (ax0, ax1) plane
    if len(slab_pts) >= 6:
        sp = np.asarray(slab_pts, dtype=float)
        uv = sp[:, [ax0, ax1]]
        A = np.column_stack([2.0 * uv[:, 0], 2.0 * uv[:, 1], np.ones(len(uv))])
        b_vec = uv[:, 0] ** 2 + uv[:, 1] ** 2
        try:
            sol, *_ = np.linalg.lstsq(A, b_vec, rcond=None)
            cx, cy, c0 = float(sol[0]), float(sol[1]), float(sol[2])
            r_sq = c0 + cx * cx + cy * cy
            if r_sq > 1.0:
                rad = float(np.sqrt(r_sq))
                radii = np.linalg.norm(uv - np.array([cx, cy]), axis=1)
                rad_rmse = float(np.sqrt(np.mean((radii - rad) ** 2)))
                angles = np.unwrap(np.arctan2(uv[:, 1] - cy, uv[:, 0] - cx))
                ang_span = float(np.max(angles) - np.min(angles))
                # If deep curved arch (> 65 deg bend and reasonable circular fit), use radial fan planes
                if ang_span > np.radians(65.0) and rad_rmse < 0.25 * rad:
                    # Compute exact vertex angular bounds around (cx, cy)
                    v_angles = np.arctan2(verts[:, ax1] - cy, verts[:, ax0] - cx)
                    mid_ang = float(np.mean(angles))
                    # Unwrap vertex angles relative to mid_ang
                    rel_ang = (v_angles - mid_ang + np.pi) % (2.0 * np.pi) - np.pi
                    th_min = mid_ang + float(np.min(rel_ang))
                    th_max = mid_ang + float(np.max(rel_ang))
                    th_span = th_max - th_min
                    margin = th_span * end_margin_fraction
                    thetas = np.linspace(th_min + margin, th_max - margin, num_sections)

                    center_3d = np.mean(verts, axis=0)
                    center_3d[ax0] = cx
                    center_3d[ax1] = cy
                    up_hint = np.zeros(3, dtype=float)
                    up_hint[ax2] = 1.0

                    planes_out = []
                    for th in thetas:
                        r_dir = np.zeros(3, dtype=float)
                        r_dir[ax0] = np.cos(th)
                        r_dir[ax1] = np.sin(th)
                        n_vec = np.zeros(3, dtype=float)
                        n_vec[ax0] = -np.sin(th)
                        n_vec[ax1] = np.cos(th)
                        n_u, u_ax, v_ax = _build_orthonormal_frame(n_vec, hint_up=up_hint)
                        origin = center_3d + r_dir * rad
                        planes_out.append((float(np.degrees(th)), origin, n_u, u_ax, v_ax, r_dir))
                    return planes_out
        except Exception:
            pass

    # Fallback: smooth 3D centerline spine perpendicular planes (swept wings/spoilers)
    if len(slab_pts) < 4:
        # Straight along longest axis
        ax_name = ("X", "Y", "Z")[ax0]
        offsets = compute_plane_offsets(mesh, axis=ax_name, num_sections=num_sections, strategy="adaptive")  # type: ignore[arg-type]
        n_ax, u_ax, v_ax = AXIS_BASIS[ax_name]
        return [(off, n_ax * off, n_ax, u_ax, v_ax, None) for off in offsets]

    sp = np.asarray(slab_pts, dtype=float)
    tck, _ = splprep([sp[:, 0], sp[:, 1], sp[:, 2]], s=len(sp) * 2.0, k=min(3, len(sp) - 1))
    ts = np.linspace(end_margin_fraction, 1.0 - end_margin_fraction, num_sections)
    px, py, pz = splev(ts, tck)
    dx, dy, dz = splev(ts, tck, der=1)
    up_hint = np.zeros(3, dtype=float)
    up_hint[ax2] = 1.0

    planes_out = []
    for idx in range(num_sections):
        origin = np.array([px[idx], py[idx], pz[idx]], dtype=float)
        tang = np.array([dx[idx], dy[idx], dz[idx]], dtype=float)
        n_u, u_ax, v_ax = _build_orthonormal_frame(tang, hint_up=up_hint)
        planes_out.append((float(origin[ax0]), origin, n_u, u_ax, v_ax, None))
    return planes_out


def generate_reference_curves(
    mesh: trimesh.Trimesh,
    source_mesh_path: str | Path,
    workspace: ProjectWorkspace | None = None,
    axis: Literal["X", "Y", "Z", "SPINE"] = "Z",
    num_sections: int = 10,
    strategy: Literal["uniform", "adaptive"] = "adaptive",
    tolerances: ToleranceProfile | None = None,
    max_points_per_curve: int = 48,
    fit_circles: bool = True,
) -> ReferenceCurveSet:
    """Slice mesh along axis (or curved SPINE) and produce fitted 2D/3D section curves."""
    tol = tolerances or ToleranceProfile()

    if axis == "SPINE":
        spine_planes = compute_spine_planes(mesh, num_sections=num_sections)
        plane_specs: list[tuple[str, float, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray | None]] = [
            (f"REF_PLANE_SPINE_{i:03d}", param, origin, n_vec, u_ax, v_ax, r_filt)
            for i, (param, origin, n_vec, u_ax, v_ax, r_filt) in enumerate(spine_planes, start=1)
        ]
        offsets = [p[1] for p in plane_specs]
    else:
        offsets = compute_plane_offsets(
            mesh,
            axis=axis,
            num_sections=num_sections,
            strategy=strategy,
        )
        normal, u_axis, v_axis = AXIS_BASIS[axis]
        plane_specs = [
            (f"REF_PLANE_{axis}_{i:03d}", float(off), normal * float(off), normal, u_axis, v_axis, None)
            for i, off in enumerate(offsets, start=1)
        ]

    curves: list[SectionCurve2D] = []
    prev_primary_pts_2d: np.ndarray | None = None
    for p_idx, (plane_name, offset, plane_origin, normal, u_axis, v_axis, radial_dir) in enumerate(plane_specs, start=1):
        segs_3d = trimesh.intersections.mesh_plane(mesh, normal, plane_origin)
        if len(segs_3d) == 0:
            continue

        if radial_dir is not None:
            # Keep only segments on the forward half-plane of the radial ray
            mids = 0.5 * (segs_3d[:, 0] + segs_3d[:, 1])
            keep_ray = ((mids - plane_origin) @ radial_dir) > -0.5 * np.linalg.norm(
                np.max(mesh.bounds[1] - mesh.bounds[0])
            )
            # Filter relative to arch center (plane_origin already lies at radius r from center)
            # Use dot with radial_dir relative to arch center: center = plane_origin - radial_dir * r_est
            # Better: keep segments whose projection onto radial_dir is >= -0.35 * span_max
            proj_r = (mids - plane_origin) @ radial_dir
            segs_3d = segs_3d[proj_r >= -0.35 * float(np.max(mesh.bounds[1] - mesh.bounds[0]))]
            if len(segs_3d) == 0:
                continue

        # Project 3D segments to local plane (u, v) coordinates
        rel = segs_3d - plane_origin
        segs_2d = np.stack([rel @ u_axis, rel @ v_axis], axis=-1)
        contours = _stitch_segments_2d(
            segs_2d,
            merge_tol_mm=tol.contour_merge_tolerance_mm,
        )

        for c_idx, (pts_2d, is_closed) in enumerate(contours, start=1):
            if c_idx == 1:
                pts_2d = _align_contour_to_reference(pts_2d, is_closed, prev_primary_pts_2d)
            curve_id = f"SEC_{axis}_{p_idx:03d}_C{c_idx:02d}"
            is_circle = False
            c_center = None
            c_radius = None
            c_rmse = None

            if fit_circles:
                is_circle, c_center, c_radius, c_rmse = _try_fit_circle(
                    pts_2d, is_closed, tol.curve_fit_tolerance_mm
                )

            if is_circle and c_center is not None and c_radius is not None:
                # Sample clean circle representation for 3D preview & polyline fallback
                angles = np.linspace(0.0, 2.0 * np.pi, 36, endpoint=False)
                sampled_2d = np.column_stack(
                    [
                        c_center[0] + c_radius * np.cos(angles),
                        c_center[1] + c_radius * np.sin(angles),
                    ]
                )
                chord_len = float(2.0 * np.pi * c_radius)
                fit_err = float(c_rmse or 0.0)
                deg = None
                knots = None
                ctrl_3d = None
                prim_fit: Literal["spline", "circle", "polyline"] = "circle"
            else:
                sampled_2d, deg, knots, ctrl_2d, chord_len, fit_err = _resample_and_fit_spline(
                    pts_2d,
                    is_closed=is_closed,
                    tol_mm=tol.curve_fit_tolerance_mm,
                    max_points=max_points_per_curve,
                )
                prim_fit = "spline" if deg >= 2 else "polyline"
                ctrl_3d = [
                    tuple(float(v) for v in (plane_origin + cu * u_axis + cv * v_axis))
                    for cu, cv in ctrl_2d
                ]

            sampled_3d = [
                tuple(float(v) for v in (plane_origin + su * u_axis + sv * v_axis))
                for su, sv in sampled_2d
            ]
            if c_idx == 1:
                prev_primary_pts_2d = np.asarray(sampled_2d, dtype=float)

            curves.append(
                SectionCurve2D(
                    curve_id=curve_id,
                    plane_name=plane_name,
                    axis="CUSTOM" if axis == "SPINE" else axis,
                    offset_mm=float(offset),
                    plane_origin_mm=(float(plane_origin[0]), float(plane_origin[1]), float(plane_origin[2])),
                    plane_normal=(float(normal[0]), float(normal[1]), float(normal[2])),
                    plane_u_axis=(float(u_axis[0]), float(u_axis[1]), float(u_axis[2])),
                    plane_v_axis=(float(v_axis[0]), float(v_axis[1]), float(v_axis[2])),
                    is_closed=is_closed,
                    primitive_fit=prim_fit,
                    circle_center_uv_mm=c_center,
                    circle_radius_mm=c_radius,
                    circle_fit_rmse_mm=c_rmse,
                    raw_point_count=int(len(pts_2d)),
                    sampled_points_3d_mm=sampled_3d,
                    sampled_points_2d_mm=[(float(p[0]), float(p[1])) for p in sampled_2d],
                    bspline_degree=deg,
                    bspline_knots=knots,
                    bspline_control_points_3d_mm=ctrl_3d,
                    chord_length_mm=chord_len,
                    fit_max_error_mm=fit_err,
                )
            )

    out_json: Path | None = None
    if workspace is not None:
        ref_dir = workspace.subdir("04_Reference_Curves")
        out_json = ref_dir / f"reference_curves_{axis}.json"

    ref_set = ReferenceCurveSet(
        source_mesh_path=str(source_mesh_path),
        axis=axis,
        strategy=strategy,
        plane_offsets_mm=offsets,
        curves=curves,
        total_planes=len(offsets),
        total_curves=len(curves),
        export_json_path=str(out_json) if out_json else None,
    )

    if workspace is not None and out_json is not None:
        out_json.write_text(ref_set.model_dump_json(indent=2), encoding="utf-8")
        workspace.update_artifact("reference_curves", str(out_json))
        workspace.log_event(
            "reference_curves",
            "ok",
            {"axis": axis, "strategy": strategy, "planes": len(offsets), "curves": len(curves)},
        )
    return ref_set
