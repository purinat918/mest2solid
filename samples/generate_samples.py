"""Deterministic sample STL mesh generators for testing Mesh2CAD MVP."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import trimesh


def make_flanged_cylinder(out_path: Path) -> Path:
    """Test A: Simple Mechanical Part — cylindrical flange with bore & boss (mm)."""
    base = trimesh.creation.cylinder(radius=25.0, height=10.0, sections=64)
    base.apply_translation([0.0, 0.0, 5.0])

    boss = trimesh.creation.cylinder(radius=14.0, height=22.0, sections=64)
    boss.apply_translation([0.0, 0.0, 21.0])

    combined = trimesh.util.concatenate([base, boss])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    combined.export(str(out_path))
    return out_path


def make_lofted_duct(out_path: Path) -> Path:
    """Test B: Curved Mechanical Part — smoothly tapering elliptical-to-round duct (mm)."""
    n_z = 36
    n_theta = 48
    zs = np.linspace(0.0, 80.0, n_z)
    thetas = np.linspace(0.0, 2.0 * np.pi, n_theta, endpoint=False)

    verts: list[list[float]] = []
    for i, z in enumerate(zs):
        t = z / 80.0
        rx = 22.0 * (1.0 - 0.35 * np.sin(np.pi * t * 0.8))
        ry = 14.0 + 6.0 * t
        cx = 8.0 * np.sin(np.pi * t)
        for th in thetas:
            verts.append([cx + rx * np.cos(th), ry * np.sin(th), z])

    verts_arr = np.asarray(verts, dtype=float)
    faces: list[list[int]] = []
    for iz in range(n_z - 1):
        for it in range(n_theta):
            it_next = (it + 1) % n_theta
            a = iz * n_theta + it
            b = iz * n_theta + it_next
            c = (iz + 1) * n_theta + it_next
            d = (iz + 1) * n_theta + it
            faces.append([a, b, c])
            faces.append([a, c, d])

    # Cap bottom and top
    bot_center_idx = len(verts_arr)
    top_center_idx = len(verts_arr) + 1
    verts_arr = np.vstack(
        [
            verts_arr,
            [0.0, 0.0, zs[0]],
            [8.0 * np.sin(np.pi), 0.0, zs[-1]],
        ]
    )
    for it in range(n_theta):
        it_next = (it + 1) % n_theta
        faces.append([bot_center_idx, it_next, it])
        top_row = (n_z - 1) * n_theta
        faces.append([top_center_idx, top_row + it, top_row + it_next])

    mesh = trimesh.Trimesh(vertices=verts_arr, faces=np.asarray(faces, dtype=int))
    mesh.fix_normals()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    mesh.export(str(out_path))
    return out_path


def make_freeform_dome(out_path: Path) -> Path:
    """Test C: Freeform organic wavy dome surface (closed solid base, mm)."""
    n_z = 32
    n_theta = 48
    zs = np.linspace(0.0, 40.0, n_z)
    thetas = np.linspace(0.0, 2.0 * np.pi, n_theta, endpoint=False)
    verts: list[list[float]] = []
    for z in zs:
        t = z / 40.0
        base_r = 25.0 * (1.0 - 0.55 * (t ** 1.6))
        for th in thetas:
            ripple = 2.8 * np.sin(3.0 * th) * np.sin(np.pi * t)
            r = max(2.0, base_r + ripple)
            verts.append([r * np.cos(th), r * np.sin(th), z])

    verts_arr = np.asarray(verts, dtype=float)
    faces: list[list[int]] = []
    for iz in range(n_z - 1):
        for it in range(n_theta):
            it_next = (it + 1) % n_theta
            a = iz * n_theta + it
            b = iz * n_theta + it_next
            c = (iz + 1) * n_theta + it_next
            d = (iz + 1) * n_theta + it
            faces.append([a, b, c])
            faces.append([a, c, d])

    bot_c = len(verts_arr)
    top_c = len(verts_arr) + 1
    verts_arr = np.vstack([verts_arr, [0.0, 0.0, 0.0], [0.0, 0.0, 40.0]])
    for it in range(n_theta):
        it_next = (it + 1) % n_theta
        faces.append([bot_c, it_next, it])
        top_row = (n_z - 1) * n_theta
        faces.append([top_c, top_row + it, top_row + it_next])

    mesh = trimesh.Trimesh(vertices=verts_arr, faces=np.asarray(faces, dtype=int))
    mesh.fix_normals()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    mesh.export(str(out_path))
    return out_path


def generate_all(samples_dir: str | Path | None = None) -> list[Path]:
    base = Path(samples_dir) if samples_dir else Path(__file__).resolve().parent
    return [
        make_flanged_cylinder(base / "test_a_flanged_cylinder.stl"),
        make_lofted_duct(base / "test_b_lofted_duct.stl"),
        make_freeform_dome(base / "test_c_freeform_dome.stl"),
    ]


if __name__ == "__main__":
    for p in generate_all():
        print("Generated:", p)
