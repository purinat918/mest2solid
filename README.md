# Mesh2CAD AI Workshop

> **เป้าหมายของระบบ (Project Goal):**
> สร้างระบบ Desktop Engineering Automation สำหรับงาน **ชิ้นส่วนไฟเบอร์กลาส (อุปกรณ์กีฬา & ชิ้นส่วนรถยนต์)** บน Windows + SOLIDWORKS 2023 โดยเน้น **รับไฟล์ 3D Mesh → สร้าง Surface → สร้างชิ้นงาน Solid** (ทั้งแบบ Solid ตัน และแบบ `Thicken Surface` ความหนาแผ่นไฟเบอร์) พร้อมรองรับการต่อยอดสู่งานแม่พิมพ์ในอนาคต โดยมี AI ช่วยวางแผนและมนุษย์ตรวจสอบในจุดสำคัญ

---

## สถานะการพัฒนาล่าสุด (Current Status: `v0.4.0` — Spine-Normal Slicing, High-Noise Scan Smoothing & CAD Inspection)
- **GitHub Repository:** `https://github.com/purinat918/mest2solid.git` (`main`)
- **ความสามารถหลักล่าสุด (`v0.4.0`):** เพิ่ม `axis="SPINE"` (ตัดหน้าตัดตามแนวโค้ง/กระดูกสันหลังด้วย `CreatePlaneFixed2`), ตัวตัด Spike Noise ของ 3D Scan, และทดสอบสำเร็จบน **Level 6 (25,182 หน้า, Noise 0.32 mm → 1 Solid Body)**
- **ข้อจำกัดที่ทราบใน `v0.4.0`:** งานขอบหน้าแปลนหักมุมคมบนโค้งตัว U (`Level 3`) และงานหลายชิ้นแยกส่วน (`Level 5`) รออัปเกรด Boundary Trim (`TASK-01`) และ Multi-Contour (`TASK-02`) ใน [AI_HANDOFF.md](AI_HANDOFF.md)

> **สำหรับ AI Agent ที่เข้ามาทำต่อ:** โปรดอ่าน [AI_HANDOFF.md](AI_HANDOFF.md) และ [CHANGELOG.md](CHANGELOG.md) ก่อนเริ่มแก้โค้ด เพื่อรับทราบสถาปัตยกรรม ปัญหา COM ที่แก้แล้ว และคิวงานถัดไปโดยไม่เปลือง Token

| ระบบ (System) | ขอบเขตงาน | สถานะ | โมดูลหลัก |
|---|---|---|---|
| **01 File Intake** | Import STL/OBJ/PLY/3MF, แยกแยะ STEP/IGES, SHA-256, Unit Warning | **เสร็จแล้ว (`v0.1.0`)** | `src/mesh2cad/intake.py` |
| **02 Mesh Analyzer** | BBox, Stats, Open/Non-manifold, Curvature, Plane/Cylinder Hints | **เสร็จแล้ว (`v0.1.0`)** | `src/mesh2cad/analyzer.py` |
| **03 Mesh Preparation** | Clean, Filter Noise, Boundary-Pinned Taubin Smooth, Align | **เสร็จแล้ว (`v0.3.0`)** | `src/mesh2cad/prep.py` |
| **04 Geometry & AI Planner** | Rule-based strategy done; LLM/MCP approval planner pending | **บางส่วน** | `src/mesh2cad/analyzer.py` |
| **05 Reference Generator** | Adaptive slicing (`0.3%` margin), Auto-Axis, Seam Align, Circle/Spline | **เสร็จแล้ว (`v0.2.2`)** | `src/mesh2cad/reference.py` |
| **06 CAD Sketch Generator** | Early-bound SOLIDWORKS 2023 COM: Planes, 2D Sketches, 3D Curves | **เสร็จแล้ว (`v0.1.0`)** | `src/mesh2cad/sw_bridge.py` |
| **07 Surface Generator** | Lofted Surface (`InsertLoftRefSurface2`) + fallback | **เสร็จแล้ว (`v0.2.1`)** | `src/mesh2cad/sw_bridge.py` |
| **08 Surface Repair** | Boundary Trim (`InsertSurfaceTrim`) & Knit (`InsertSewRefSurface`) | **รอดำเนินการ (`TASK-01`)** | — |
| **09 Solid Generator** | Closed Solid Loft + Open-Shell `FeatureBossThicken` (FRP wall) | **เสร็จแล้ว (`v0.2.0`)** | `src/mesh2cad/sw_bridge.py` |
| **10 CAD Inspection** | Exact Mesh-to-CAD Deviation Metrics & 3D Green/Yellow/Red Heatmap | **เสร็จแล้ว (`v0.3.0`)** | `src/mesh2cad/inspection.py` |
| **11 Mold Design Assistant** | Draft, Parting Line, Shrinkage, Core & Cavity | **รอดำเนินการ (อนาคต)** | — |
| **12 Export & Delivery** | 10-folder workspace, checkpoints, `.SLDPRT`; STEP/IGES/PDF pending | **บางส่วน** | `src/mesh2cad/project.py` |

---

## Verified Environment
- **OS:** Windows 11 Pro 64-bit (Build 26100)
- **Python:** `3.13.4` (`.venv` isolated environment)
- **CAD:** SOLIDWORKS 2023 SP5.0 (`31.5.0.0052`) พร้อม Active FlexNet License & ScanTo3D (`swngre.dll`)
- **Architecture:** Hybrid Python Geometry Kernel (`trimesh` / `numpy` / `scipy` / `shapely` / `networkx`) + Early-Bound SOLIDWORKS 2023 COM (`pywin32`) + PySide6/PyVista Desktop UI

---

## Installation & Quick Usage

### 1. ติดตั้งแบบ Editable (ใน `.venv`)
```powershell
cd C:\Users\User\.gemini\antigravity\scratch\mesh2cad
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

### 2. เปิดโปรแกรม Desktop UI
```powershell
.\.venv\Scripts\python.exe -m mesh2cad.ui
```

### 3. รัน CLI (Mesh → Reference Curves → SOLIDWORKS `.SLDPRT`)
```powershell
.\.venv\Scripts\python.exe samples\generate_samples.py
.\.venv\Scripts\python.exe -m mesh2cad.cli run samples\test_b_lofted_duct.stl --project .\runs\duct_demo --axis Z --sections 8 --strategy adaptive --3d-curves
```

### 4. รันชุดทดสอบ
```powershell
# ทดสอบเฉพาะ Python Geometry & Pipeline (เร็ว ~7 วินาที)
.\.venv\Scripts\python.exe -m pytest -v -m "not solidworks"

# ทดสอบทั้งหมดรวม SOLIDWORKS 2023 COM จริง (~57 วินาที)
.\.venv\Scripts\python.exe -m pytest -v
```

---

## เอกสารในโปรเจกต์
- [AI_HANDOFF.md](AI_HANDOFF.md) — สรุปสถานะสำหรับ AI Agent ตัวถัดไป (อ่านก่อนแก้โค้ด)
- [CHANGELOG.md](CHANGELOG.md) — บันทึกประวัติการอัปเดตและสิ่งที่เพิ่ม/แก้ไขในแต่ละเวอร์ชัน Git
- [docs/DEVELOPMENT_METRICS.md](docs/DEVELOPMENT_METRICS.md) — ตัวชี้วัดการพัฒนา (KPIs), ผลประเมินความสมบูรณ์แต่ละระดับ และรายการจุดที่ต้องปรับปรุง
- [docs/USER_GUIDE_TH.md](docs/USER_GUIDE_TH.md) — คู่มือการใช้งานภาษาไทย (UI & CLI)
- [docs/FEASIBILITY_AND_ARCHITECTURE.md](docs/FEASIBILITY_AND_ARCHITECTURE.md) — ผลวิเคราะห์ความเป็นไปได้และสถาปัตยกรรม Hybrid 3 ชั้น
- [docs/API.md](docs/API.md) — เอกสาร API ของแต่ละโมดูล

---

## Project Folder Layout (Non-Destructive)
- `01_Original_Mesh/` — สำเนาต้นฉบับ (ห้ามแก้ไขทับ)
- `02_Cleaned_Mesh/` — `cleaned_mesh.stl`, `aligned_mesh.stl`, `prep_report.json`
- `03_Analysis/` — `intake_record.json`, `analysis_report.json`, preview image
- `04_Reference_Curves/` — `reference_curves_<AXIS>.json`
- `05_Surface/` — พื้นที่สำหรับ Surface (Phase 5)
- `06_Solid/` — ไฟล์ `.SLDPRT` ที่สร้างและเปิดตรวจซ้ำจาก SOLIDWORKS
- `07_Inspection/` — พื้นที่สำหรับ Deviation Reports (Phase 8)
- `08_Mold/` — พื้นที่สำหรับงานแม่พิมพ์ (Phase 9)
- `09_Export/` — STEP / IGES / STL exports
- `10_Reports/` — `solidworks_build_report.json`, `transaction_log.jsonl`, `backups/`
