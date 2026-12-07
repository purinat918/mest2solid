"""System 06 — SOLIDWORKS COM Sketch & Reference Curve Builder.

Connects to SOLIDWORKS 2023 via early-bound pywin32 COM automation
(sldworks.tlb / swconst.tlb v31.0), converts millimeter coordinates into
SOLIDWORKS internal meters, creates named Reference Planes, transforms 3D
points into sketch-local frames via ModelToSketchTransform, builds 2D spline/
circle sketches and optional 3D reference curves, saves a genuine .SLDPRT,
and verifies the saved file by re-opening and inspecting its Feature Tree.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable

from .models import (
    LengthUnit,
    ReferenceCurveSet,
    SectionCurve2D,
    SolidWorksBuildRequest,
    SolidWorksBuildResult,
)
from .project import ProjectWorkspace

SLDWORKS_TYPELIB_GUID = "{83A33D31-27C5-11CE-BFD4-00400513BB57}"
SWCONST_TYPELIB_GUID = "{4687F359-55D0-4CD3-B6CF-2EB42C11F989}"


def _require_pywin32():
    try:
        import pythoncom
        import win32com.client
    except ImportError as exc:
        raise RuntimeError(
            "pywin32 is required on Windows to automate SOLIDWORKS COM."
        ) from exc
    return pythoncom, win32com.client


class SolidWorksSession:
    """Context manager wrapping early-bound SOLIDWORKS COM lifecycle."""

    def __init__(self, visible: bool = False) -> None:
        self.visible = visible
        self._pythoncom = None
        self._win32com = None
        self.sw_mod = None
        self.const_mod = None
        self.c = None
        self.sw = None
        self.was_running = False

    def __enter__(self) -> "SolidWorksSession":
        pythoncom, client = _require_pywin32()
        self._pythoncom = pythoncom
        self._win32com = client
        pythoncom.CoInitialize()

        # Generate / load early-bound wrappers for SOLIDWORKS 2023 (v31.0)
        self.sw_mod = client.gencache.EnsureModule(SLDWORKS_TYPELIB_GUID, 0, 31, 0)
        self.const_mod = client.gencache.EnsureModule(SWCONST_TYPELIB_GUID, 0, 31, 0)
        self.c = self.const_mod.constants

        try:
            disp = client.GetActiveObject("SldWorks.Application")
            self.was_running = True
        except Exception:
            disp = client.Dispatch("SldWorks.Application")
            self.was_running = False

        self.sw = self.sw_mod.ISldWorks(disp._oleobj_)
        self.sw.Visible = bool(self.visible)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        try:
            if self.sw is not None and not self.was_running:
                self.sw.ExitApp()
        finally:
            if self._pythoncom is not None:
                self._pythoncom.CoUninitialize()

    def variant_doubles(self, values: Iterable[float]):
        """Pack flat floats into COM VT_ARRAY | VT_R8 SafeArray."""
        return self._win32com.VARIANT(
            self._pythoncom.VT_ARRAY | self._pythoncom.VT_R8,
            [float(v) for v in values],
        )


def _base_plane_for_axis(axis: str) -> str:
    return {
        "Z": "Front Plane",
        "Y": "Top Plane",
        "X": "Right Plane",
    }[axis]


def _transform_points_to_sketch(
    math_util,
    sw_mod,
    session: SolidWorksSession,
    model_to_sketch,
    points_3d_mm: list[tuple[float, float, float]],
) -> list[tuple[float, float]]:
    """Transform 3D world points (mm) into 2D sketch-local coords (meters)."""
    out: list[tuple[float, float]] = []
    for x_mm, y_mm, z_mm in points_3d_mm:
        pt_var = session.variant_doubles([x_mm * 0.001, y_mm * 0.001, z_mm * 0.001])
        mpt = sw_mod.IMathPoint(math_util.CreatePoint(pt_var)._oleobj_)
        sk_pt = sw_mod.IMathPoint(mpt.MultiplyTransform(model_to_sketch)._oleobj_)
        arr = sk_pt.ArrayData
        out.append((float(arr[0]), float(arr[1])))
    return out


def _rename_latest_feature(doc, sw_mod, desired_name: str) -> str:
    """Safely rename the most recently added feature in the feature tree."""
    try:
        feat_raw = doc.FeatureByPositionReverse(0)
        if feat_raw is not None:
            feat = sw_mod.IFeature(feat_raw._oleobj_)
            feat.Name = desired_name
            return str(feat.Name)
    except Exception:
        pass
    return desired_name


def _create_ref_plane(
    doc,
    ext,
    fm,
    sw_mod,
    c,
    base_plane: str,
    offset_mm: float,
    desired_name: str,
) -> str:
    """Create a named Reference Plane offset from a primary datum plane."""
    doc.ClearSelection2(True)
    ok = ext.SelectByID2(base_plane, "PLANE", 0.0, 0.0, 0.0, False, 0, None, 0)
    if not ok:
        raise RuntimeError(f"Failed to select base plane '{base_plane}' in SOLIDWORKS.")

    offset_m = abs(float(offset_mm)) * 0.001
    if offset_m <= 1e-7:
        constraint = c.swRefPlaneReferenceConstraint_Coincident
        dist_val = 0.0
    elif offset_mm < 0:
        constraint = (
            c.swRefPlaneReferenceConstraint_Distance
            | c.swRefPlaneReferenceConstraint_OptionFlip
        )
        dist_val = offset_m
    else:
        constraint = c.swRefPlaneReferenceConstraint_Distance
        dist_val = offset_m

    feat_raw = fm.InsertRefPlane(constraint, dist_val, 0, 0.0, 0, 0.0)
    if feat_raw is None:
        raise RuntimeError(f"InsertRefPlane failed for '{desired_name}' at {offset_mm:.3f} mm.")
    # InsertRefPlane returns an IRefPlane pointer, not IFeature; rename via FeatureByPositionReverse(0).
    actual_name = _rename_latest_feature(doc, sw_mod, desired_name)
    doc.ClearSelection2(True)
    return actual_name


def _draw_curve_in_2d_sketch(
    doc,
    ext,
    sm,
    math_util,
    sw_mod,
    session: SolidWorksSession,
    plane_name: str,
    curve: SectionCurve2D,
    fit_circles: bool,
) -> tuple[str | None, list[str]]:
    """Create a 2D Sketch on plane_name and insert a spline or circle."""
    warnings: list[str] = []
    doc.ClearSelection2(True)
    ok_sel = ext.SelectByID2(plane_name, "PLANE", 0.0, 0.0, 0.0, False, 0, None, 0)
    if not ok_sel:
        return None, [f"Could not select plane '{plane_name}' for {curve.curve_id}."]

    sm.InsertSketch(True)
    try:
        active_sk = sm.ActiveSketch
        if active_sk is None:
            return None, [f"ActiveSketch is None on '{plane_name}' for {curve.curve_id}."]
        sk = sw_mod.ISketch(active_sk._oleobj_)
        m2s = sw_mod.IMathTransform(sk.ModelToSketchTransform._oleobj_)

        sm.AddToDB = True
        sm.DisplayWhenAdded = False

        if (
            fit_circles
            and curve.primitive_fit == "circle"
            and curve.circle_center_uv_mm is not None
            and curve.circle_radius_mm is not None
        ):
            # Reconstruct 3D world center from plane origin + u/v axes
            u = curve.plane_u_axis
            v = curve.plane_v_axis
            o = curve.plane_origin_mm
            cu, cv = curve.circle_center_uv_mm
            center_3d = (
                o[0] + cu * u[0] + cv * v[0],
                o[1] + cu * u[1] + cv * v[1],
                o[2] + cu * u[2] + cv * v[2],
            )
            sk_pts = _transform_points_to_sketch(math_util, sw_mod, session, m2s, [center_3d])
            uc, vc = sk_pts[0]
            rad_m = float(curve.circle_radius_mm) * 0.001
            seg = sm.CreateCircleByRadius(uc, vc, 0.0, rad_m)
            if seg is None:
                warnings.append(f"CreateCircleByRadius returned None for {curve.curve_id}; skipped.")
                return None, warnings
        else:
            pts_3d = list(curve.sampled_points_3d_mm)
            if curve.is_closed and len(pts_3d) >= 3:
                pts_3d.append(pts_3d[0])
            sk_pts = _transform_points_to_sketch(math_util, sw_mod, session, m2s, pts_3d)
            flat: list[float] = []
            for su, sv in sk_pts:
                flat.extend([su, sv, 0.0])
            pts_var = session.variant_doubles(flat)
            seg = sm.CreateSpline2(pts_var, False)
            if seg is None:
                warnings.append(f"CreateSpline2 returned None for {curve.curve_id}.")
                return None, warnings
    finally:
        try:
            sm.AddToDB = False
            sm.DisplayWhenAdded = True
        except Exception:
            pass
        sm.InsertSketch(True)
        doc.ClearSelection2(True)

    actual_name = _rename_latest_feature(doc, sw_mod, curve.curve_id)
    return actual_name, warnings


def _create_3d_curve(
    doc,
    sw_mod,
    curve: SectionCurve2D,
    prefix: str = "CURVE_",
) -> str | None:
    """Create a 3D Curve Through XYZ Points directly in model space (meters)."""
    pts = list(curve.sampled_points_3d_mm)
    if curve.is_closed and len(pts) >= 3:
        pts.append(pts[0])
    if len(pts) < 2:
        return None

    doc.InsertCurveFileBegin()
    for x_mm, y_mm, z_mm in pts:
        doc.InsertCurveFilePoint(x_mm * 0.001, y_mm * 0.001, z_mm * 0.001)
    ok = doc.InsertCurveFileEnd()
    if not ok:
        return None
    return _rename_latest_feature(doc, sw_mod, f"{prefix}{curve.curve_id}")


def build_solidworks_part(
    ref_set: ReferenceCurveSet,
    request: SolidWorksBuildRequest,
    workspace: ProjectWorkspace | None = None,
) -> SolidWorksBuildResult:
    """Build Reference Planes, Sketches, and Curves in SOLIDWORKS and save .SLDPRT."""
    out_path = Path(request.output_sldprt_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if workspace is not None and out_path.exists():
        workspace.backup_file(out_path)

    planes_created: list[str] = []
    sketches_created: list[str] = []
    curves_created: list[str] = []
    warnings: list[str] = []
    doc = None
    doc_title = ""
    sw_rev = ""

    with SolidWorksSession(visible=request.visible) as sess:
        sw = sess.sw
        sw_mod = sess.sw_mod
        c = sess.c
        sw_rev = str(sw.RevisionNumber())

        tmpl = sw.GetUserPreferenceStringValue(c.swDefaultTemplatePart)
        if not tmpl or not os.path.exists(tmpl):
            raise FileNotFoundError(f"SOLIDWORKS default Part template missing: {tmpl}")

        raw_doc = sw.NewDocument(tmpl, 0, 0, 0)
        if raw_doc is None:
            raise RuntimeError("SOLIDWORKS NewDocument failed to return a Part document.")
        doc = sw_mod.IModelDoc2(raw_doc._oleobj_)
        doc_title = str(doc.GetTitle())

        # Align display unit system to requested part_unit
        if request.part_unit == LengthUnit.MM:
            doc.SetUserPreferenceIntegerValue(c.swUnitSystem, c.swUnitSystem_MMGS)
        elif request.part_unit == LengthUnit.INCH:
            doc.SetUserPreferenceIntegerValue(c.swUnitSystem, c.swUnitSystem_IPS)

        ext = sw_mod.IModelDocExtension(doc.Extension._oleobj_)
        sm = sw_mod.ISketchManager(doc.SketchManager._oleobj_)
        fm = sw_mod.IFeatureManager(doc.FeatureManager._oleobj_)
        math_util = sw_mod.IMathUtility(sw.GetMathUtility()._oleobj_)

        base_plane = _base_plane_for_axis(ref_set.axis)
        plane_map: dict[str, str] = {}

        # Create unique Reference Planes for each section offset present in curves
        seen_planes: dict[str, float] = {}
        for curve in ref_set.curves:
            if curve.plane_name not in seen_planes:
                seen_planes[curve.plane_name] = curve.offset_mm

        for desired_plane, offset_mm in seen_planes.items():
            actual_plane = _create_ref_plane(
                doc, ext, fm, sw_mod, c, base_plane, offset_mm, desired_plane
            )
            plane_map[desired_plane] = actual_plane
            planes_created.append(actual_plane)

        # Create Sketches and/or 3D Curves
        for curve in ref_set.curves:
            if request.create_2d_sketches:
                actual_plane = plane_map[curve.plane_name]
                sk_name, sk_warn = _draw_curve_in_2d_sketch(
                    doc,
                    ext,
                    sm,
                    math_util,
                    sw_mod,
                    sess,
                    actual_plane,
                    curve,
                    fit_circles=request.fit_circles_when_eligible,
                )
                warnings.extend(sk_warn)
                if sk_name:
                    sketches_created.append(sk_name)

            if request.create_3d_reference_curves:
                c_name = _create_3d_curve(doc, sw_mod, curve)
                if c_name:
                    curves_created.append(c_name)
                else:
                    warnings.append(f"3D curve creation failed for {curve.curve_id}.")

        doc.ForceRebuild3(False)
        if out_path.exists():
            out_path.unlink()

        save_opts = c.swSaveAsOptions_Silent
        if request.save_copy:
            save_opts |= c.swSaveAsOptions_Copy
        err_code = doc.SaveAs3(str(out_path), c.swSaveAsCurrentVersion, save_opts)
        sw.CloseDoc(doc.GetTitle())

        if err_code != 0 or not out_path.exists():
            raise RuntimeError(
                f"SOLIDWORKS SaveAs3 failed (code={err_code}) writing '{out_path}'."
            )

        # Verify file integrity by re-opening and reading actual Feature Tree
        reopen_raw, open_err, _ = sw.OpenDoc6(
            str(out_path),
            c.swDocPART,
            c.swOpenDocOptions_Silent,
            "",
            0,
            0,
        )
        feature_tail: list[str] = []
        verified_reopen = False
        if reopen_raw is not None and open_err == 0:
            reopened = sw_mod.IModelDoc2(reopen_raw._oleobj_)
            feat = reopened.FirstFeature()
            feats: list[str] = []
            while feat is not None:
                f = sw_mod.IFeature(feat._oleobj_)
                feats.append(f"{f.Name}({f.GetTypeName2()})")
                feat = f.GetNextFeature()
            feature_tail = feats[-25:]
            verified_reopen = True
            sw.CloseDoc(reopened.GetTitle())

    result = SolidWorksBuildResult(
        success=verified_reopen and out_path.exists(),
        solidworks_revision=sw_rev,
        document_title=doc_title,
        output_sldprt_path=str(out_path),
        file_exists=out_path.exists(),
        file_size_bytes=out_path.stat().st_size if out_path.exists() else 0,
        verified_reopen=verified_reopen,
        planes_created=planes_created,
        sketches_created=sketches_created,
        curves_created=curves_created,
        feature_tree_tail=feature_tail,
        warnings=warnings,
    )

    if workspace is not None:
        rep = workspace.subdir("10_Reports") / "solidworks_build_report.json"
        rep.write_text(result.model_dump_json(indent=2), encoding="utf-8")
        workspace.update_artifact("solidworks_part", str(out_path))
        workspace.update_artifact("solidworks_build_report", str(rep))
        workspace.log_event(
            "solidworks_build",
            "ok" if result.success else "failed",
            {
                "sldprt": str(out_path),
                "planes": len(planes_created),
                "sketches": len(sketches_created),
                "curves": len(curves_created),
                "verified_reopen": verified_reopen,
            },
        )
    return result
