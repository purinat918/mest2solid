# AI_HANDOFF.md — Agent Continuity & Low-Token Recovery Protocol

> **For any AI Coding Agent (Antigravity, Claude Code, Codex, Cursor, etc.):**
> Read ONLY this file and `CHANGELOG.md` first (~120 lines) before opening source files.
> Do NOT spend tokens rediscovering SOLIDWORKS COM quirks or scanning the whole repo.

---

## 1. Project Goal (วิสัยทัศน์หลัก)
Build **Mesh2CAD AI Workshop**, a Windows desktop engineering automation system tailored for **Fiberglass (FRP) Sports Equipment & Automotive Body/Aero Parts** manufacturing on **SOLIDWORKS 2023**:
- **Primary Daily Workflow:** 3D Scan / Mesh (`.stl`, `.obj`, `.ply`, `.3mf`) -> **Clean Surface** (`Loft` / `Boundary` / `Fill`) -> **Solid Body** (either closed watertight Solid OR `Thicken Surface` for fiberglass laminate skins).
- **Future Expansion:** Mold Design (`Draft`, `Parting Line`, `Core/Cavity` layup molds) and Deviation Inspection.

**Core Design Rule:** Geometry-first (deterministic math in Python/OCCT) + Native SOLIDWORKS COM Automation + Human-in-the-loop approval. Never hallucinate dimensions or fake `.SLDPRT` files.

### Test Suite on Desktop (`D:\Desktop\Mesh2CAD_Test_Samples\`)
Generated via `samples/generate_fiberglass_suite.py`:
- **Level 1 (`Level1_Auto_Hood_Scoop_Shell.stl`)**: Open smooth fiberglass hood scoop shell -> Surface Loft + Thicken
- **Level 2 (`Level2_Sports_Hydrofoil_Fin_Solid.stl`)**: Closed tapered/swept hydrofoil fin -> Lofted Solid / Surface + Caps
- **Level 3 (`Level3_Auto_Fender_Flare_Lip.stl`)**: Open wheel-arch fender flare with flange lip -> Adaptive slicing + Surface + Thicken
- **Level 4 (`Level4_Sports_ShinGuard_NoisyScan.stl`)**: Tilted noisy scan with hole & stray debris -> Clean/Align/Smooth + Surface
- **Level 5 (`Level5_Auto_TwinChannel_Diffuser.stl`)**: Twin-channel rear diffuser with strakes -> Multi-contour hybrid stress test

---

## 2. Current Status Snapshot (Updated: 2026-12-07)
- **Current Version:** `v0.2.2` (True-Flat `z_up_pca` + Edge-Flush `0.3%` Slicing + Surface/Solid Working)
- **Git Remote:** `https://github.com/purinat918/mest2solid.git` (`main` branch; local repo `user.email = purinat918@gmail.com`)
- **Verified Environment:**
  - OS: Windows 11 Pro 64-bit (`10.0.26100`), Intel UHD Graphics 620
  - Python: `3.13.4` inside `.venv` (`C:\Users\User\.gemini\antigravity\scratch\mesh2cad\.venv\Scripts\python.exe`)
  - CAD: **SOLIDWORKS 2023 SP5.0 (`31.5.0.0052`)**, active FlexNet license + ScanTo3D (`swngre.dll` loadable via COM)

### Verified 5-Level Fiberglass Test Status
- **Level 1 (`Hood Scoop`, open shell):** `z_up_pca` + auto `Axis=X` (`surface_thicken` 3 mm) -> **1 Solid Body (`72,790 mm^3`) PASSED (edge-to-edge)**
- **Level 2 (`Hydrofoil Fin`, closed airfoil):** `z_up_pca` + auto `Axis=Z` (`solid_loft`) -> **1 Solid Body (`181,388 mm^3`) PASSED (`0.48..159.52 mm` edge-to-edge)**
- **Level 3 (`Fender Flare`, 180-deg wheel arch):** Straight X planes split arch legs into 2 disconnected contours at ends -> needs **Radial/Polar slicing or Multi-Contour Loft (`TASK-01`)**
- **Level 4 (`Noisy Shin Guard`, open scan w/ debris+hole):** Creates 1 Surface Sheet cleanly; `Thicken 3mm` needs higher smoothing (`curve_fit_tolerance_mm >= 0.25`) to avoid 0.12 mm ripple self-intersection
- **Level 5 (`Twin-Channel Diffuser`, multi-component):** Currently lofts primary `_C01` contour only (base plate `223,700 mm^3`); secondary `_C02` circles & thin parallel strake fins require **Multi-Component Split (`TASK-01`)** + **Multi-Contour Loft (`_C02`, `_C03`...)**!

### Module Progress Tracker (Systems 01–12)
| System | Module | Status | Implementation File |
|---|---|---|---|
| **01 File Intake** | STL/OBJ/PLY/3MF, STEP/IGES detect, SHA-256, non-destructive copy | **DONE (v0.1.0)** | `src/mesh2cad/intake.py` |
| **02 Mesh Analyzer** | BBox, quality, dihedral curvature, planar/cyl candidate hints | **DONE (v0.1.0)** | `src/mesh2cad/analyzer.py` |
| **03 Mesh Prep** | Clean, repair, fill holes, `z_up_pca` / `pca` alignment | **DONE (v0.1.0)** | `src/mesh2cad/prep.py` |
| **04 AI Planner** | Deterministic primitive hints done; LLM/MCP planner pending | **PARTIAL** | `src/mesh2cad/analyzer.py` |
| **05 Reference Gen** | Uniform + adaptive slicing, seam/dir alignment, circle & B-spline fit | **DONE (v0.2.0)** | `src/mesh2cad/reference.py` |
| **06 CAD Sketch Gen** | Early-bound SW 2023 COM: Planes, 2D Sketches, 3D Curves, `.SLDPRT` | **DONE (v0.1.0)** | `src/mesh2cad/sw_bridge.py` |
| **07 Surface Gen** | `InsertLoftRefSurface2` across aligned profiles (`LOFT_SURFACE_001`) | **DONE (v0.2.0)** | `src/mesh2cad/sw_bridge.py` |
| **08 Surface Repair** | Multi-patch gap detection & `InsertSewRefSurface` Knit | **TODO (v0.3.x)** | — |
| **09 Solid Gen** | Closed `InsertProtrusionBlend2` + Open-shell `FeatureBossThicken` | **DONE (v0.2.0)** | `src/mesh2cad/sw_bridge.py` |
| **10 Inspection** | Mesh-to-CAD signed deviation & color heatmap | **TODO (Next: v0.3.0)** | — |
| **11 Mold Design** | Draft, Parting Line, Shrinkage, Core/Cavity (gated) | **TODO (Future)** | — |
| **12 Export & Delivery** | 10-folder workspace + `.SLDPRT` done; STEP/IGES/PDF report pending | **PARTIAL** | `src/mesh2cad/project.py` |

---

## 3. Verified SOLIDWORKS 2023 COM Pitfalls (DO NOT RE-LEARN)
1. **Units:** SOLIDWORKS API uses **meters** and **radians** internally. Always convert `mm * 0.001`.
2. **Early Binding:** Always use `gencache.EnsureModule` for `sldworks.tlb` (`{83A33D31-27C5-11CE-BFD4-00400513BB57}`, `31.0`) and `swconst.tlb` (`{4687F359-55D0-4CD3-B6CF-2EB42C11F989}`, `31.0`), and wrap raw COM returns via `sw_mod.IModelDoc2(raw._oleobj_)`.
3. **Renaming `RefPlane`:** `IFeatureManager.InsertRefPlane(...)` returns `IRefPlane` (NOT `IFeature`). Casting it directly to `IFeature` and setting `.Name` throws `Type mismatch`. Always rename via `doc.FeatureByPositionReverse(0)`.
4. **Splines:** `CreateSpline2` requires `VARIANT(VT_ARRAY | VT_R8, flat_xyz)` (append start point at end for closed loops).
5. **Plane Orientation:** Never hardcode Front/Top/Right sign flips. Inside an open 2D sketch, transform 3D world meters through `ISketch.ModelToSketchTransform` via `IMathUtility.CreatePoint` + `MultiplyTransform`.
6. **STL Triangle Soup:** `trimesh.load(..., process=False)` keeps 3 vertices per triangle with 0 adjacency; weld exact coincident vertices onto a topology copy before checking `is_watertight`, curvature, or primitives.
7. **Loft & Solid Selection Marks:** `InsertLoftRefSurface2` and `InsertProtrusionBlend2` fail silently if you only call `SelectByID2(..., "SKETCH", 0,0,0)`. You MUST select `ISketchSegment` objects obtained from `ISketch.GetSketchSegments()` using `seg.Select4(append, sel_data)` with `sel_data.Mark = 1`.
8. **Thicken Selection:** `FeatureBossThicken` requires selecting the `SURFACEBODY` by its `IBody2.Name` via `ext.SelectByID2(body.Name, "SURFACEBODY", 0,0,0, False, 1, None, 0)` (not `IBody2.Select2(..., None)`).

---

## 4. Exact Verification Commands
```powershell
cd C:\Users\User\.gemini\antigravity\scratch\mesh2cad
# Fast unit tests (~7s, no SOLIDWORKS launch)
.\.venv\Scripts\python.exe -m pytest -v -m "not solidworks"
# Full test suite including real SOLIDWORKS 2023 COM (~95s)
.\.venv\Scripts\python.exe -m pytest -v
```

---

## 5. Atomic Next-Task Queue (Pick ONE Small Task Per Session)
Keep each task scoped to **1 module + tests + docs update** so it never exhausts tokens:
- **[TASK-01 | v0.3.0]** **Multi-Contour & Multi-Body Loft (`Level 5` Diffuser Fix):**
  1. In `sw_bridge.py`: Loft secondary contour tracks (`_C02`, `_C03`...) when present across `>= 2` planes instead of only `_C01`.
  2. In `reference.py` / `cli.py`: Support `mesh.split()` component decomposition so disconnected/multi-branch parts (like Level 5 base + 4 strake fins + rear lip) slice each component along its own best axis and merge/boolean in SOLIDWORKS.
- **[TASK-02 | v0.3.1]** Add `src/mesh2cad/inspection.py` (Mesh-to-CAD deviation between SOLIDWORKS body `IBody2.GetTessellation` / STEP and `01_Original_Mesh` via `cKDTree` -> Mean/RMS/Max/P95 mm) + green/yellow/red heatmap in `ui.py`.
- **[TASK-03 | v0.4.0]** Export `.STEP` / `.IGES` into `09_Export/` alongside `.SLDPRT`, plus End-Cap Planar Faces + `InsertSewRefSurface(TryToFormSolid=True)` for hollow closed-boundary shells.
- **[TASK-04 | v0.5.0]** Parametric Extrude/Revolve builder for detected `plane` / `cylinder_candidate` (`test_a_flanged_cylinder.stl`).
- **[TASK-05 | v0.6.0]** Expose pipeline as local MCP Server tools + AI Reconstruction Plan approval workflow.
- **[TASK-06 | v0.7.0]** Add Fiberglass Layup Mold Assistant (`MoldUndercutDetect2`, `IScaleFeatureData`, Parting Line & Core/Cavity gated flow).

---

## 6. Mandatory Checkpointing & End-of-Session Handoff Checklist
To prevent lost work when tokens/credits run out, **save progress immediately after each completed subtask** (do not wait until context is full):
1. Run `.\.venv\Scripts\python.exe -m pytest -v` (or `-m "not solidworks"` if SOLIDWORKS wasn't touched).
2. Update `CHANGELOG.md` under `[Unreleased]` or a new `[x.y.z]` section detailing everything **Added**, **Changed**, **Fixed**, and **Verified**.
3. Update Section 1 (if the project goal expanded), Section 2 (latest version & module status table), and Section 5 (mark finished tasks, add next atomic tasks) of `AI_HANDOFF.md` — plus sync `README.md` if a System/Phase status changed.
4. Commit & tag in Git matching the changelog entry: `git add -A && git commit -m "<type>(vX.Y.Z): <summary>"` (and `git tag vX.Y.Z` for releases).
