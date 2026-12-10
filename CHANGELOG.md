# Changelog — Mesh2CAD AI Workshop

Every Git push / version bump MUST append what was **Added**, **Changed**, **Fixed**, and **Verified** here so both humans and AI agents can trace exact progress across sessions.

---

## [Unreleased]
### Planned Next (v0.4.3)
- Auto-pick denser `SPINE` section count from arch angle (target <= ~8 deg per section) instead of manual `--sections 20`
- Edge-fidelity: extend first/last arch sections to the true open boundary (Level 3 `Max` ~17 mm at ends)
- Support Multi-Contour Loft (`_C02`, `_C03`...) & `mesh.split()` component decomposition (`Level 5` Diffuser)

---

## [0.4.2] - 2026-12-10 — Level 3 Fender Flare: Segmented Loft + Knit Fallback (`P0-B` / TASK-01 partial)
### Root cause found (SOLIDWORKS 2023 SP5, real COM tests)
- A single 8-profile `InsertLoftRefSurface2` on the `SPINE` fan-plane sections is rejected (`Solids=0`). Pairwise lofts succeed except one pair whose raw (unevenly spaced) spline is rejected in context; the same pair loft succeeds after arc-length resampling.
- `Surface Knit` (`InsertSewRefSurface`) only works when bodies are selected with `Mark=1` (`SelectByID2(name, "SURFACEBODY", ..., Mark=1)`).
- `SaveAs3` returned `code=64` (rebuild error) when failed Thicken/Knit features stayed in the tree.

### Added
- **Segmented Loft + Knit fallback (`src/mesh2cad/sw_bridge.py`)**: `_surface_loft_auto` -> single loft, else `_create_segmented_surface_loft` (adjacent pair lofts on 48-pt arc-length-resampled profiles, per-pair retry with 64/32/24 pts) -> `_knit_all_sheets` (tolerance ladder 0.01/0.1/0.5/1.0 mm).
- `_resample_curve_uniform` (uniform arc-length resampling; unit test added).
- `_prune_error_features`: deletes rebuild-error features before save so `.SLDPRT` saves cleanly.
- **Thicken ladder**: if the requested thickness fails (tight curvature) retry 2.5/2.0/1.5/1.0 mm and report the thickness actually built in warnings; failed attempts are pruned.

### Verified (real SOLIDWORKS 2023 COM)
- `Level3_Auto_Fender_Flare_Lip.stl`, `axis=SPINE`, `surface_thicken`:
  - 8 sections, 3 mm: surface knitted to 1 body, Thicken failed (`Solids=0`) -> 1 mm: `1 Solid Body`, `35,891 mm^3`, `Mean=2.53 mm` (sagitta error: 8 sections over a ~180 deg arch is too coarse).
  - **20 sections, 3 mm: `1 Solid Body`, `117,820 mm^3`, `Mean=0.426 mm`, `RMS=1.142 mm`, `P95=0.736 mm`, `Max=17.1 mm`, `84.0%` within 0.50 mm** (Max is at the open end rims — not yet fixed).
- `pytest tests` (incl. real SOLIDWORKS Level 1/2): **14 passed** (134.66 s).

### Known limitations
- Level 3 needs `--sections 20` (default 8 is too coarse for 180 deg arches). End rims still deviate (`Max` ~17 mm).
- No automated pytest for the Level 3 SOLIDWORKS path yet (verified manually, ~5 min run).

---

## [0.4.1] - 2026-12-10 — Auto-Decimation for Large 3D Scans (`P0-A`)
### Added
- **Feature-Preserving Auto-Decimation (`src/mesh2cad/prep.py`, `models.py`)**: Automatically runs quadric decimation (`simplify_quadric_decimation` via `fast-simplification`) down to `50,000` faces when input meshes exceed `60,000` faces (`auto_decimate=True`) *before* Taubin smoothing and slicing, preventing slowdowns/RAM spikes on 100k–1M+ triangle raw scans.
- **UI & CLI Controls (`src/mesh2cad/ui.py`, `src/mesh2cad/cli.py`)**: Added `Target Faces` spinbox + `Auto-decimate > 60k faces` checkbox in System 03 UI, and `--target-faces` / `--no-auto-decimate` flags in CLI.
- **Dependency (`pyproject.toml`)**: Added `fast-simplification>=0.1.7` (`0.2.0` installed in `.venv`).

### Verified
- `pytest -m "not solidworks" tests`: **11/11 tests passed** (`18.55s`), including `test_auto_decimation_triggers_above_threshold_and_preserves_dimensions` (`81,920 -> ~50,000 faces`, dimensions preserved `< 0.5 mm`).

---

## [0.4.0] - 2026-12-10 — Spine-Normal/Radial Slicing, Outlier Clamping & Level 6 High-Noise Scan
### Added
- **Curved Spine-Normal & Radial Arch Slicing (`axis="SPINE"` in `src/mesh2cad/reference.py`, `sw_bridge.py`, `cli.py`, `ui.py`)**: Detects U-shaped arches (>65 deg bend) to generate radial fan planes, or fits a 3D B-spline centerline spine for swept parts, creating tilted 3D Reference Planes in SOLIDWORKS via `IModelDoc2.CreatePlaneFixed2`.
- **High-Noise Scanner Outlier Clamping & Boundary Smoothing (`src/mesh2cad/prep.py`)**: Added `_clamp_scanner_outliers` (1-ring spike removal) + corner-preserving tangential boundary smoothing inside `_taubin_smooth_preserve_boundaries`.
- **Level 6 High-Noise Dense Scan (`samples/generate_fiberglass_suite.py`)**: Added `Level6_Auto_Spoiler_HighNoiseScan.stl` (~25,182 triangles, 0.32 mm jitter, 1% 1.2 mm outlier spikes, 3 stray fragments, tilted swept geometry).

### Verified
- `pytest -v`: **12/12 tests passed** (`134.40s`).
- `Level6_Auto_Spoiler_HighNoiseScan.stl` (`z_up_pca`, `smooth_iters=6`, `axis=SPINE`, `surface_thicken=3.0 mm`): cleaned `25,182 -> 25,122` faces, built **`1 Solid Body` (`74,122.3 mm^3`, `241,863 B` `.SLDPRT`)**, inspected `Mean=0.982 mm` (`81.3%` within `1.00 mm`).
- `Level3_Auto_Fender_Flare_Lip.stl` (`axis=SPINE`): cleanly extracted 8 single-contour radial arch sections (SOLIDWORKS Loft on sharp flange lip still requires 2-direction Boundary/Trim in `v0.4.1`).

---

## [0.3.0] - 2026-12-07 — CAD Deviation Inspection, Taubin Scan Smoothing & Step Rewind
### Added
- **System 10 — CAD Inspection & Deviation Analysis (`src/mesh2cad/inspection.py`)**: Compares reconstructed SOLIDWORKS geometry against the reference mesh using exact point-to-triangle proximity (`trimesh.proximity.closest_point`), computing `Mean`, `RMS`, `Median`, `P95`, `Max`, `Within Tolerance %`, and `BBox Delta (mm)`, plus `07_Inspection/inspection_report.json` and `deviation_heatmap.npz`.
- **SOLIDWORKS Inspection STL Export (`src/mesh2cad/sw_bridge.py`)**: Automatically exports fine binary millimeter verification STL (`swSTLDontTranslateToPositive=True` to preserve exact origin) while `.SLDPRT` is open.
- **Volume-Preserving Scan Noise Smoothing (`src/mesh2cad/prep.py`)**: Added `_taubin_smooth_preserve_boundaries` (`smooth_iterations`) which pins open boundary rim vertices so 3D scanner jitter is removed without shrinking part rims; raised stray-component filter threshold to `1.5%` (`min_component_ratio=0.015`).
- **Per-Stage Checkpoints & UI Rewind (`src/mesh2cad/project.py`, `src/mesh2cad/ui.py`)**: Added `save_checkpoint` / `load_checkpoint` / `list_checkpoints` in `ProjectWorkspace`, plus `Scan Smooth (iters)`, `Rewind to Original`, `CAD Deviation Inspection` tab, and 3D Green/Yellow/Red Heatmap rendering in PyVista.

### Verified
- `pytest -v`: **11/11 tests passed** (`94.60s`), including real SOLIDWORKS 2023 Level 1 & Level 2 Solid generation + deviation inspection (`mean_abs_deviation_mm < 0.5 mm`).
- `Level4_Sports_ShinGuard_NoisyScan.stl` (`z_up_pca`, `smooth_iters=5`, `surface_thicken 3.0 mm`): cleaned 2 stray components (`3,028 -> 2,988` faces), built `1 Solid Body` (`95,062.1 mm^3`), inspected `Mean=0.691 mm` (`84.0%` within `0.60 mm`).

---

## [0.2.2] - 2026-12-07 — True-Flat Alignment & Edge-Flush Boundary Slicing
### Fixed
- **True-Flat Base Detection (`src/mesh2cad/prep.py`)**: Tightened normal quantization (`80.0` ~0.7 deg bins, 5% area threshold) in `_plane_normal_from_largest_flat` so `z_up_pca` finds real planar caps (e.g., `Level 2` Hydrofoil root) instead of mistaking gently cambered side skins for flat bases.
- **Boundary-Flush Slicing (`src/mesh2cad/reference.py`)**: Reduced default `end_margin_fraction` from `0.04` (4%) to `0.003` (0.3%) so outermost reference planes sit within <0.5% of the part's real outer boundaries without clipping off ends.

### Verified
- `pytest -v`: **9/9 tests passed** (`98.42s`).
- `L1_auto` (`Hood Scoop`, `z_up_pca` + auto `X`): `solids=1`, `vol=72,790.46 mm^3`, `span_planes=[-90.67..90.70]`, `warnings=[]`.
- `L2_auto` (`Hydrofoil Fin`, `z_up_pca` + auto `Z`): `solids=1`, `vol=181,387.88 mm^3`, `span_planes=[0.48..159.52]`, `warnings=[]`.
- `L4_auto` (`Noisy Shin Guard`): created `sheets=1` (`Thicken` requires higher `curve_fit_tolerance_mm` e.g. `0.3 mm` to smooth 0.12 mm scan jitter).

---

## [0.2.1] - 2026-12-07 — Auto Section Axis & Resilient Loft Fallback
### Added
- **`recommend_section_axis(mesh)` (`src/mesh2cad/reference.py`)**: Automatically picks the longest bounding-box axis (`X`, `Y`, or `Z`) after `Import & Analyze` and after `Clean & Align Mesh` in `src/mesh2cad/ui.py`, preventing accidental slicing along the thin thickness axis after `z_up_pca`/`pca`.
- **UI Loft Failure Warning (`src/mesh2cad/ui.py`)**: Displays a clear `QMessageBox.warning` when `SolidBodies=0` and `SurfaceBodies=0` instead of a misleading success dialog.

### Fixed
- **Resilient Solid/Surface Loft (`src/mesh2cad/sw_bridge.py`)**: Falls back to `KeepTangency=False` (needed for sharp airfoil trailing edges) and drops grazing start/end sections if an extreme slice clips an oblique end cap; increased default `end_margin_fraction` to `0.04`.

### Verified
- `pytest -v`: **9/9 tests passed** (`95.05s`).
- `Level2_Sports_Hydrofoil_Fin_Solid.stl` with `z_up_pca` + auto `Axis=X` + `auto_solid` created real Solid Body (`Vol=179,962.8 mm^3`, `377,554 B` `.SLDPRT`).
- UI auto-axis smoke test passed (`Z` before align -> `X` after `z_up_pca`).

---

## [0.2.0] - 2026-12-07 — Surface Loft, Fiberglass Thicken & Solid Reconstruction
### Added
- **Surface Loft (`InsertLoftRefSurface2`) & Closed Solid Loft (`InsertProtrusionBlend2`)** in `src/mesh2cad/sw_bridge.py` using `ISketchSegment.Select4(..., Mark=1)`.
- **Fiberglass Shell Thickening (`FeatureBossThicken`)**: Automatically converts open lofted shell surfaces into solid bodies with configurable laminate thickness (`thicken_mm`, default `3.0 mm`) and fallback to `Side2` if `Side1` fails.
- **Auto Reconstruction Mode (`auto_solid`)**: Automatically picks `solid_loft` for closed contours and `surface_thicken` for open fiberglass shells, plus explicit `surface_loft`, `solid_loft`, and `sketches_only` modes in CLI (`--mode`, `--thicken-mm`) and Desktop UI.
- **Solid Body & Mass Properties Verification**: Queries `IPartDoc.GetBodies2(swSheetBody / swSolidBody)` after reopening `.SLDPRT`, reporting `sheet_body_count`, `solid_body_count`, `solid_volume_mm3`, and `solid_surface_area_mm2`.
- **5-Level Fiberglass Test Suite Generator (`samples/generate_fiberglass_suite.py`)**: Tailored for fiberglass sports equipment & automotive parts (`Level 1` Open Hood Scoop, `Level 2` Closed Hydrofoil Fin, `Level 3` Fender Flare Lip, `Level 4` Noisy Tilted Shin Guard Scan, `Level 5` Twin-Channel Rear Diffuser).
- **Agent Continuity Rule (`AGENTS.md`)** and updated `CLAUDE.md` / `AI_HANDOFF.md` for mid-task checkpointing.

### Fixed
- **Contour Direction & Seam Alignment (`src/mesh2cad/reference.py`)**: Added `_align_contour_to_reference` to align open contour start-to-end orientation and closed contour seam start index across consecutive planes, preventing twisted SOLIDWORKS Lofts.
- **Level 5 Diffuser Rear Lip Axis (`samples/generate_fiberglass_suite.py`)**: Fixed cylinder rotation axis (`[0, 1, 0]`) so the rear lip spans across X (`300 mm`).

### Verified
- `pytest -v`: **8/8 tests passed** (including real SOLIDWORKS 2023 SP5.0 `test_closed_airfoil_solid_loft_in_solidworks` and `test_open_fiberglass_shell_surface_and_thicken_in_solidworks`).
- UI v0.2.0 smoke test passed on Windows 11 (`Mesh2CadMainWindow` with `Build Mode` & `FRP Thicken (mm)`).

---

## [0.1.0] - 2026-12-07 — MVP Foundation (Systems 01, 02, 03, 05, 06 + UI/CLI)
### Added
- **Project Workspace (`src/mesh2cad/project.py`, `models.py`)**: Standardized 10-folder non-destructive layout (`01_Original_Mesh/` .. `10_Reports/`), Pydantic data contracts normalized in `mm`, automatic timestamped backups, and `transaction_log.jsonl`.
- **System 01 — File Intake (`src/mesh2cad/intake.py`)**: Supports `.stl`, `.obj`, `.ply`, `.3mf` mesh intake, detects `.step`/`.stp`/`.igs`/`.iges` as `CAD_BREP`, computes SHA-256, warns on unconfirmed STL units, and renders off-screen preview PNGs.
- **System 02 — Mesh Analyzer (`src/mesh2cad/analyzer.py`)**: Bounding box (`mm`), triangle/vertex stats, surface area, watertight volume, open boundary & non-manifold edge counts, degenerate triangle check, dihedral curvature summary, planar & cylindrical primitive candidate clustering, and strategy recommendation.
- **System 03 — Mesh Preparation (`src/mesh2cad/prep.py`)**: Non-destructive vertex merge, degenerate/duplicate face cleanup, stray component filtering, normal repair, hole filling, and `z_up_pca` / `pca` / `none` alignment with 4x4 transform recording.
- **System 05 — Reference Generator (`src/mesh2cad/reference.py`)**: `uniform` and curvature/gradient-`adaptive` plane placement along X/Y/Z, KD-tree + NetworkX contour stitching, algebraic circle detection, and periodic/open B-spline fitting (`scipy.interpolate.splprep`) with point-to-segment error evaluation (`shapely.LineString`).
- **System 06 — SOLIDWORKS 2023 COM Bridge (`src/mesh2cad/sw_bridge.py`)**: Early-bound COM wrapper (`sldworks.tlb` / `swconst.tlb` v31.0), unit-safe `mm -> m` conversion, `REF_PLANE_*` creation, `ModelToSketchTransform` projection, 2D spline/circle sketches (`SEC_*`), optional 3D reference curves (`CURVE_*`), real `.SLDPRT` save, and `OpenDoc6` reopen verification.
- **Desktop UI & CLI (`src/mesh2cad/ui.py`, `src/mesh2cad/cli.py`)**: PySide6 + PyVista interactive 3D viewport and rich CLI runner.
- **Samples, Tests & Docs**: `samples/generate_samples.py`, `tests/` (5 unit tests + 1 real SOLIDWORKS COM test), `docs/FEASIBILITY_AND_ARCHITECTURE.md`, `docs/API.md`, `docs/USER_GUIDE_TH.md`.

### Verified
- `pytest -v`: **6/6 tests passed** (including real SOLIDWORKS 2023 SP5.0 `.SLDPRT` creation and feature-tree reopen verification).
- `Mesh2CadMainWindow` UI smoke test passed on Windows 11 + Intel UHD 620.
- CLI end-to-end verified on `test_a_flanged_cylinder.stl` and `test_b_lofted_duct.stl`.
