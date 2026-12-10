"""End-to-end MVP Pipeline Orchestrator and Command-Line Interface."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Literal

from rich.console import Console
from rich.table import Table

from .analyzer import analyze_mesh
from .inspection import inspect_cad_vs_mesh
from .intake import intake_file
from .models import (
    CADInspectionReport,
    FileIntakeRecord,
    InputKind,
    LengthUnit,
    MeshAnalysisReport,
    MeshPrepReport,
    ReferenceCurveSet,
    SolidWorksBuildRequest,
    SolidWorksBuildResult,
    ToleranceProfile,
)
from .prep import prepare_mesh
from .project import ProjectWorkspace
from .reference import generate_reference_curves
from .sw_bridge import build_solidworks_part


def run_mvp_pipeline(
    input_mesh: str | Path,
    project_dir: str | Path,
    unit: LengthUnit = LengthUnit.MM,
    unit_confirmed: bool = True,
    alignment: Literal["none", "pca", "z_up_pca"] = "z_up_pca",
    smooth_iterations: int = 0,
    target_faces: int | None = None,
    auto_decimate: bool = True,
    axis: Literal["X", "Y", "Z", "SPINE"] = "Z",
    num_sections: int = 8,
    strategy: Literal["uniform", "adaptive"] = "adaptive",
    tolerances: ToleranceProfile | None = None,
    build_solidworks: bool = True,
    create_2d_sketches: bool = True,
    create_3d_curves: bool = False,
    reconstruction_mode: Literal[
        "sketches_only", "auto_solid", "surface_loft", "solid_loft", "surface_thicken"
    ] = "auto_solid",
    thicken_mm: float = 3.0,
    inspection_tolerance_mm: float = 0.5,
    sw_visible: bool = False,
) -> dict:
    """Execute the full MVP pipeline: Intake -> Analyze -> Prep -> Curves -> SOLIDWORKS .SLDPRT."""
    tol = tolerances or ToleranceProfile(unit=unit)
    ws = ProjectWorkspace(project_dir)
    ws.initialize()

    intake_rec, mesh = intake_file(
        input_mesh,
        workspace=ws,
        declared_unit=unit,
        unit_confirmed=unit_confirmed,
    )
    if intake_rec.input_kind != InputKind.MESH or mesh is None:
        raise ValueError(
            f"Input '{input_mesh}' is {intake_rec.input_kind.value}, not a supported mesh."
        )

    analysis: MeshAnalysisReport = analyze_mesh(
        mesh,
        source_mesh_path=intake_rec.original_copy_path,
        tolerances=tol,
        workspace=ws,
    )

    aligned_mesh, prep_rep = prepare_mesh(
        mesh,
        original_mesh_path=intake_rec.original_copy_path,
        workspace=ws,
        tolerances=tol,
        alignment=alignment,
        smooth_iterations=smooth_iterations,
        target_faces=target_faces,
        auto_decimate=auto_decimate,
    )

    ref_set: ReferenceCurveSet = generate_reference_curves(
        aligned_mesh,
        source_mesh_path=prep_rep.aligned_mesh_path,
        workspace=ws,
        axis=axis,
        num_sections=num_sections,
        strategy=strategy,
        tolerances=tol,
    )

    sw_result: SolidWorksBuildResult | None = None
    inspection_report: CADInspectionReport | None = None
    if build_solidworks:
        stem = Path(intake_rec.source_file_name).stem
        out_prt = ws.subdir("06_Solid") / f"{stem}_cad.SLDPRT"
        req = SolidWorksBuildRequest(
            output_sldprt_path=str(out_prt),
            part_unit=LengthUnit.MM,
            create_2d_sketches=create_2d_sketches,
            create_3d_reference_curves=create_3d_curves,
            reconstruction_mode=reconstruction_mode,
            thicken_mm=thicken_mm,
            visible=sw_visible,
        )
        sw_result = build_solidworks_part(ref_set, req, workspace=ws)
        if sw_result.cad_inspection_stl_path:
            inspection_report = inspect_cad_vs_mesh(
                aligned_mesh,
                reference_mesh_path=prep_rep.aligned_mesh_path,
                cad_mesh_path=sw_result.cad_inspection_stl_path,
                tolerance_mm=inspection_tolerance_mm,
                workspace=ws,
            )

    return {
        "workspace": str(ws.root),
        "intake": intake_rec,
        "analysis": analysis,
        "prep": prep_rep,
        "reference_curves": ref_set,
        "solidworks": sw_result,
        "inspection": inspection_report,
    }


def _print_summary(result: dict, console: Console) -> None:
    analysis: MeshAnalysisReport = result["analysis"]
    prep: MeshPrepReport = result["prep"]
    refs: ReferenceCurveSet = result["reference_curves"]
    sw: SolidWorksBuildResult | None = result["solidworks"]
    insp: CADInspectionReport | None = result.get("inspection")

    tbl = Table(title="Mesh2CAD MVP Summary", show_header=True)
    tbl.add_column("Stage", style="cyan")
    tbl.add_column("Result", style="white")

    dims = analysis.bounding_box.dimensions_mm
    tbl.add_row(
        "Analysis",
        f"{analysis.triangle_count:,} tris | {dims[0]:.2f} x {dims[1]:.2f} x {dims[2]:.2f} mm | Watertight={analysis.quality.is_watertight}",
    )
    tbl.add_row("Recommended Strategy", analysis.recommended_strategy)
    decim_txt = f" | Decimated={prep.decimated}" if prep.decimated else ""
    tbl.add_row(
        "Preparation",
        f"Alignment={prep.alignment_method} | Smooth={prep.smooth_iterations}{decim_txt} | Faces: {prep.faces_before:,} -> {prep.faces_after:,}",
    )
    tbl.add_row(
        "Reference Curves",
        f"Axis={refs.axis} ({refs.strategy}) | Planes={refs.total_planes} | Curves={refs.total_curves}",
    )
    if sw is not None:
        vol_txt = f" | Vol={sw.solid_volume_mm3:,.1f} mm^3" if sw.solid_volume_mm3 else ""
        tbl.add_row(
            "SOLIDWORKS .SLDPRT",
            f"Success={sw.success} | Mode={sw.reconstruction_mode_used} | Rev={sw.solidworks_revision} | "
            f"Sketches={len(sw.sketches_created)} | Surfaces={sw.sheet_body_count} | Solids={sw.solid_body_count}{vol_txt} | "
            f"Size={sw.file_size_bytes:,} B | Path={sw.output_sldprt_path}",
        )
    if insp is not None:
        tbl.add_row("CAD Inspection", insp.summary)
    console.print(tbl)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="mesh2cad",
        description="Mesh2CAD AI Workshop MVP CLI",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_run = sub.add_parser("run", help="Run full MVP mesh -> curves -> SOLIDWORKS .SLDPRT pipeline")
    p_run.add_argument("input_mesh", help="Path to STL/OBJ/PLY/3MF mesh file")
    p_run.add_argument("--project", required=True, help="Output project folder")
    p_run.add_argument("--unit", choices=["mm", "cm", "m", "inch"], default="mm")
    p_run.add_argument("--align", choices=["none", "pca", "z_up_pca"], default="z_up_pca")
    p_run.add_argument("--smooth-iters", type=int, default=0, help="Taubin noise smoothing iterations (e.g. 4-8 for noisy 3D scans)")
    p_run.add_argument("--target-faces", type=int, default=None, help="Target face count for quadric decimation (default: auto-decimate to 50,000 if > 60,000 faces)")
    p_run.add_argument("--no-auto-decimate", action="store_true", help="Disable automatic decimation for >60,000-face meshes")
    p_run.add_argument("--axis", choices=["X", "Y", "Z", "SPINE"], default="Z")
    p_run.add_argument("--sections", type=int, default=8)
    p_run.add_argument("--strategy", choices=["uniform", "adaptive"], default="adaptive")
    p_run.add_argument("--curve-tol", type=float, default=0.05, help="Curve fit tolerance in mm")
    p_run.add_argument("--no-sw", action="store_true", help="Skip SOLIDWORKS COM export")
    p_run.add_argument(
        "--mode",
        choices=["sketches_only", "auto_solid", "surface_loft", "solid_loft", "surface_thicken"],
        default="auto_solid",
        help="CAD reconstruction mode in SOLIDWORKS (default: auto_solid)",
    )
    p_run.add_argument("--thicken-mm", type=float, default=3.0, help="Shell thickness (mm) for surface_thicken")
    p_run.add_argument("--inspect-tol", type=float, default=0.5, help="Deviation pass tolerance (mm)")
    p_run.add_argument("--3d-curves", dest="curves_3d", action="store_true", help="Also emit 3D XYZ reference curves")
    p_run.add_argument("--visible", action="store_true", help="Show SOLIDWORKS GUI during build")

    sub.add_parser("ui", help="Launch PySide6 Desktop UI")

    args = parser.parse_args(argv)
    if args.cmd == "ui":
        from .ui import launch_app

        return launch_app()

    console = Console()
    tol = ToleranceProfile(unit=LengthUnit(args.unit), curve_fit_tolerance_mm=args.curve_tol)
    res = run_mvp_pipeline(
        input_mesh=args.input_mesh,
        project_dir=args.project,
        unit=LengthUnit(args.unit),
        unit_confirmed=True,
        alignment=args.align,
        smooth_iterations=args.smooth_iters,
        target_faces=args.target_faces,
        auto_decimate=not args.no_auto_decimate,
        axis=args.axis,
        num_sections=args.sections,
        strategy=args.strategy,
        tolerances=tol,
        build_solidworks=not args.no_sw,
        create_2d_sketches=True,
        create_3d_curves=args.curves_3d,
        reconstruction_mode=args.mode,
        thicken_mm=args.thicken_mm,
        inspection_tolerance_mm=args.inspect_tol,
        sw_visible=args.visible,
    )
    _print_summary(res, console)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
