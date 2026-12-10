"""Strongly-typed Pydantic data contracts for Mesh2CAD MVP pipeline.

All spatial dimensions in internal analysis, preparation, and reference curve
data structures are normalized to millimeters (mm) once the user confirms
the input file unit. Conversion to SOLIDWORKS internal meters (m) happens
strictly at the COM bridge boundary.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class LengthUnit(str, Enum):
    """Supported physical units for mesh coordinates."""

    MM = "mm"
    CM = "cm"
    M = "m"
    INCH = "inch"

    def to_mm_factor(self) -> float:
        """Return multiplicative factor to convert this unit to millimeters."""
        factors = {
            LengthUnit.MM: 1.0,
            LengthUnit.CM: 10.0,
            LengthUnit.M: 1000.0,
            LengthUnit.INCH: 25.4,
        }
        return factors[self]


class InputKind(str, Enum):
    """Distinguishes tessellated mesh formats from native/neutral CAD B-Rep."""

    MESH = "mesh"
    CAD_BREP = "cad_brep"
    UNKNOWN = "unknown"


class ToleranceProfile(BaseModel):
    """User-configurable engineering tolerances in millimeters (mm)."""

    unit: LengthUnit = LengthUnit.MM
    curve_fit_tolerance_mm: float = Field(default=0.05, gt=0.0)
    simplify_tolerance_mm: float = Field(default=0.02, gt=0.0)
    contour_merge_tolerance_mm: float = Field(default=0.05, gt=0.0)
    planar_residual_tolerance_mm: float = Field(default=0.10, gt=0.0)
    cylinder_residual_tolerance_mm: float = Field(default=0.15, gt=0.0)
    measurement_method: str = (
        "Point-to-surface / chordal deviation in millimeters (mm) relative to cleaned mesh"
    )


class FileIntakeRecord(BaseModel):
    """Output of System 01 — File Intake System."""

    project_name: str
    project_root: str
    source_file_name: str
    original_copy_path: str
    sha256: str
    file_extension: str
    file_size_bytes: int
    input_kind: InputKind
    declared_unit: LengthUnit
    unit_confirmed_by_user: bool = False
    unit_warning: str | None = None
    vertex_count: int = 0
    face_count: int = 0
    preview_image_path: str | None = None
    created_at_utc: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class BoundingBoxInfo(BaseModel):
    """Axis-aligned bounding box in millimeters (mm)."""

    min_xyz_mm: tuple[float, float, float]
    max_xyz_mm: tuple[float, float, float]
    dimensions_mm: tuple[float, float, float]
    center_mm: tuple[float, float, float]
    diagonal_mm: float


class MeshQualityMetrics(BaseModel):
    """Mesh topology and defect diagnostics (System 02-D)."""

    is_watertight: bool
    is_winding_consistent: bool
    open_boundary_edges: int
    non_manifold_edges: int
    duplicate_vertices_estimate: int
    degenerate_faces: int
    euler_number: int
    connected_components: int
    edge_length_min_mm: float
    edge_length_median_mm: float
    edge_length_max_mm: float
    aspect_ratio_p95: float


class PrimitiveHint(BaseModel):
    """Preliminary geometric region hint detected on the mesh."""

    kind: Literal["plane", "cylinder_candidate", "freeform"]
    description: str
    normal_or_axis: tuple[float, float, float] | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    area_fraction: float = Field(ge=0.0, le=1.0)
    estimated_radius_mm: float | None = None


class MeshAnalysisReport(BaseModel):
    """Full diagnostic output of System 02 — Mesh Analyzer."""

    source_mesh_path: str
    unit: LengthUnit = LengthUnit.MM
    vertex_count: int
    triangle_count: int
    surface_area_mm2: float
    volume_mm3: float | None = None
    bounding_box: BoundingBoxInfo
    quality: MeshQualityMetrics
    curvature_summary: dict[str, float]
    primitive_hints: list[PrimitiveHint] = Field(default_factory=list)
    recommended_strategy: str
    warnings: list[str] = Field(default_factory=list)


class MeshPrepReport(BaseModel):
    """Output of System 03 — Mesh Preparation (non-destructive)."""

    original_mesh_path: str
    cleaned_mesh_path: str
    aligned_mesh_path: str
    vertices_before: int
    vertices_after: int
    faces_before: int
    faces_after: int
    duplicate_vertices_removed: int
    degenerate_faces_removed: int
    small_components_removed: int
    normals_fixed: bool
    holes_filled: int
    smooth_iterations: int = 0
    decimated: bool = False
    target_faces_applied: int | None = None
    alignment_method: Literal["none", "pca", "z_up_pca", "custom_matrix"]
    alignment_matrix_4x4: list[list[float]]
    bounding_box_after_mm: BoundingBoxInfo


class SectionCurve2D(BaseModel):
    """A single ordered contour on a section plane."""

    curve_id: str
    plane_name: str
    axis: Literal["X", "Y", "Z", "CUSTOM"]
    offset_mm: float
    plane_origin_mm: tuple[float, float, float]
    plane_normal: tuple[float, float, float]
    plane_u_axis: tuple[float, float, float]
    plane_v_axis: tuple[float, float, float]
    is_closed: bool
    primitive_fit: Literal["spline", "circle", "polyline"] = "spline"
    circle_center_uv_mm: tuple[float, float] | None = None
    circle_radius_mm: float | None = None
    circle_fit_rmse_mm: float | None = None
    raw_point_count: int
    sampled_points_3d_mm: list[tuple[float, float, float]]
    sampled_points_2d_mm: list[tuple[float, float]]
    bspline_degree: int | None = None
    bspline_knots: list[float] | None = None
    bspline_control_points_3d_mm: list[tuple[float, float, float]] | None = None
    chord_length_mm: float
    fit_max_error_mm: float


class ReferenceCurveSet(BaseModel):
    """Output of System 05 — Reference Generator."""

    source_mesh_path: str
    axis: Literal["X", "Y", "Z", "SPINE"]
    strategy: Literal["uniform", "adaptive"]
    plane_offsets_mm: list[float]
    curves: list[SectionCurve2D]
    total_planes: int
    total_curves: int
    export_json_path: str | None = None


class SolidWorksBuildRequest(BaseModel):
    """Configuration for System 06/07/09 — CAD Sketch, Surface & Solid Builder."""

    output_sldprt_path: str
    part_unit: LengthUnit = LengthUnit.MM
    create_2d_sketches: bool = True
    create_3d_reference_curves: bool = False
    fit_circles_when_eligible: bool = True
    reconstruction_mode: Literal[
        "sketches_only",
        "auto_solid",
        "surface_loft",
        "solid_loft",
        "surface_thicken",
    ] = "auto_solid"
    thicken_mm: float = Field(default=3.0, gt=0.0)
    thicken_direction: Literal["side1", "side2", "both"] = "side1"
    export_inspection_stl: bool = True
    visible: bool = False
    save_copy: bool = False


class SolidWorksBuildResult(BaseModel):
    """Verified outcome from real SOLIDWORKS COM execution."""

    success: bool
    solidworks_revision: str
    document_title: str
    output_sldprt_path: str
    cad_inspection_stl_path: str | None = None
    file_exists: bool
    file_size_bytes: int
    verified_reopen: bool
    reconstruction_mode_used: str = "sketches_only"
    planes_created: list[str] = Field(default_factory=list)
    sketches_created: list[str] = Field(default_factory=list)
    curves_created: list[str] = Field(default_factory=list)
    surface_features_created: list[str] = Field(default_factory=list)
    solid_features_created: list[str] = Field(default_factory=list)
    sheet_body_count: int = 0
    solid_body_count: int = 0
    solid_volume_mm3: float | None = None
    solid_surface_area_mm2: float | None = None
    feature_tree_tail: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error: str | None = None


class CADInspectionReport(BaseModel):
    """Output of System 10 — Mesh-to-CAD Deviation & Accuracy Verification."""

    reference_mesh_path: str
    cad_mesh_path: str
    sample_count: int
    tolerance_mm: float
    mean_abs_deviation_mm: float
    rms_error_mm: float
    median_deviation_mm: float
    p95_deviation_mm: float
    max_deviation_mm: float
    within_tolerance_fraction: float
    bbox_mesh_mm: tuple[float, float, float]
    bbox_cad_mm: tuple[float, float, float]
    bbox_delta_mm: tuple[float, float, float]
    area_mesh_mm2: float
    area_cad_mm2: float
    volume_mesh_mm3: float | None = None
    volume_cad_mm3: float | None = None
    passed: bool
    heatmap_data_path: str | None = None
    summary: str
