"""PySide6 + PyVista Desktop Engineering UI for Mesh2CAD AI Workshop MVP."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import numpy as np
import pyvista as pv
import trimesh
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)
from pyvistaqt import QtInteractor

from .analyzer import analyze_mesh
from .inspection import inspect_cad_vs_mesh
from .intake import intake_file
from .models import (
    CADInspectionReport,
    InputKind,
    LengthUnit,
    MeshAnalysisReport,
    ReferenceCurveSet,
    SolidWorksBuildRequest,
    SolidWorksBuildResult,
    ToleranceProfile,
)
from .prep import prepare_mesh
from .project import ProjectWorkspace
from .reference import generate_reference_curves, recommend_section_axis
from .sw_bridge import build_solidworks_part


class SolidWorksWorker(QThread):
    """Runs SOLIDWORKS COM build on a background thread (with COM init in SwSession)."""

    finished_ok = Signal(object)
    failed = Signal(str)

    def __init__(self, ref_set: ReferenceCurveSet, req: SolidWorksBuildRequest, ws: ProjectWorkspace) -> None:
        super().__init__()
        self.ref_set = ref_set
        self.req = req
        self.ws = ws

    def run(self) -> None:
        try:
            res = build_solidworks_part(self.ref_set, self.req, workspace=self.ws)
            self.finished_ok.emit(res)
        except Exception as exc:
            self.failed.emit(str(exc))


class Mesh2CadMainWindow(QMainWindow):
    """Main desktop workspace window for Mesh2CAD MVP."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Mesh2CAD AI Workshop — v0.3.0 (SOLIDWORKS 2023)")
        self.resize(1380, 880)

        self.workspace: ProjectWorkspace | None = None
        self.current_mesh: trimesh.Trimesh | None = None
        self.aligned_mesh: trimesh.Trimesh | None = None
        self.intake_path: str | None = None
        self.aligned_mesh_path: str | None = None
        self.analysis_report: MeshAnalysisReport | None = None
        self.ref_set: ReferenceCurveSet | None = None
        self.cad_verify_stl_path: str | None = None
        self.inspection_report: CADInspectionReport | None = None
        self._sw_worker: SolidWorksWorker | None = None

        self._build_ui()

    def _build_ui(self) -> None:
        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.setCentralWidget(splitter)

        # Left control panel
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left.setMaximumWidth(420)

        # 1. File Intake Group
        g_intake = QGroupBox("1. File Intake & Units (System 01)")
        f_intake = QFormLayout(g_intake)
        self.txt_mesh_path = QLineEdit()
        self.txt_mesh_path.setPlaceholderText("Select .stl / .obj / .ply / .3mf...")
        btn_browse_mesh = QPushButton("Browse Mesh...")
        btn_browse_mesh.clicked.connect(self._on_browse_mesh)
        row_mesh = QHBoxLayout()
        row_mesh.addWidget(self.txt_mesh_path)
        row_mesh.addWidget(btn_browse_mesh)
        f_intake.addRow("Input Mesh:", row_mesh)

        self.txt_project_dir = QLineEdit(str(Path.cwd() / "mesh2cad_project"))
        btn_browse_proj = QPushButton("Folder...")
        btn_browse_proj.clicked.connect(self._on_browse_project)
        row_proj = QHBoxLayout()
        row_proj.addWidget(self.txt_project_dir)
        row_proj.addWidget(btn_browse_proj)
        f_intake.addRow("Project Dir:", row_proj)

        self.cmb_unit = QComboBox()
        self.cmb_unit.addItems(["mm", "cm", "m", "inch"])
        self.chk_unit_confirm = QCheckBox("Unit confirmed against physical part")
        self.chk_unit_confirm.setChecked(True)
        f_intake.addRow("Declared Unit:", self.cmb_unit)
        f_intake.addRow("", self.chk_unit_confirm)

        self.btn_load_analyze = QPushButton("Import & Analyze Mesh")
        self.btn_load_analyze.clicked.connect(self._on_import_and_analyze)
        f_intake.addRow(self.btn_load_analyze)
        left_layout.addWidget(g_intake)

        # 2. Mesh Preparation Group
        g_prep = QGroupBox("2. Mesh Preparation & Alignment (System 03)")
        f_prep = QFormLayout(g_prep)
        self.cmb_align = QComboBox()
        self.cmb_align.addItems(["z_up_pca", "pca", "none"])
        self.spn_smooth_iters = QSpinBox()
        self.spn_smooth_iters.setRange(0, 25)
        self.spn_smooth_iters.setValue(0)
        self.spn_target_faces = QSpinBox()
        self.spn_target_faces.setRange(0, 500000)
        self.spn_target_faces.setSingleStep(5000)
        self.spn_target_faces.setValue(0)
        self.spn_target_faces.setSpecialValueText("Auto (50k if >60k)")
        self.chk_auto_decimate = QCheckBox("Auto-decimate > 60k faces")
        self.chk_auto_decimate.setChecked(True)
        self.chk_seat_z0 = QCheckBox("Seat minimum Z on Z = 0")
        self.chk_seat_z0.setChecked(True)
        self.chk_fill_holes = QCheckBox("Fill small holes")
        self.chk_fill_holes.setChecked(True)
        self.btn_prepare = QPushButton("Clean & Align Mesh")
        self.btn_prepare.setEnabled(False)
        self.btn_prepare.clicked.connect(self._on_prepare)
        self.btn_reset_original = QPushButton("Rewind to Original")
        self.btn_reset_original.setEnabled(False)
        self.btn_reset_original.clicked.connect(self._on_reset_to_original)
        row_prep_btns = QHBoxLayout()
        row_prep_btns.addWidget(self.btn_prepare)
        row_prep_btns.addWidget(self.btn_reset_original)
        f_prep.addRow("Alignment:", self.cmb_align)
        f_prep.addRow("Scan Smooth (iters):", self.spn_smooth_iters)
        f_prep.addRow("Target Faces:", self.spn_target_faces)
        f_prep.addRow("", self.chk_auto_decimate)
        f_prep.addRow("", self.chk_seat_z0)
        f_prep.addRow("", self.chk_fill_holes)
        f_prep.addRow(row_prep_btns)
        left_layout.addWidget(g_prep)

        # 3. Reference Curve Generator Group
        g_ref = QGroupBox("3. Reference Section Curves (System 05)")
        f_ref = QFormLayout(g_ref)
        self.cmb_axis = QComboBox()
        self.cmb_axis.addItems(["Z", "Y", "X", "SPINE"])
        self.cmb_strategy = QComboBox()
        self.cmb_strategy.addItems(["adaptive", "uniform"])
        self.spn_sections = QSpinBox()
        self.spn_sections.setRange(2, 100)
        self.spn_sections.setValue(8)
        self.spn_curve_tol = QDoubleSpinBox()
        self.spn_curve_tol.setRange(0.005, 5.0)
        self.spn_curve_tol.setDecimals(3)
        self.spn_curve_tol.setValue(0.05)
        self.btn_generate_curves = QPushButton("Generate Section Curves")
        self.btn_generate_curves.setEnabled(False)
        self.btn_generate_curves.clicked.connect(self._on_generate_curves)
        f_ref.addRow("Section Axis:", self.cmb_axis)
        f_ref.addRow("Placement:", self.cmb_strategy)
        f_ref.addRow("Section Count:", self.spn_sections)
        f_ref.addRow("Fit Tol (mm):", self.spn_curve_tol)
        f_ref.addRow(self.btn_generate_curves)
        left_layout.addWidget(g_ref)

        # 4. SOLIDWORKS Export Group
        g_sw = QGroupBox("4. SOLIDWORKS Surface & Solid (System 06-09)")
        f_sw = QFormLayout(g_sw)
        self.cmb_sw_mode = QComboBox()
        self.cmb_sw_mode.addItems(
            ["auto_solid", "surface_thicken", "solid_loft", "surface_loft", "sketches_only"]
        )
        self.spn_thicken_mm = QDoubleSpinBox()
        self.spn_thicken_mm.setRange(0.2, 50.0)
        self.spn_thicken_mm.setDecimals(2)
        self.spn_thicken_mm.setValue(3.0)
        self.chk_2d_sketches = QCheckBox("Create 2D Sketches on Reference Planes")
        self.chk_2d_sketches.setChecked(True)
        self.chk_3d_curves = QCheckBox("Also create 3D Reference Curves")
        self.chk_sw_visible = QCheckBox("Show SOLIDWORKS window during build")
        self.btn_build_sw = QPushButton("Build Surface / Solid in SOLIDWORKS (.SLDPRT)")
        self.btn_build_sw.setEnabled(False)
        self.btn_build_sw.clicked.connect(self._on_build_solidworks)
        f_sw.addRow("Build Mode:", self.cmb_sw_mode)
        f_sw.addRow("FRP Thicken (mm):", self.spn_thicken_mm)
        f_sw.addRow("", self.chk_2d_sketches)
        f_sw.addRow("", self.chk_3d_curves)
        f_sw.addRow("", self.chk_sw_visible)
        f_sw.addRow(self.btn_build_sw)
        left_layout.addWidget(g_sw)

        # 5. CAD Inspection Group
        g_insp = QGroupBox("5. CAD Accuracy Inspection (System 10)")
        f_insp = QFormLayout(g_insp)
        self.spn_inspect_tol = QDoubleSpinBox()
        self.spn_inspect_tol.setRange(0.05, 10.0)
        self.spn_inspect_tol.setDecimals(2)
        self.spn_inspect_tol.setValue(0.50)
        self.btn_inspect = QPushButton("Run Deviation Inspection & Heatmap")
        self.btn_inspect.setEnabled(False)
        self.btn_inspect.clicked.connect(self._on_run_inspection)
        f_insp.addRow("Tolerance (mm):", self.spn_inspect_tol)
        f_insp.addRow(self.btn_inspect)
        left_layout.addWidget(g_insp)

        left_layout.addStretch(1)
        splitter.addWidget(left)

        # Right tabs: 3D Viewport, Analysis, Curves, Log
        self.tabs = QTabWidget()
        splitter.addWidget(self.tabs)
        splitter.setStretchFactor(1, 1)

        # Tab 1: 3D Mesh & Curve Viewport
        viewer_tab = QWidget()
        v_layout = QVBoxLayout(viewer_tab)
        self.plotter = QtInteractor(viewer_tab)
        self.plotter.set_background("#1c2128")
        self.plotter.add_axes()
        v_layout.addWidget(self.plotter.interactor)
        self.lbl_view_status = QLabel("Ready — import an STL/OBJ/PLY/3MF file to begin.")
        v_layout.addWidget(self.lbl_view_status)
        self.tabs.addTab(viewer_tab, "3D Mesh & Curves Viewer")

        # Tab 2: Analysis Report
        self.txt_analysis = QTextEdit()
        self.txt_analysis.setReadOnly(True)
        self.tabs.addTab(self.txt_analysis, "Mesh Analysis & Plan")

        # Tab 3: Curves Table
        self.tbl_curves = QTableWidget(0, 7)
        self.tbl_curves.setHorizontalHeaderLabels(
            ["Curve ID", "Plane", "Offset (mm)", "Fit Type", "Closed", "Points", "Max Error (mm)"]
        )
        self.tabs.addTab(self.tbl_curves, "Reference Curves")

        # Tab 4: Inspection Report
        self.txt_inspection = QTextEdit()
        self.txt_inspection.setReadOnly(True)
        self.tabs.addTab(self.txt_inspection, "CAD Deviation Inspection")

        # Tab 5: Execution Log
        self.txt_log = QTextEdit()
        self.txt_log.setReadOnly(True)
        self.tabs.addTab(self.txt_log, "SOLIDWORKS & Task Log")

    def _log(self, msg: str) -> None:
        self.txt_log.append(msg)

    def _on_browse_mesh(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select 3D Mesh File",
            "",
            "3D Meshes (*.stl *.obj *.ply *.3mf);;All Files (*.*)",
        )
        if path:
            self.txt_mesh_path.setText(path)
            stem = Path(path).stem
            proj_default = str(Path(path).parent / f"{stem}_mesh2cad_project")
            self.txt_project_dir.setText(proj_default)

    def _on_browse_project(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Project Directory")
        if folder:
            self.txt_project_dir.setText(folder)

    def _refresh_3d_view(
        self,
        mesh: trimesh.Trimesh | None,
        ref_set: ReferenceCurveSet | None = None,
        heatmap_npz: str | None = None,
        tol_mm: float = 0.5,
    ) -> None:
        self.plotter.clear()
        self.plotter.add_axes()
        if mesh is not None and heatmap_npz is None:
            pv_mesh = pv.wrap(mesh)
            opacity = 0.35 if ref_set is not None else 0.92
            self.plotter.add_mesh(
                pv_mesh,
                color="#4fa3d1",
                opacity=opacity,
                show_edges=False,
                smooth_shading=True,
            )
            bmin, bmax = mesh.bounds
            box = pv.Box(bounds=(bmin[0], bmax[0], bmin[1], bmax[1], bmin[2], bmax[2]))
            self.plotter.add_mesh(box, style="wireframe", color="#7d8590", line_width=1.0)

        if heatmap_npz is not None and Path(heatmap_npz).exists():
            data = np.load(heatmap_npz)
            pts = data["points"]
            dists = data["distances_mm"]
            # Color points: Green <= tol, Yellow <= 2*tol, Red > 2*tol
            colors = np.zeros((len(dists), 3), dtype=np.uint8)
            g_mask = dists <= tol_mm
            y_mask = (dists > tol_mm) & (dists <= 2.0 * tol_mm)
            r_mask = dists > 2.0 * tol_mm
            colors[g_mask] = [46, 204, 113]
            colors[y_mask] = [241, 196, 15]
            colors[r_mask] = [231, 76, 60]
            cloud = pv.PolyData(pts)
            cloud["rgb"] = colors
            self.plotter.add_points(
                cloud,
                scalars="rgb",
                rgb=True,
                point_size=5.0,
                render_points_as_spheres=False,
            )
            if self.cad_verify_stl_path and Path(self.cad_verify_stl_path).exists():
                cad_m = trimesh.load(self.cad_verify_stl_path, force="mesh")
                self.plotter.add_mesh(pv.wrap(cad_m), color="#d0d7de", opacity=0.25, smooth_shading=True)

        if ref_set is not None:
            for c in ref_set.curves:
                pts = np.asarray(c.sampled_points_3d_mm, dtype=float)
                if c.is_closed and len(pts) >= 3:
                    pts = np.vstack([pts, pts[0]])
                if len(pts) >= 2:
                    poly = pv.lines_from_points(pts)
                    color = "#3fb950" if c.primitive_fit == "circle" else "#f0883e"
                    self.plotter.add_mesh(poly, color=color, line_width=3.0)

        self.plotter.reset_camera()
        self.plotter.view_isometric()

    def _on_import_and_analyze(self) -> None:
        mesh_path = self.txt_mesh_path.text().strip()
        proj_dir = self.txt_project_dir.text().strip()
        if not mesh_path:
            QMessageBox.warning(self, "Missing Input", "Please select a mesh file first.")
            return

        unit = LengthUnit(self.cmb_unit.currentText())
        confirmed = self.chk_unit_confirm.isChecked()
        tol = ToleranceProfile(unit=unit, curve_fit_tolerance_mm=self.spn_curve_tol.value())

        try:
            self.workspace = ProjectWorkspace(proj_dir)
            rec, mesh = intake_file(
                mesh_path,
                workspace=self.workspace,
                declared_unit=unit,
                unit_confirmed=confirmed,
                generate_preview=False,
            )
            if rec.input_kind != InputKind.MESH or mesh is None:
                QMessageBox.information(self, "CAD Format Detected", rec.unit_warning or "Not a mesh file.")
                return

            self.intake_path = rec.original_copy_path
            self.aligned_mesh_path = rec.original_copy_path
            self.current_mesh = mesh
            self.aligned_mesh = mesh
            self.ref_set = None
            self.cad_verify_stl_path = None
            self.inspection_report = None
            self.analysis_report = analyze_mesh(
                mesh, source_mesh_path=rec.original_copy_path, tolerances=tol, workspace=self.workspace
            )
            self._render_analysis_text(self.analysis_report)
            self._refresh_3d_view(mesh, None)

            dims = self.analysis_report.bounding_box.dimensions_mm
            best_axis = recommend_section_axis(mesh)
            self.cmb_axis.setCurrentText(best_axis)
            self.lbl_view_status.setText(
                f"Loaded {rec.source_file_name}: {self.analysis_report.triangle_count:,} faces | "
                f"{dims[0]:.2f} x {dims[1]:.2f} x {dims[2]:.2f} mm | Auto Axis={best_axis}"
            )
            self.btn_prepare.setEnabled(True)
            self.btn_reset_original.setEnabled(True)
            self.btn_generate_curves.setEnabled(True)
            self.btn_inspect.setEnabled(False)
            self._log(f"[OK] Imported & analyzed {rec.source_file_name} into {self.workspace.root}")
            self._log(f"[AUTO] Recommended Section Axis = {best_axis} (longest span).")
        except Exception as exc:
            QMessageBox.critical(self, "Import Error", str(exc))
            self._log(f"[ERROR] Import/Analyze failed: {exc}")

    def _render_analysis_text(self, rep: MeshAnalysisReport) -> None:
        bb = rep.bounding_box
        q = rep.quality
        lines = [
            f"Source: {rep.source_mesh_path}",
            f"Vertices: {rep.vertex_count:,} | Triangles: {rep.triangle_count:,}",
            f"Surface Area: {rep.surface_area_mm2:,.2f} mm^2",
            f"Volume: {rep.volume_mm3:,.2f} mm^3" if rep.volume_mm3 is not None else "Volume: N/A (not watertight)",
            f"Bounding Box (mm): X={bb.dimensions_mm[0]:.3f}, Y={bb.dimensions_mm[1]:.3f}, Z={bb.dimensions_mm[2]:.3f}",
            f"Watertight: {q.is_watertight} | Open Boundary Edges: {q.open_boundary_edges} | Non-Manifold Edges: {q.non_manifold_edges}",
            f"Degenerate Faces: {q.degenerate_faces} | Duplicate Vertices Est: {q.duplicate_vertices_estimate}",
            f"Connected Components: {q.connected_components}",
            f"Recommended Strategy: {rep.recommended_strategy}",
            "",
            "Detected Geometry Hints:",
        ]
        for h in rep.primitive_hints:
            lines.append(f"  - [{h.kind}] {h.description} (conf={h.confidence:.2f})")
        if rep.warnings:
            lines.append("")
            lines.append("Warnings:")
            for w in rep.warnings:
                lines.append(f"  ! {w}")
        self.txt_analysis.setPlainText("\n".join(lines))

    def _on_prepare(self) -> None:
        if self.current_mesh is None or self.workspace is None or self.intake_path is None:
            return
        try:
            target_val = self.spn_target_faces.value()
            aligned, prep_rep = prepare_mesh(
                self.current_mesh,
                original_mesh_path=self.intake_path,
                workspace=self.workspace,
                alignment=self.cmb_align.currentText(),  # type: ignore[arg-type]
                seat_on_z0=self.chk_seat_z0.isChecked(),
                fill_holes=self.chk_fill_holes.isChecked(),
                smooth_iterations=self.spn_smooth_iters.value(),
                target_faces=(target_val if target_val >= 100 else None),
                auto_decimate=self.chk_auto_decimate.isChecked(),
            )
            self.aligned_mesh = aligned
            self.aligned_mesh_path = prep_rep.aligned_mesh_path
            self.ref_set = None
            self.cad_verify_stl_path = None
            self.btn_inspect.setEnabled(False)
            best_axis = recommend_section_axis(aligned)
            self.cmb_axis.setCurrentText(best_axis)
            self._refresh_3d_view(aligned, None)
            decim_note = f", decimated->{prep_rep.target_faces_applied:,}" if prep_rep.decimated else ""
            self._log(
                f"[OK] Mesh prepared ({prep_rep.alignment_method}, smooth={prep_rep.smooth_iterations}{decim_note}): "
                f"{prep_rep.faces_before:,} -> {prep_rep.faces_after:,} faces | Auto Section Axis={best_axis}"
            )
        except Exception as exc:
            QMessageBox.critical(self, "Preparation Error", str(exc))
            self._log(f"[ERROR] Preparation failed: {exc}")

    def _on_reset_to_original(self) -> None:
        if self.current_mesh is None:
            return
        self.aligned_mesh = self.current_mesh
        self.aligned_mesh_path = self.intake_path
        self.ref_set = None
        self.cad_verify_stl_path = None
        self.inspection_report = None
        self.tbl_curves.setRowCount(0)
        self.btn_build_sw.setEnabled(False)
        self.btn_inspect.setEnabled(False)
        best_axis = recommend_section_axis(self.current_mesh)
        self.cmb_axis.setCurrentText(best_axis)
        self._refresh_3d_view(self.current_mesh, None)
        self._log(f"[REWIND] Reset working mesh back to immutable original copy; Auto Axis={best_axis}.")

    def _on_generate_curves(self) -> None:
        mesh_to_slice = self.aligned_mesh or self.current_mesh
        if mesh_to_slice is None or self.workspace is None:
            return
        tol = ToleranceProfile(
            unit=LengthUnit(self.cmb_unit.currentText()),
            curve_fit_tolerance_mm=self.spn_curve_tol.value(),
        )
        try:
            ref_set = generate_reference_curves(
                mesh_to_slice,
                source_mesh_path=self.intake_path or "memory",
                workspace=self.workspace,
                axis=self.cmb_axis.currentText(),  # type: ignore[arg-type]
                num_sections=self.spn_sections.value(),
                strategy=self.cmb_strategy.currentText(),  # type: ignore[arg-type]
                tolerances=tol,
            )
            self.ref_set = ref_set
            self._populate_curves_table(ref_set)
            self._refresh_3d_view(mesh_to_slice, ref_set)
            self.btn_build_sw.setEnabled(ref_set.total_curves > 0)
            self._log(
                f"[OK] Generated {ref_set.total_curves} curves across {ref_set.total_planes} planes ({ref_set.strategy})."
            )
        except Exception as exc:
            QMessageBox.critical(self, "Slicing Error", str(exc))
            self._log(f"[ERROR] Reference curve generation failed: {exc}")

    def _populate_curves_table(self, ref_set: ReferenceCurveSet) -> None:
        self.tbl_curves.setRowCount(len(ref_set.curves))
        for r, c in enumerate(ref_set.curves):
            vals = [
                c.curve_id,
                c.plane_name,
                f"{c.offset_mm:.3f}",
                c.primitive_fit,
                str(c.is_closed),
                f"{c.raw_point_count} -> {len(c.sampled_points_3d_mm)}",
                f"{c.fit_max_error_mm:.4f}",
            ]
            for col, text in enumerate(vals):
                self.tbl_curves.setItem(r, col, QTableWidgetItem(text))

    def _on_build_solidworks(self) -> None:
        if self.ref_set is None or self.workspace is None:
            return
        stem = Path(self.intake_path).stem if self.intake_path else "mesh2cad_part"
        out_prt = self.workspace.subdir("06_Solid") / f"{stem}_cad.SLDPRT"
        req = SolidWorksBuildRequest(
            output_sldprt_path=str(out_prt),
            part_unit=LengthUnit.MM,
            create_2d_sketches=self.chk_2d_sketches.isChecked(),
            create_3d_reference_curves=self.chk_3d_curves.isChecked(),
            reconstruction_mode=self.cmb_sw_mode.currentText(),  # type: ignore[arg-type]
            thicken_mm=self.spn_thicken_mm.value(),
            visible=self.chk_sw_visible.isChecked(),
        )
        self.btn_build_sw.setEnabled(False)
        self._log(
            f"[...] Connecting to SOLIDWORKS 2023 COM (mode={req.reconstruction_mode}, thicken={req.thicken_mm:.2f} mm)..."
        )
        self.tabs.setCurrentIndex(4)

        self._sw_worker = SolidWorksWorker(self.ref_set, req, self.workspace)
        self._sw_worker.finished_ok.connect(self._on_sw_done)
        self._sw_worker.failed.connect(self._on_sw_failed)
        self._sw_worker.start()

    def _on_sw_done(self, res: SolidWorksBuildResult) -> None:
        self.btn_build_sw.setEnabled(True)
        self._log(
            f"[OK] SOLIDWORKS {res.solidworks_revision} saved & verified ({res.reconstruction_mode_used}): "
            f"{res.output_sldprt_path} ({res.file_size_bytes:,} bytes)"
        )
        self._log(
            f"     Planes={len(res.planes_created)} | Sketches={len(res.sketches_created)} | "
            f"SurfaceBodies={res.sheet_body_count} | SolidBodies={res.solid_body_count}"
        )
        if res.solid_volume_mm3 is not None:
            self._log(f"     Solid Volume = {res.solid_volume_mm3:,.2f} mm^3")
        if res.curves_created:
            self._log(f"     3D Curves ({len(res.curves_created)}): {res.curves_created}")
        if res.warnings:
            self._log(f"     Warnings: {res.warnings}")

        if res.cad_inspection_stl_path:
            self.cad_verify_stl_path = res.cad_inspection_stl_path
            self.btn_inspect.setEnabled(True)
            self._on_run_inspection()

        if res.reconstruction_mode_used != "sketches_only" and res.solid_body_count == 0 and res.sheet_body_count == 0:
            QMessageBox.warning(
                self,
                "Created Sketches Only (Loft Failed)",
                f"Saved sketches/curves in:\n{res.output_sldprt_path}\n\n"
                "แต่ SOLIDWORKS สร้าง Surface/Solid ไม่สำเร็จ (Solid=0, Surface=0):\n"
                "• มักเกิดจากเลือก Section Axis ตัดตามความหนาแทนความยาว หรือมีหน้าตัดปลายเฉียง\n"
                "• ลองเปลี่ยน Section Axis ให้ตรงกับด้านที่ยาวที่สุด (หรือใช้ Alignment = none แล้วตัดแกน Z)\n"
                f"Warnings: {res.warnings}",
            )
        else:
            insp_line = f"\n{self.inspection_report.summary}" if self.inspection_report else ""
            QMessageBox.information(
                self,
                "SOLIDWORKS Build Complete",
                f"Mode: {res.reconstruction_mode_used}\n"
                f"Solid Bodies: {res.solid_body_count} | Surface Bodies: {res.sheet_body_count}\n"
                f"Saved & verified .SLDPRT:\n{res.output_sldprt_path}{insp_line}",
            )

    def _on_run_inspection(self) -> None:
        mesh_ref = self.aligned_mesh or self.current_mesh
        if mesh_ref is None or not self.cad_verify_stl_path or self.workspace is None:
            return
        tol_mm = self.spn_inspect_tol.value()
        try:
            rep = inspect_cad_vs_mesh(
                mesh_ref,
                reference_mesh_path=self.aligned_mesh_path or self.intake_path or "memory",
                cad_mesh_path=self.cad_verify_stl_path,
                tolerance_mm=tol_mm,
                workspace=self.workspace,
            )
            self.inspection_report = rep
            lines = [
                f"=== Mesh-to-CAD Deviation Report ({'PASS' if rep.passed else 'CHECK'}) ===",
                f"Reference Mesh: {rep.reference_mesh_path}",
                f"CAD Verification STL: {rep.cad_mesh_path}",
                f"Sample Points: {rep.sample_count:,} | Target Tolerance: {rep.tolerance_mm:.3f} mm",
                "",
                f"Mean Abs Deviation : {rep.mean_abs_deviation_mm:.4f} mm",
                f"RMS Error          : {rep.rms_error_mm:.4f} mm",
                f"Median Deviation   : {rep.median_deviation_mm:.4f} mm",
                f"P95 Deviation      : {rep.p95_deviation_mm:.4f} mm",
                f"Max Deviation      : {rep.max_deviation_mm:.4f} mm",
                f"Within Tolerance   : {rep.within_tolerance_fraction * 100:.2f}%",
                "",
                f"Mesh BBox (mm)     : {rep.bbox_mesh_mm[0]:.2f} x {rep.bbox_mesh_mm[1]:.2f} x {rep.bbox_mesh_mm[2]:.2f}",
                f"CAD  BBox (mm)     : {rep.bbox_cad_mm[0]:.2f} x {rep.bbox_cad_mm[1]:.2f} x {rep.bbox_cad_mm[2]:.2f}",
                f"BBox Delta (mm)    : ({rep.bbox_delta_mm[0]:+.2f}, {rep.bbox_delta_mm[1]:+.2f}, {rep.bbox_delta_mm[2]:+.2f})",
                f"Surface Area (mm^2): Mesh={rep.area_mesh_mm2:,.1f} | CAD={rep.area_cad_mm2:,.1f}",
                "",
                "3D Heatmap Legend: Green <= Tol | Yellow <= 2x Tol | Red > 2x Tol",
            ]
            self.txt_inspection.setPlainText("\n".join(lines))
            self._refresh_3d_view(
                mesh_ref,
                self.ref_set,
                heatmap_npz=rep.heatmap_data_path,
                tol_mm=tol_mm,
            )
            self._log(f"[INSPECT] {rep.summary}")
        except Exception as exc:
            QMessageBox.critical(self, "Inspection Error", str(exc))
            self._log(f"[ERROR] Inspection failed: {exc}")

    def _on_sw_failed(self, err: str) -> None:
        self.btn_build_sw.setEnabled(True)
        self._log(f"[ERROR] SOLIDWORKS build failed: {err}")
        QMessageBox.critical(self, "SOLIDWORKS Error", err)

    def closeEvent(self, event) -> None:
        try:
            self.plotter.close()
        except Exception:
            pass
        super().closeEvent(event)


def launch_app() -> int:
    """Launch the Mesh2CAD PySide6 desktop GUI."""
    app = QApplication.instance() or QApplication(sys.argv)
    win = Mesh2CadMainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(launch_app())
