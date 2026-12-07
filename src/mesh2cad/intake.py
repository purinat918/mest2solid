"""System 01 — File Intake System.

Safely ingests mesh (STL, OBJ, PLY, 3MF) or CAD B-Rep (STEP, IGES) files into
a non-destructive ProjectWorkspace, computes cryptographic checksums, checks
unit assumptions, extracts basic counts, and creates a 3D preview image.
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path
from typing import Tuple

import numpy as np
import trimesh

from .models import FileIntakeRecord, InputKind, LengthUnit
from .project import ProjectWorkspace

MESH_EXTENSIONS = {".stl", ".obj", ".ply", ".3mf"}
CAD_BREP_EXTENSIONS = {".step", ".stp", ".igs", ".iges"}


def classify_extension(ext: str) -> InputKind:
    """Classify a file extension into mesh vs CAD B-Rep vs unknown."""
    e = ext.lower()
    if e in MESH_EXTENSIONS:
        return InputKind.MESH
    if e in CAD_BREP_EXTENSIONS:
        return InputKind.CAD_BREP
    return InputKind.UNKNOWN


def load_trimesh(path: str | Path, unit: LengthUnit = LengthUnit.MM) -> trimesh.Trimesh:
    """Load a mesh file into a single Trimesh normalized to millimeters (mm)."""
    src = Path(path)
    if not src.exists():
        raise FileNotFoundError(f"Mesh file not found: {src}")

    loaded = trimesh.load(str(src), force="mesh", process=False)
    if isinstance(loaded, trimesh.Scene):
        meshes = [g for g in loaded.geometry.values() if isinstance(g, trimesh.Trimesh)]
        if not meshes:
            raise ValueError(f"No triangle mesh geometry found inside scene: {src}")
        mesh = trimesh.util.concatenate(meshes)
    elif isinstance(loaded, trimesh.Trimesh):
        mesh = loaded.copy()
    else:
        raise TypeError(f"Unsupported loaded geometry type: {type(loaded).__name__}")

    scale = unit.to_mm_factor()
    if scale != 1.0:
        mesh.apply_scale(scale)
    return mesh


def _compute_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def render_preview_png(mesh: trimesh.Trimesh, out_png: Path) -> Path | None:
    """Render an isometric preview PNG without requiring a display window."""
    out_png.parent.mkdir(parents=True, exist_ok=True)
    # Decimate temporarily if very large so preview stays fast
    vis_mesh = mesh
    if len(mesh.faces) > 30000:
        try:
            vis_mesh = mesh.simplify_quadric_decimation(face_count=15000)
        except Exception:
            vis_mesh = mesh

    try:
        import pyvista as pv

        pv_mesh = pv.wrap(vis_mesh)
        plotter = pv.Plotter(off_screen=True, window_size=(800, 600))
        plotter.set_background("#1e242b")
        plotter.add_mesh(pv_mesh, color="#4fa3d1", show_edges=False, smooth_shading=True)
        plotter.add_axes()
        plotter.view_isometric()
        plotter.screenshot(str(out_png))
        plotter.close()
        return out_png
    except Exception:
        # Pure-Python fallback using matplotlib if VTK offscreen is unavailable
        try:
            import matplotlib

            matplotlib.use("Agg")
            import matplotlib.pyplot as plt
            from mpl_toolkits.mplot3d.art3d import Poly3DCollection

            faces = vis_mesh.faces
            if len(faces) > 6000:
                idx = np.linspace(0, len(faces) - 1, 6000, dtype=int)
                faces = faces[idx]
            tris = vis_mesh.vertices[faces]
            fig = plt.figure(figsize=(6, 4.5), dpi=130)
            ax = fig.add_subplot(111, projection="3d")
            poly = Poly3DCollection(tris, alpha=0.85, facecolor="#4fa3d1", edgecolor="#2b4c65", linewidths=0.15)
            ax.add_collection3d(poly)
            bmin, bmax = vis_mesh.bounds
            center = 0.5 * (bmin + bmax)
            half = float(np.max(bmax - bmin)) * 0.55 + 1e-6
            ax.set_xlim(center[0] - half, center[0] + half)
            ax.set_ylim(center[1] - half, center[1] + half)
            ax.set_zlim(center[2] - half, center[2] + half)
            ax.set_xlabel("X (mm)")
            ax.set_ylabel("Y (mm)")
            ax.set_zlabel("Z (mm)")
            fig.tight_layout()
            fig.savefig(str(out_png))
            plt.close(fig)
            return out_png
        except Exception:
            return None


def intake_file(
    source_path: str | Path,
    workspace: ProjectWorkspace,
    declared_unit: LengthUnit = LengthUnit.MM,
    unit_confirmed: bool = False,
    generate_preview: bool = True,
) -> Tuple[FileIntakeRecord, trimesh.Trimesh | None]:
    """Copy source file safely into 01_Original_Mesh and extract intake metadata."""
    src = Path(source_path).resolve()
    if not src.exists():
        raise FileNotFoundError(f"Input file does not exist: {src}")

    workspace.initialize()
    orig_dir = workspace.subdir("01_Original_Mesh")
    dst = orig_dir / src.name
    if src != dst:
        shutil.copy2(src, dst)

    ext = src.suffix.lower()
    kind = classify_extension(ext)
    sha = _compute_sha256(dst)
    size_bytes = dst.stat().st_size

    unit_warning: str | None = None
    if ext == ".stl" and not unit_confirmed:
        unit_warning = (
            f"STL files contain no unit metadata. Currently assumed '{declared_unit.value}'. "
            "Verify physical dimensions before sending to SOLIDWORKS."
        )
    elif not unit_confirmed:
        unit_warning = f"Using unconfirmed unit '{declared_unit.value}'; please confirm physical scale."

    mesh: trimesh.Trimesh | None = None
    v_count = 0
    f_count = 0
    preview_path: Path | None = None

    if kind == InputKind.MESH:
        mesh = load_trimesh(dst, unit=declared_unit)
        v_count = int(len(mesh.vertices))
        f_count = int(len(mesh.faces))
        if generate_preview and f_count > 0:
            preview_path = render_preview_png(mesh, workspace.subdir("03_Analysis") / "preview_original.png")
    elif kind == InputKind.CAD_BREP:
        unit_warning = (
            f"Input '{src.name}' is a CAD B-Rep format ({ext}), not a polygon mesh. "
            "Use CAD B-Rep import/inspection path instead of mesh slicing."
        )

    record = FileIntakeRecord(
        project_name=workspace.name,
        project_root=str(workspace.root),
        source_file_name=src.name,
        original_copy_path=str(dst),
        sha256=sha,
        file_extension=ext,
        file_size_bytes=size_bytes,
        input_kind=kind,
        declared_unit=declared_unit,
        unit_confirmed_by_user=unit_confirmed,
        unit_warning=unit_warning,
        vertex_count=v_count,
        face_count=f_count,
        preview_image_path=str(preview_path) if preview_path else None,
    )

    intake_json = workspace.subdir("03_Analysis") / "intake_record.json"
    intake_json.write_text(record.model_dump_json(indent=2), encoding="utf-8")
    workspace.update_artifact("intake", record.model_dump())
    workspace.log_event("intake", "ok", {"source": str(src), "kind": kind.value, "faces": f_count})
    return record, mesh
