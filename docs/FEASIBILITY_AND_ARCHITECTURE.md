# Feasibility Review & Architecture Proposal — Mesh2CAD AI Workshop

## 1. Environment & Capabilities Verified on This Machine
- **OS**: Microsoft Windows 11 Pro 64-bit (`10.0.26100`), 16 GB RAM, 8 logical cores, Intel UHD Graphics 620.
- **Python**: Python `3.13.4` (`win_amd64`). Wheels verified on PyPI for `trimesh`, `scipy`, `numpy`, `shapely`, `rtree`, `networkx`, `pywin32`, `pydantic`, `PySide6`, `pyvista`, `vtk`, `cadquery-ocp` (`OCP`), `open3d`, `pymeshlab`, `mcp`.
- **CAD**: **SOLIDWORKS 2023 SP5.0** (`31.5.0.0052`) installed with active `SolidWorks Flexnet Server`.
  - Early-bound COM Type Libraries present: `sldworks.tlb` (1,001 typeinfos), `swconst.tlb`, `swcommands.tlb`, `swscanto3d.tlb`.
  - **ScanTo3D (`swngre.dll`)** verified loadable via `ISldWorks.LoadAddIn(...) -> 0 (swSuccess)`, confirming a Professional/Premium license tier.

## 2. Feasibility Review (What Works vs. API Gaps & Risks)

| System | Feasibility | Verified Reality & Risks | Engineering Mitigation |
|---|---|---|---|
| **01 Intake** | High | STL has no unit header; `.3mf`/`.obj` may load as multi-mesh `Scene`. | Normalize `Scene` to `Trimesh`, require explicit unit confirmation, store immutable copy + SHA-256. |
| **02 Mesh Analyzer** | High | Direct SOLIDWORKS COM mesh inspection is too slow for 150k+ triangles. | Run vectorized `trimesh`/`numpy`/`scipy` analysis in Python; only compute volume when `is_watertight and is_winding_consistent`. |
| **03 Mesh Prep** | High | `trimesh.fill_holes` handles small manifold holes; deep self-intersections need `pymeshlab` / `open3d` in Phase 2+. | Keep original untouched; export `cleaned_mesh.stl` & `aligned_mesh.stl` with 4x4 transform matrix. |
| **04 Geometry & AI Planner** | Medium-High | AI must NOT hallucinate dimensions. ScanTo3D COM `IScanto3D` only exposes 3 read getters (`GetMeshCount`, `GetMeshDataAtIndex`, `GetMeshDataCountAtIndex`) and `IReveng` drives interactive GUI wizards. | Perform deterministic RANSAC / SVD primitive classification in Python; pass structured JSON metrics to LLM planner for human-approved strategy selection. |
| **05 Reference Generator** | High | Raw mesh-plane intersections produce unordered segments and dense jagged vertices that bog down SOLIDWORKS Sketch Solver. | Stitch segment graph via KD-tree + NetworkX, detect true circles algebraically, fit periodic/open B-splines (`scipy.interpolate.splprep`) capped at clean point counts. |
| **06 CAD Sketch Generator** | High | Late-bound `win32com` fails on `Callout=None` (`Type mismatch`), zero-arg calls vs properties (`GetTitle`), and Python lists (`CreateSpline2` requires `VT_ARRAY \| VT_R8`). Sketch plane axes vary across Front/Top/Right. | Use early-bound `gencache.EnsureModule` (`sldworks.tlb` v31.0), `VARIANT(VT_ARRAY \| VT_R8)`, `AddToDB=True`, and `ISketch.ModelToSketchTransform` via `IMathUtility` for exact coordinate projection. Always convert `mm -> m` (`* 0.001`). |
| **07 Surface Generator** | Medium | `IMeshBody.SurfaceFromMesh` works only on localized analytic regions of Mesh B-Rep bodies, NOT general organic meshes. Loft/Boundary features fail if guide curves don't pierce profiles within SOLIDWORKS tolerance. | Use hybrid strategy: parametric Extrude/Revolve for planes/cylinders, `InsertNetBlend2` / `InsertSweepSurface3` / `InsertFillSurface2` for freeform, or **Open CASCADE (`cadquery-ocp`)** B-Rep prototyping -> STEP -> SOLIDWORKS feature wrapping. |
| **08 Surface Repair & 09 Solid** | Medium | `InsertSewRefSurface(TryToFormSolid=True)` fails silently if edge gaps exceed `KnitTolerance`; complex multi-patch surfaces need trimmed/extended intersections. | Run gap diagnostics in OCCT (`BRepCheck_Analyzer`) + `InsertSewRefSurface` with progressive tolerance & user-confirmed repair loops. |
| **10 Inspection** | Medium-High | SOLIDWORKS lacks a fast headless COM API returning dense signed Mesh-to-BRep deviation arrays. | Export/tessellate CAD B-Rep via `cadquery-ocp` (or SOLIDWORKS `IBody2.GetTessellation`) and compute exact Mesh-to-CAD signed distance via `cKDTree`/BVH in Python. |
| **11 Mold Design** | Medium | `IFeatureManager` exposes `MoldUndercutDetect2`, `InsertMoldPartingLine`, `InsertMoldPartingSurface`, `InsertMoldShutOffSurface`, `InsertMoldCoreCavitySolids`, and `IScaleFeatureData` — but requires clean watertight Solid Body, verified parting line, and material shrinkage table. | Enforce strict gate: block Core/Cavity automation until Parting Line, Draft/Undercut check, Opening Direction, and Shrinkage X/Y/Z are confirmed. |

## 3. Better Proposed Architecture: 3-Layer Hybrid Kernel

### Original Idea vs. Proposed Hybrid Approach
- **Original Approach**: Python passes curves directly into SOLIDWORKS COM for every geometry test, surface trial, and deviation check.
- **Proposed Hybrid Architecture**:
  1. **Layer 1 — Python Geometry Engine (`trimesh` + `scipy` + `open3d`/`pymeshlab`)**: Fast vectorized cleaning, alignment, primitive segmentation, adaptive slicing, contour stitching, B-spline fitting.
  2. **Layer 2 — Local B-Rep & Inspection Sandbox (`cadquery-ocp` / Open CASCADE Technology)**: Builds and checks NURBS surfaces, surface intersection/sewing, draft angle & undercut math, and exact Mesh-to-BRep deviation heatmaps **in-memory in milliseconds** before driving SOLIDWORKS COM.
  3. **Layer 3 — SOLIDWORKS Native COM Builder + MCP/LLM Orchestrator**: Only sends validated parameters, planes, sketches, curves, and parametric features to SOLIDWORKS 2023 via early-bound COM to produce editable `.SLDPRT` / `.SLDASM` / `.SLDDRW` files, wrapped as clean MCP tools so Claude Code or Desktop UI can propose and execute human-approved plans.

### Tradeoff Comparison
- **Accuracy**: Higher — mathematical B-spline/NURBS fitting and KD-tree deviation verification happen deterministically before committing CAD features.
- **Speed**: 5–20x faster iteration — avoids slow SOLIDWORKS UI rebuilds on failed surface experiments.
- **Cost**: Zero additional software license cost beyond existing SOLIDWORKS 2023 (`cadquery-ocp`, `trimesh`, `open3d`, `PySide6`, `pyvista` are all open-source permissive/LGPL).
- **Risk**: OCCT-generated freeform surfaces imported via STEP lack parametric history sketches inside SOLIDWORKS unless paired with sketch-driven `InsertNetBlend2` / `Extrude` / `Revolve` features — hence our hybrid rule: use **native SOLIDWORKS parametric sketches & features** wherever primitives/sections fit cleanly, and reserve OCCT/NURBS STEP bodies for organic patches.

## 4. Recommended Post-MVP Roadmap (Prioritized by ROI)
1. **Immediate Next (Phase A — Loft & Solid Closure)**: Select generated `SEC_Z_*` sketches in `sw_bridge.py` -> `InsertNetBlend2` / `InsertLoftRefSurface` + Planar Cap + `InsertSewRefSurface(TryToFormSolid=True)` + `IBody2.Check`!
2. **Phase B — Deviation Inspection (`cadquery-ocp` + `IBody2.GetTessellation`)**: Measure exact mm deviation (Mean, RMS, Max, P95) between `.SLDPRT` body and `01_Original_Mesh` and display green/yellow/red heatmap in PyVista UI.
3. **Phase C — RANSAC Primitive Reconstruction (`open3d` + Extrude/Revolve COM)**: Auto-convert planar pads and cylindrical bosses/holes into native Boss-Extrude / Cut-Extrude / Revolve features instead of spline lofts.
4. **Phase D — AI Orchestrator & MCP Server**: Expose Intake, Analyze, Prepare, Slice, Build-SW, and Inspect as MCP tools with human approval checkpoints before geometry modification.
5. **Phase E — Mold Design Assistant**: `IScaleFeatureData` shrinkage, `MoldUndercutDetect2` draft map, interactive parting line selection, and `InsertMoldCoreCavitySolids` gating.
