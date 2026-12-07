# Mesh2CAD MVP API Documentation

All spatial inputs and outputs inside `mesh2cad` use **millimeters (mm)** after `intake_file` unit normalization, converting to **meters (m)** exclusively inside `mesh2cad.sw_bridge`.

## Modules

### 1. `mesh2cad.project.ProjectWorkspace`
- `initialize() -> Path`: Creates `01_Original_Mesh` through `10_Reports` and `project_manifest.json`.
- `backup_file(path) -> Path | None`: Snapshots an existing file to `10_Reports/backups/` prior to replacement.
- `log_event(step, status, details)`: Appends JSONL entry to `10_Reports/transaction_log.jsonl`.

### 2. `mesh2cad.intake`
- `intake_file(source_path, workspace, declared_unit=LengthUnit.MM, unit_confirmed=False, generate_preview=True) -> tuple[FileIntakeRecord, trimesh.Trimesh | None]`
- **Error Handling**: Raises `FileNotFoundError` for missing input; flags STEP/IGES files as `InputKind.CAD_BREP` without crashing; emits explicit `unit_warning` on unconfirmed STL files.

### 3. `mesh2cad.analyzer`
- `analyze_mesh(mesh, source_mesh_path, tolerances=None, workspace=None) -> MeshAnalysisReport`
- Computes `BoundingBoxInfo`, `MeshQualityMetrics` (`open_boundary_edges`, `non_manifold_edges`, `duplicate_vertices_estimate`, `degenerate_faces`, `aspect_ratio_p95`), dihedral curvature percentiles, `PrimitiveHint` list (`plane`, `cylinder_candidate`, `freeform`), and deterministic `recommended_strategy`.

### 4. `mesh2cad.prep`
- `prepare_mesh(mesh, original_mesh_path, workspace, tolerances=None, alignment="pca", seat_on_z0=True, fill_holes=True, target_faces=None) -> tuple[trimesh.Trimesh, MeshPrepReport]`
- Never modifies `01_Original_Mesh`; exports `cleaned_mesh.stl`, `aligned_mesh.stl`, and `prep_report.json` with exact 4x4 alignment transform.

### 5. `mesh2cad.reference`
- `compute_plane_offsets(mesh, axis="Z", num_sections=10, strategy="adaptive") -> list[float]`
- `generate_reference_curves(mesh, source_mesh_path, workspace=None, axis="Z", num_sections=10, strategy="adaptive", tolerances=None, max_points_per_curve=48, fit_circles=True) -> ReferenceCurveSet`
- **Algorithm**: Uses dihedral curvature energy + cross-sectional perimeter gradient to concentrate planes where shape complexity is high; stitches 2D intersection segments with KD-tree + NetworkX; detects circular profiles algebraically (`circle_fit_rmse_mm`); fits periodic/open B-splines via `scipy.interpolate.splprep`.

### 6. `mesh2cad.sw_bridge`
- `build_solidworks_part(ref_set, request, workspace=None) -> SolidWorksBuildResult`
- **Early Binding**: Loads `sldworks.tlb` (`{83A33D31-27C5-11CE-BFD4-00400513BB57}`, v31.0) and `swconst.tlb` (`{4687F359-55D0-4CD3-B6CF-2EB42C11F989}`, v31.0).
- **COM Safety**: Wraps returned pointers (`ISldWorks`, `IModelDoc2`, `IModelDocExtension`, `ISketchManager`, `IFeatureManager`, `IMathUtility`), projects world mm -> sketch-local meters via `ISketch.ModelToSketchTransform`, packs SafeArrays as `VT_ARRAY | VT_R8`, saves via `SaveAs3`, and re-opens via `OpenDoc6` to verify feature tree integrity.
