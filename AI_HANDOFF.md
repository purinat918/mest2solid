# AI_HANDOFF.md — Agent Continuity & Low-Token Recovery Protocol

> **For any AI Coding Agent (Antigravity, Claude Code, Codex, Cursor, etc.):**
> Read ONLY this file and `CHANGELOG.md` first (~120 lines) before opening source files.
> Do NOT spend tokens rediscovering SOLIDWORKS COM quirks or scanning the whole repo.

---

## 1. Project Goal (วิสัยทัศน์หลัก)
Build **Mesh2CAD AI Workshop**, a Windows desktop engineering automation system that converts 3D scan / polygon meshes (`.stl`, `.obj`, `.ply`, `.3mf`) into editable, inspection-verified **SOLIDWORKS (`.SLDPRT` / `.SLDASM`)** CAD models and assists with mold design (`System 01`–`System 12`).

**Core Design Rule:** Geometry-first (deterministic math in Python/OCCT) + Native SOLIDWORKS COM Automation + Human-in-the-loop approval. Never hallucinate dimensions or fake `.SLDPRT` files.

---

## 2. Current Status Snapshot (Updated: 2026-12-07)
- **Current Version:** `v0.1.0` (MVP Working End-to-End)
- **Verified Environment:**
  - OS: Windows 11 Pro 64-bit (`10.0.26100`), Intel UHD Graphics 620
  - Python: `3.13.4` inside `.venv` (`C:\Users\User\.gemini\antigravity\scratch\mesh2cad\.venv\Scripts\python.exe`)
  - CAD: **SOLIDWORKS 2023 SP5.0 (`31.5.0.0052`)**, active FlexNet license + ScanTo3D (`swngre.dll` loadable via COM)

### Module Progress Tracker (Systems 01–12)
| System | Module | Status | Implementation File |
|---|---|---|---|
| **01 File Intake** | STL/OBJ/PLY/3MF, STEP/IGES detect, SHA-256, non-destructive copy | **DONE (v0.1.0)** | `src/mesh2cad/intake.py` |
| **02 Mesh Analyzer** | BBox, quality, dihedral curvature, planar/cyl candidate hints | **DONE (v0.1.0)** | `src/mesh2cad/analyzer.py` |
| **03 Mesh Prep** | Clean, repair, fill holes, `z_up_pca` / `pca` alignment | **DONE (v0.1.0)** | `src/mesh2cad/prep.py` |
| **04 AI Planner** | Deterministic primitive hints done; LLM/MCP planner pending | **PARTIAL** | `src/mesh2cad/analyzer.py` |
| **05 Reference Gen** | Uniform + adaptive slicing, contour stitch, circle & B-spline fit | **DONE (v0.1.0)** | `src/mesh2cad/reference.py` |
| **06 CAD Sketch Gen** | Early-bound SW 2023 COM: Planes, 2D Sketches, 3D Curves, `.SLDPRT` | **DONE (v0.1.0)** | `src/mesh2cad/sw_bridge.py` |
| **07 Surface Gen** | Planar/Extrude/Revolve/Loft/Boundary/Fill in SOLIDWORKS | **TODO (Next: v0.2.0)** | — |
| **08 Surface Repair** | Gap detection, Knit (`InsertSewRefSurface`), solid readiness | **TODO (v0.2.0–0.3.0)** | — |
| **09 Solid Gen** | TryToFormSolid / Thicken / Feature Tree validation | **TODO (v0.3.0)** | — |
| **10 Inspection** | Mesh-to-CAD signed deviation & color heatmap | **TODO (v0.4.0)** | — |
| **11 Mold Design** | Draft, Parting Line, Shrinkage, Core/Cavity (gated) | **TODO (v0.6.0+)** | — |
| **12 Export & Delivery** | 10-folder project structure done; STEP/IGES/PDF report pending | **PARTIAL** | `src/mesh2cad/project.py` |

---

## 3. Verified SOLIDWORKS 2023 COM Pitfalls (DO NOT RE-LEARN)
1. **Units:** SOLIDWORKS API uses **meters** and **radians** internally. Always convert `mm * 0.001`.
2. **Early Binding:** Always use `gencache.EnsureModule` for `sldworks.tlb` (`{83A33D31-27C5-11CE-BFD4-00400513BB57}`, `31.0`) and `swconst.tlb` (`{4687F359-55D0-4CD3-B6CF-2EB42C11F989}`, `31.0`), and wrap raw COM returns via `sw_mod.IModelDoc2(raw._oleobj_)`.
3. **Renaming `RefPlane`:** `IFeatureManager.InsertRefPlane(...)` returns `IRefPlane` (NOT `IFeature`). Casting it directly to `IFeature` and setting `.Name` throws `Type mismatch`. Always rename via `doc.FeatureByPositionReverse(0)`.
4. **Splines:** `CreateSpline2` requires `VARIANT(VT_ARRAY | VT_R8, flat_xyz)` (append start point at end for closed loops).
5. **Plane Orientation:** Never hardcode Front/Top/Right sign flips. Inside an open 2D sketch, transform 3D world meters through `ISketch.ModelToSketchTransform` via `IMathUtility.CreatePoint` + `MultiplyTransform`.
6. **STL Triangle Soup:** `trimesh.load(..., process=False)` keeps 3 vertices per triangle with 0 adjacency; weld exact coincident vertices onto a topology copy before checking `is_watertight`, curvature, or primitives.

---

## 4. Exact Verification Commands
```powershell
cd C:\Users\User\.gemini\antigravity\scratch\mesh2cad
# Fast unit tests (~7s, no SOLIDWORKS launch)
.\.venv\Scripts\python.exe -m pytest -v -m "not solidworks"
# Full test suite including real SOLIDWORKS 2023 COM (~57s)
.\.venv\Scripts\python.exe -m pytest -v
```

---

## 5. Atomic Next-Task Queue (Pick ONE Small Task Per Session)
Keep each task scoped to **1 module + tests + docs update** so it never exhausts tokens:
- **[TASK-01 | v0.2.0]** Add `create_lofted_surface` (`InsertNetBlend2` / `InsertLoftRefSurface`) in `sw_bridge.py` using existing `SEC_*` sketches + test on `test_b_lofted_duct.stl`.
- **[TASK-02 | v0.2.1]** Add Planar End Caps (`InsertPlanarSurface`) + `InsertSewRefSurface(TryToFormSolid=True)` + `IBody2.Check` in `sw_bridge.py`.
- **[TASK-03 | v0.3.0]** Add `src/mesh2cad/inspection.py` (Mesh-to-CAD deviation using `IBody2.GetTessellation` or `cadquery-ocp` + `scipy.spatial.cKDTree`) + heatmap tab in `ui.py`.
- **[TASK-04 | v0.4.0]** Add Parametric Extrude/Revolve builder for detected `plane` + `cylinder_candidate` (`test_a_flanged_cylinder.stl`).
- **[TASK-05 | v0.5.0]** Expose pipeline as local MCP Server tools + AI Reconstruction Plan approval workflow.
- **[TASK-06 | v0.6.0]** Add Mold Assistant (`MoldUndercutDetect2`, `IScaleFeatureData`, Parting Line & Core/Cavity gated flow).

---

## 6. Mandatory Checkpointing & End-of-Session Handoff Checklist
To prevent lost work when tokens/credits run out, **save progress immediately after each completed subtask** (do not wait until context is full):
1. Run `.\.venv\Scripts\python.exe -m pytest -v` (or `-m "not solidworks"` if SOLIDWORKS wasn't touched).
2. Update `CHANGELOG.md` under `[Unreleased]` or a new `[x.y.z]` section detailing everything **Added**, **Changed**, **Fixed**, and **Verified**.
3. Update Section 1 (if the project goal expanded), Section 2 (latest version & module status table), and Section 5 (mark finished tasks, add next atomic tasks) of `AI_HANDOFF.md` — plus sync `README.md` if a System/Phase status changed.
4. Commit & tag in Git matching the changelog entry: `git add -A && git commit -m "<type>(vX.Y.Z): <summary>"` (and `git tag vX.Y.Z` for releases).
