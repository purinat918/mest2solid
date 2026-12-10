"""System 06 / 07 / 09 — SOLIDWORKS COM Sketch, Surface & Solid Builder.

Connects to SOLIDWORKS 2023 via early-bound pywin32 COM automation
(sldworks.tlb / swconst.tlb v31.0), converts millimeter coordinates into
SOLIDWORKS internal meters, creates named Reference Planes, transforms 3D
points into sketch-local frames via ModelToSketchTransform, builds 2D spline/
circle sketches and optional 3D reference curves, lofts Surface / Solid
bodies (including Fiberglass Thicken Surface -> Solid), saves a genuine
.SLDPRT, and verifies the saved file by re-opening and inspecting bodies
and the Feature Tree.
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
    actual_name = _rename_latest_feature(doc, sw_mod, desired_name)
    doc.ClearSelection2(True)
    return actual_name


def _create_custom_plane(
    doc,
    sw_mod,
    session: SolidWorksSession,
    origin_mm: tuple[float, float, float],
    u_axis: tuple[float, float, float],
    v_axis: tuple[float, float, float],
    desired_name: str,
) -> str:
    """Create a custom 3D tilted Reference Plane via CreatePlaneFixed2 (in meters)."""
    doc.ClearSelection2(True)
    ox, oy, oz = origin_mm[0] * 0.001, origin_mm[1] * 0.001, origin_mm[2] * 0.001
    step = 0.02  # 20 mm basis span in meters
    p1 = session.variant_doubles([ox, oy, oz])
    p2 = session.variant_doubles([ox + u_axis[0] * step, oy + u_axis[1] * step, oz + u_axis[2] * step])
    p3 = session.variant_doubles([ox + v_axis[0] * step, oy + v_axis[1] * step, oz + v_axis[2] * step])
    plane_raw = doc.CreatePlaneFixed2(p1, p2, p3, True)
    if plane_raw is None:
        raise RuntimeError(f"CreatePlaneFixed2 failed for custom plane '{desired_name}'.")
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


def _select_primary_sketch_segments(
    doc,
    ext,
    sw_mod,
    sketch_names: list[str],
) -> int:
    """Select the first segment of each sketch with Mark=1 for Loft/Blend operations."""
    sel_mgr = sw_mod.ISelectionMgr(doc.SelectionManager._oleobj_)
    sel_data = sw_mod.ISelectData(sel_mgr.CreateSelectData()._oleobj_)
    sel_data.Mark = 1

    segs = []
    for sname in sketch_names:
        doc.ClearSelection2(True)
        if not ext.SelectByID2(sname, "SKETCH", 0.0, 0.0, 0.0, False, 0, None, 0):
            continue
        feat_raw = sel_mgr.GetSelectedObject6(1, -1)
        if feat_raw is None:
            continue
        feat = sw_mod.IFeature(feat_raw._oleobj_)
        sk_raw = feat.GetSpecificFeature2()
        if sk_raw is None:
            continue
        sk = sw_mod.ISketch(sk_raw._oleobj_)
        seg_arr = sk.GetSketchSegments()
        if seg_arr:
            segs.append(sw_mod.ISketchSegment(seg_arr[0]._oleobj_))

    doc.ClearSelection2(True)
    selected = 0
    for idx, seg in enumerate(segs):
        if seg.Select4(idx > 0, sel_data):
            selected += 1
    return selected


def _body_counts(part, c) -> tuple[int, int]:
    """Return (sheet_body_count, solid_body_count)."""
    sheets = part.GetBodies2(c.swSheetBody, False) or ()
    solids = part.GetBodies2(c.swSolidBody, False) or ()
    return len(sheets), len(solids)


def _create_surface_loft(
    doc,
    ext,
    part,
    sw_mod,
    c,
    sketch_names: list[str],
    feature_name: str = "LOFT_SURFACE_001",
) -> tuple[str | None, str | None]:
    """Loft a smooth surface sheet across ordered sketch profiles."""
    candidate_sets: list[tuple[list[str], bool, str | None]] = [
        (sketch_names, True, None),
        (sketch_names, False, None),
    ]
    if len(sketch_names) >= 4:
        candidate_sets.append((sketch_names[:-1], False, f"Skipped grazing end profile '{sketch_names[-1]}' for clean Loft."))
        candidate_sets.append((sketch_names[1:], False, f"Skipped grazing start profile '{sketch_names[0]}' for clean Loft."))

    before_sheets, _ = _body_counts(part, c)
    for names, keep_tan, note in candidate_sets:
        if _select_primary_sketch_segments(doc, ext, sw_mod, names) < 2:
            continue
        doc.InsertLoftRefSurface2(False, keep_tan, False, 1.0, 0, 0)
        doc.ClearSelection2(True)
        after_sheets, _ = _body_counts(part, c)
        if after_sheets > before_sheets:
            return _rename_latest_feature(doc, sw_mod, feature_name), note
    return None, None


def _prune_error_features(doc, ext, sw_mod) -> list[str]:
    """Delete rebuild-error features (failed lofts/knits) so the part saves cleanly."""
    bad: list[str] = []
    feat = doc.FirstFeature()
    while feat is not None:
        f = sw_mod.IFeature(feat._oleobj_)
        try:
            res = f.GetErrorCode2()
            code, is_warn = (res if isinstance(res, tuple) else (res, False))
        except Exception:
            code, is_warn = 0, False
        if code and not is_warn:
            bad.append(str(f.Name))
        feat = f.GetNextFeature()
    removed: list[str] = []
    for nm in bad:
        doc.ClearSelection2(True)
        if ext.SelectByID2(nm, "BODYFEATURE", 0.0, 0.0, 0.0, False, 0, None, 0):
            ext.DeleteSelection2(0)
            removed.append(nm)
        doc.ClearSelection2(True)
    return removed


def _resample_curve_uniform(curve: SectionCurve2D, n: int) -> SectionCurve2D:
    """Return a copy of `curve` whose 3D sample points are evenly spaced by arc length.

    Raw section samples can be unevenly clustered; the resulting splines may be
    rejected by SOLIDWORKS Loft. Uniform arc-length points give a well-behaved spline.
    """
    import numpy as np

    pts = np.asarray(curve.sampled_points_3d_mm, dtype=float)
    if curve.is_closed and len(pts) >= 3:
        pts = np.vstack([pts, pts[:1]])
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    s = np.r_[0.0, np.cumsum(seg)]
    if s[-1] < 1e-9 or n < 4:
        return curve
    count = n + 1 if curve.is_closed else n
    t = np.linspace(0.0, s[-1], count)
    new = np.column_stack([np.interp(t, s, pts[:, k]) for k in range(3)])
    if curve.is_closed:
        new = new[:-1]
    return curve.model_copy(update={"sampled_points_3d_mm": [tuple(map(float, r)) for r in new]})


def _knit_all_sheets(
    doc,
    ext,
    fm,
    part,
    sw_mod,
    c,
    feature_name: str = "KNIT_SURFACE_001",
) -> tuple[str | None, str | None]:
    """Knit every sheet body in the part into as few surface bodies as possible."""
    sheets = part.GetBodies2(c.swSheetBody, False) or ()
    if len(sheets) < 2:
        return None, "Nothing to knit (fewer than 2 surface bodies)."
    before = len(sheets)
    names = [str(sw_mod.IBody2(s._oleobj_).Name) for s in sheets]
    last_err = None
    for tol_m in (1e-5, 1e-4, 5e-4, 1e-3):
        doc.ClearSelection2(True)
        for k, nm in enumerate(names):
            ext.SelectByID2(nm, "SURFACEBODY", 0.0, 0.0, 0.0, k > 0, 1, None, 0)
        try:
            feat = fm.InsertSewRefSurface(False, False, True, tol_m, 0.0)
        except Exception as exc:  # pragma: no cover - COM failure
            last_err = str(exc)
            continue
        doc.ClearSelection2(True)
        after, _ = _body_counts(part, c)
        if feat is not None and after < before:
            note = None if after == 1 else f"Knit left {after} separate surface bodies (gap > {tol_m * 1000:.3f} mm)."
            return _rename_latest_feature(doc, sw_mod, feature_name), note
        if feat is not None:
            doc.EditUndo2(1)  # discard no-op knit so the next tolerance starts clean
    return None, f"Surface Knit failed ({last_err or 'no bodies merged'})."


def _create_segmented_surface_loft(
    doc,
    ext,
    fm,
    part,
    sw_mod,
    c,
    sketch_names: list[str],
    feature_name: str = "LOFT_SEG",
    resketch=None,
) -> tuple[list[str], list[str]]:
    """Fallback: loft each adjacent profile pair separately, then knit the patches.

    A single multi-profile loft is rejected by SOLIDWORKS for strongly curved
    fan-plane sections (e.g. wheel-arch fender flares). Pairwise patches share
    their boundary sketch exactly, so they knit back into one surface body.

    `resketch(sketch_name, n_points) -> new_sketch_name | None` (optional) builds an
    arc-length-resampled copy of a profile on the same plane. When given, all
    profiles are resampled once (n=48) so neighbouring patches share edges; pairs that
    still fail are retried with other point counts.
    """
    features: list[str] = []
    notes: list[str] = []
    names = list(sketch_names)
    if resketch is not None:
        rs = [resketch(nm, 48) for nm in names]
        if all(rs):
            names = rs  # type: ignore[assignment]
            notes.append("Segmented loft uses arc-length-resampled profiles (48 pts).")
    for i in range(len(names) - 1):
        pair = [names[i], names[i + 1]]
        feat, _ = _create_surface_loft(
            doc, ext, part, sw_mod, c, pair, feature_name=f"{feature_name}_{i + 1:03d}"
        )
        if not feat and resketch is not None:
            for n_pts in (64, 32, 24):
                alt = [resketch(sketch_names[i], n_pts), resketch(sketch_names[i + 1], n_pts)]
                if not all(alt):
                    continue
                feat, _ = _create_surface_loft(
                    doc, ext, part, sw_mod, c, alt, feature_name=f"{feature_name}_{i + 1:03d}"
                )
                if feat:
                    notes.append(f"Segment {i + 1} lofted using {n_pts}-point resampled profiles.")
                    break
        if feat:
            features.append(feat)
        else:
            notes.append(f"Segment loft failed between '{sketch_names[i]}' and '{sketch_names[i + 1]}'.")
    if len(features) >= 2:
        knit, knit_note = _knit_all_sheets(doc, ext, fm, part, sw_mod, c)
        if knit:
            features.append(knit)
        if knit_note:
            notes.append(knit_note)
    return features, notes


def _create_solid_loft(
    doc,
    ext,
    part,
    sw_mod,
    c,
    sketch_names: list[str],
    feature_name: str = "LOFT_SOLID_001",
) -> tuple[str | None, str | None]:
    """Loft a closed watertight solid directly across closed sketch profiles."""
    candidate_sets: list[tuple[list[str], bool, str | None]] = [
        (sketch_names, True, None),
        (sketch_names, False, None),
    ]
    if len(sketch_names) >= 4:
        candidate_sets.append((sketch_names[:-1], False, f"Skipped grazing end profile '{sketch_names[-1]}' for clean Solid Loft."))
        candidate_sets.append((sketch_names[1:], False, f"Skipped grazing start profile '{sketch_names[0]}' for clean Solid Loft."))

    _, before_solids = _body_counts(part, c)
    for names, keep_tan, note in candidate_sets:
        if _select_primary_sketch_segments(doc, ext, sw_mod, names) < 2:
            continue
        doc.InsertProtrusionBlend2(False, keep_tan, False)
        doc.ClearSelection2(True)
        _, after_solids = _body_counts(part, c)
        if after_solids > before_solids:
            return _rename_latest_feature(doc, sw_mod, feature_name), note
    return None, None


def _thicken_latest_surface(
    doc,
    ext,
    fm,
    part,
    sw_mod,
    c,
    thicken_mm: float,
    direction: str = "side1",
    feature_name: str = "THICKEN_SOLID_001",
) -> tuple[str | None, str | None]:
    """Thicken the latest sheet surface body into a SOLIDWORKS Solid Body."""
    sheets = part.GetBodies2(c.swSheetBody, False) or ()
    if not sheets:
        return None, "No surface sheet body available to thicken."
    body = sw_mod.IBody2(sheets[-1]._oleobj_)
    body_name = str(body.Name)

    dir_map = {
        "side1": c.swThickenDirection_Side1,
        "side2": c.swThickenDirection_Side2,
        "both": c.swThickenDirection_Both,
    }
    primary_dir = dir_map.get(direction, c.swThickenDirection_Side1)

    # Requested thickness first; if the skin is too tightly curved (radius < thickness)
    # SOLIDWORKS leaves a rebuild-error feature, so step down and report the change.
    ladder = [float(thicken_mm)] + [t for t in (2.5, 2.0, 1.5, 1.0) if t < float(thicken_mm) - 1e-9]

    _, before_solids = _body_counts(part, c)
    attempts = [primary_dir]
    if direction == "side1":
        attempts.append(c.swThickenDirection_Side2)

    for t_mm in ladder:
        thickness_m = t_mm * 0.001
        for d_flag in attempts:
            doc.ClearSelection2(True)
            ok_sel = ext.SelectByID2(body_name, "SURFACEBODY", 0.0, 0.0, 0.0, False, 1, None, 0)
            if not ok_sel:
                continue
            fm.FeatureBossThicken(thickness_m, d_flag, 0, False, True, True, True)
            doc.ClearSelection2(True)
            _prune_error_features(doc, ext, sw_mod)  # drop failed thicken attempts
            _, after_solids = _body_counts(part, c)
            if after_solids > before_solids:
                actual = _rename_latest_feature(doc, sw_mod, feature_name)
                notes = []
                if d_flag != primary_dir:
                    notes.append("Thicken succeeded using opposite normal side (Side2).")
                if abs(t_mm - float(thicken_mm)) > 1e-9:
                    notes.append(
                        f"Requested thickness {float(thicken_mm):.2f} mm failed (tight curvature); "
                        f"built with {t_mm:.2f} mm instead."
                    )
                return actual, " ".join(notes) or None

    return None, f"FeatureBossThicken ({thicken_mm:.2f} mm and thinner) could not thicken surface '{body_name}' (check tight curvature or self-intersection)."


def _surface_loft_auto(
    doc,
    ext,
    fm,
    part,
    sw_mod,
    c,
    sketch_names: list[str],
    resketch=None,
) -> tuple[list[str], list[str]]:
    """Single multi-profile Surface Loft; on failure fall back to segmented loft + knit."""
    feat, note = _create_surface_loft(doc, ext, part, sw_mod, c, sketch_names)
    notes: list[str] = [note] if note else []
    if feat:
        return [feat], notes
    notes.append("Single multi-profile Surface Loft rejected; retrying as segmented lofts + knit.")
    feats, seg_notes = _create_segmented_surface_loft(
        doc, ext, fm, part, sw_mod, c, sketch_names, resketch=resketch
    )
    return feats, notes + seg_notes


def build_solidworks_part(
    ref_set: ReferenceCurveSet,
    request: SolidWorksBuildRequest,
    workspace: ProjectWorkspace | None = None,
) -> SolidWorksBuildResult:
    """Build Planes, Sketches, optional Surface/Solid bodies in SOLIDWORKS and save .SLDPRT."""
    out_path = Path(request.output_sldprt_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if workspace is not None and out_path.exists():
        workspace.backup_file(out_path)

    planes_created: list[str] = []
    sketches_created: list[str] = []
    primary_sketch_names: list[str] = []
    primary_closed_flags: list[bool] = []
    sketch_to_curve: dict[str, tuple[SectionCurve2D, str]] = {}
    curves_created: list[str] = []
    surface_features_created: list[str] = []
    solid_features_created: list[str] = []
    warnings: list[str] = []
    doc_title = ""
    sw_rev = ""
    mode_used = request.reconstruction_mode

    need_sketches = request.create_2d_sketches or (request.reconstruction_mode != "sketches_only")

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
        part = sw_mod.IPartDoc(raw_doc._oleobj_)
        doc_title = str(doc.GetTitle())

        if request.part_unit == LengthUnit.MM:
            doc.SetUserPreferenceIntegerValue(c.swUnitSystem, c.swUnitSystem_MMGS)
        elif request.part_unit == LengthUnit.INCH:
            doc.SetUserPreferenceIntegerValue(c.swUnitSystem, c.swUnitSystem_IPS)

        ext = sw_mod.IModelDocExtension(doc.Extension._oleobj_)
        sm = sw_mod.ISketchManager(doc.SketchManager._oleobj_)
        fm = sw_mod.IFeatureManager(doc.FeatureManager._oleobj_)
        math_util = sw_mod.IMathUtility(sw.GetMathUtility()._oleobj_)

        plane_map: dict[str, str] = {}

        seen_planes: dict[str, SectionCurve2D] = {}
        for curve in ref_set.curves:
            if curve.plane_name not in seen_planes:
                seen_planes[curve.plane_name] = curve

        for desired_plane, rep_curve in seen_planes.items():
            if rep_curve.axis == "CUSTOM" or ref_set.axis == "SPINE":
                actual_plane = _create_custom_plane(
                    doc,
                    sw_mod,
                    sess,
                    rep_curve.plane_origin_mm,
                    rep_curve.plane_u_axis,
                    rep_curve.plane_v_axis,
                    desired_plane,
                )
            else:
                base_plane = _base_plane_for_axis(ref_set.axis)
                actual_plane = _create_ref_plane(
                    doc, ext, fm, sw_mod, c, base_plane, rep_curve.offset_mm, desired_plane
                )
            plane_map[desired_plane] = actual_plane
            planes_created.append(actual_plane)

        for curve in ref_set.curves:
            if need_sketches:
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
                    if curve.curve_id.endswith("_C01"):
                        primary_sketch_names.append(sk_name)
                        primary_closed_flags.append(curve.is_closed)
                        sketch_to_curve[sk_name] = (curve, actual_plane)

            if request.create_3d_reference_curves:
                c_name = _create_3d_curve(doc, sw_mod, curve)
                if c_name:
                    curves_created.append(c_name)
                else:
                    warnings.append(f"3D curve creation failed for {curve.curve_id}.")

        def _resketch(sketch_name: str, n_points: int) -> str | None:
            """Create an arc-length-resampled copy of a primary profile on its plane."""
            entry = sketch_to_curve.get(sketch_name)
            if entry is None:
                return None
            cv, plane_nm = entry
            rs_curve = _resample_curve_uniform(cv, n_points).model_copy(
                update={"curve_id": f"{cv.curve_id}_RS{n_points}"}
            )
            new_name, _w = _draw_curve_in_2d_sketch(
                doc, ext, sm, math_util, sw_mod, sess, plane_nm, rs_curve,
                fit_circles=False,
            )
            return new_name

        # Surface & Solid Reconstruction (System 07 / 09)
        if request.reconstruction_mode != "sketches_only" and len(primary_sketch_names) >= 2:
            eff_mode = request.reconstruction_mode
            if eff_mode == "auto_solid":
                eff_mode = "solid_loft" if all(primary_closed_flags) else "surface_thicken"
            mode_used = eff_mode

            if eff_mode == "solid_loft":
                sfeat, snote = _create_solid_loft(doc, ext, part, sw_mod, c, primary_sketch_names)
                if snote:
                    warnings.append(snote)
                if sfeat:
                    solid_features_created.append(sfeat)
                else:
                    warnings.append("Direct closed Solid Loft failed; falling back to Surface Loft.")
                    surf_fs, surf_notes = _surface_loft_auto( doc, ext, fm, part, sw_mod, c, primary_sketch_names, resketch=_resketch )
                    warnings.extend(surf_notes)
                    surface_features_created.extend(surf_fs)
            elif eff_mode in ("surface_loft", "surface_thicken"):
                surf_fs, surf_notes = _surface_loft_auto( doc, ext, fm, part, sw_mod, c, primary_sketch_names, resketch=_resketch )
                warnings.extend(surf_notes)
                if surf_fs:
                    surface_features_created.extend(surf_fs)
                    if eff_mode == "surface_thicken":
                        n_sheets, _ = _body_counts(part, c)
                        if n_sheets != 1:
                            warnings.append(
                                f"Thicken skipped: expected 1 knitted surface body but found {n_sheets}."
                            )
                        else:
                            th_f, th_note = _thicken_latest_surface(
                                doc,
                                ext,
                                fm,
                                part,
                                sw_mod,
                                c,
                                thicken_mm=request.thicken_mm,
                                direction=request.thicken_direction,
                            )
                            if th_note:
                                warnings.append(th_note)
                            if th_f:
                                solid_features_created.append(th_f)
                else:
                    warnings.append("Surface Loft could not be generated across section sketches.")

        doc.ForceRebuild3(False)
        pruned = _prune_error_features(doc, ext, sw_mod)
        if pruned:
            warnings.append(f"Removed rebuild-error features before save: {', '.join(pruned)}.")
            doc.ForceRebuild3(False)
        if out_path.exists():
            out_path.unlink()

        save_opts = c.swSaveAsOptions_Silent
        if request.save_copy:
            save_opts |= c.swSaveAsOptions_Copy
        err_code = doc.SaveAs3(str(out_path), c.swSaveAsCurrentVersion, save_opts)

        # Export high-res binary STL in mm for automated Mesh-to-CAD Deviation Inspection
        cad_verify_stl: Path | None = None
        if request.export_inspection_stl:
            sh_now, sol_now = _body_counts(part, c)
            if (sh_now + sol_now) > 0:
                if workspace is not None:
                    insp_stl = workspace.subdir("07_Inspection") / f"{out_path.stem}_verify.stl"
                else:
                    insp_stl = out_path.with_name(f"{out_path.stem}_verify.stl")
                if insp_stl.exists():
                    insp_stl.unlink()
                sw.SetUserPreferenceIntegerValue(c.swExportStlUnits, c.swMM)
                sw.SetUserPreferenceToggle(c.swSTLBinaryFormat, True)
                sw.SetUserPreferenceToggle(c.swSTLDontTranslateToPositive, True)
                sw.SetUserPreferenceIntegerValue(c.swSTLQuality, c.swSTLQuality_Fine)
                stl_err = doc.SaveAs3(str(insp_stl), c.swSaveAsCurrentVersion, c.swSaveAsOptions_Silent)
                if stl_err == 0 and insp_stl.exists():
                    cad_verify_stl = insp_stl

        sw.CloseDoc(doc.GetTitle())

        if err_code != 0 or not out_path.exists():
            raise RuntimeError(
                f"SOLIDWORKS SaveAs3 failed (code={err_code}) writing '{out_path}'."
            )

        # Verify file integrity by re-opening and inspecting Feature Tree & Solid/Sheet bodies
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
        sheet_count = 0
        solid_count = 0
        solid_vol_mm3: float | None = None
        solid_area_mm2: float | None = None

        if reopen_raw is not None and open_err == 0:
            reopened = sw_mod.IModelDoc2(reopen_raw._oleobj_)
            reopened_part = sw_mod.IPartDoc(reopen_raw._oleobj_)
            sheet_count, solid_count = _body_counts(reopened_part, c)
            solids = reopened_part.GetBodies2(c.swSolidBody, False) or ()
            if solids:
                try:
                    sb = sw_mod.IBody2(solids[0]._oleobj_)
                    mp = sb.GetMassProperties(0)
                    if mp and len(mp) >= 5:
                        solid_vol_mm3 = float(mp[3]) * 1e9
                        solid_area_mm2 = float(mp[4]) * 1e6
                except Exception:
                    pass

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
        cad_inspection_stl_path=str(cad_verify_stl) if cad_verify_stl else None,
        file_exists=out_path.exists(),
        file_size_bytes=out_path.stat().st_size if out_path.exists() else 0,
        verified_reopen=verified_reopen,
        reconstruction_mode_used=mode_used,
        planes_created=planes_created,
        sketches_created=sketches_created,
        curves_created=curves_created,
        surface_features_created=surface_features_created,
        solid_features_created=solid_features_created,
        sheet_body_count=sheet_count,
        solid_body_count=solid_count,
        solid_volume_mm3=solid_vol_mm3,
        solid_surface_area_mm2=solid_area_mm2,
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
                "mode": mode_used,
                "planes": len(planes_created),
                "sketches": len(sketches_created),
                "surfaces": len(surface_features_created),
                "solids": solid_count,
                "volume_mm3": solid_vol_mm3,
            },
        )
    return result
