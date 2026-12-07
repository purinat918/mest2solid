# Changelog — Mesh2CAD AI Workshop

Every Git push / version bump MUST append what was **Added**, **Changed**, **Fixed**, and **Verified** here so both humans and AI agents can trace exact progress across sessions.

---

## [Unreleased]
### Planned Next (v0.2.0 — Phase 5 Surface Loft & Solid Closure)
- Add `InsertNetBlend2` / `InsertLoftRefSurface` and `InsertSewRefSurface(TryToFormSolid=True)` in `sw_bridge.py`
- Verify watertight Solid Body via `IBody2.Check`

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
- CLI end-to-end verified on `test_a_flanged_cylinder.stl` (circle fit error <= `0.0129 mm`, `92,705 B` `.SLDPRT`) and `test_b_lofted_duct.stl` (B-spline fit max error `0.0520–0.0783 mm`, `144,992 B` `.SLDPRT`).
