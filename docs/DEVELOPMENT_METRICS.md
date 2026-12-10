# Development Metrics, KPIs & Honest Readiness Assessment (`v0.4.0`)

เอกสารนี้ใช้เป็น **เกณฑ์ชี้วัดมาตรฐาน (KPIs)** ทุกครั้งที่อัปเกรดระบบ เพื่อวัดว่าระบบรองรับงาน 3D Scan ไฟเบอร์กลาสได้กว้างขึ้น แม่นยำขึ้น และเร็วขึ้นจริงหรือไม่

---

## 1. ตัวชี้วัดหลักในการพัฒนาต่อ (Engineering KPIs)

ทุกครั้งที่จบ 1 Task / Version ควรวัดผลผ่าน 5 แกนนี้บนชุดทดสอบ (`Level 1` – `Level 6` + ไฟล์สแกนจริง):

| แกนชี้วัด (KPI) | ตัวเลขที่วัดจริง | เกณฑ์เป้าหมาย (Production Target) |
|---|---|---|
| **1. Solid Success Rate** | `%` ของชิ้นงานที่สร้าง `Solid Body >= 1` ใน `.SLDPRT` สำเร็จโดยไม่ออก Error | Easy `100%`, Medium `>= 90%`, Hard `>= 75%` |
| **2. Geometric Accuracy** | `Mean Abs Deviation`, `P95`, `Max`, `% Within Tolerance` (`inspection.py`) | ชิ้นงานไฟเบอร์กลาสทั่วไป: `Mean <= 0.30 mm`, `P95 <= 0.80 mm`, `>= 90% within 1.0 mm` |
| **3. Edge & Boundary Fidelity** | `BBox Delta (X, Y, Z)` และความคลาดเคลื่อนบริเวณขอบตัด (`Max` ที่ขอบ) | ขอบไม่ถูกตัดทิ้งเกิน `1.0 mm` (เก็บขอบเอียง/หน้า-หลังครบ) |
| **4. Scan Robustness** | จำนวน Triangles สูงสุดที่รันจบ + ระดับ Noise (`mm`) + รูโหว่ที่รับได้ | รองรับไฟล์สแกนจริง `100,000 – 500,000 tris`, Noise `0.35+ mm` ภายใน `< 120s` |
| **5. Usability & Reversibility** | จำนวนขั้นตอนที่ต้องแก้มือใน SOLIDWORKS + ความสามารถย้อนแก้รายขั้น | ลดเวลาหน้า CAD จากชั่วโมงเหลือ `< 3 นาที` และ Rewind/ปรับ Tolerance ซ้ำได้ทุกขั้น |

---

## 2. ประเมินความสมบูรณ์ปัจจุบัน (`v0.4.0`) — รายงานตรงไปตรงมา

### A. ระดับความพร้อมแยกตามความยากของงาน
| ระดับงาน | ตัวอย่างชิ้นงาน | ความสมบูรณ์ปัจจุบัน | สิ่งที่ทำได้จริงแล้ว | สิ่งที่ยังทำไม่ได้ / จุดอ่อน |
|---|---|---|---|---|
| **งานง่าย (Easy)** | `Level 1` Hood Scoop, `Level 2` Hydrofoil Fin, `Sample_Scan_Hydrofoil_Wing` | **~90–95%** | สร้าง `1 Solid Body` อัตโนมัติ (ทั้ง `solid_loft` และ `surface_thicken`), ขอบใกล้ขอบจริง `0.3%`, ผ่าน Deviation Inspection (`Mean < 0.5 mm` บน Level 2) | ยังไม่มี Auto-Fillet ลบมุมคมที่เกิดจาก Thicken |
| **งานกลาง (Medium — 3D Scan มี Noise)** | `Level 4` Shin Guard (`0.12 mm` noise + hole + debris), `Level 6` Spoiler (`25k tris`, `0.32 mm` noise + spikes) | **~75–85%** | ลบเศษลอยอัตโนมัติ, ตัด Spike outliers + Taubin Smooth โดยขอบไม่หด, `SPINE` slicing สร้าง `1 Solid Body` สำเร็จ (`95,062 mm³`, `74,122 mm³`), วัด Deviation ได้ (`Mean 0.69–0.98 mm`) | บริเวณรูโหว่ขนาดกลางและขอบปลายที่เอียงมากยังมีความคลาดเคลื่อนสูง (`Max 19–24 mm` ตรงจุดขอบที่ถูกข้ามหรือรูโหว่) |
| **งานยาก (Hard — ขอบหักมุม / หลายชิ้น)** | `Level 3` Fender Flare (โค้ง 180° + ขอบหน้าแปลน), `Level 5` Diffuser (ฐาน + ครีบ 4 แถว + ท่อท้าย) | **~25–40%** | `Level 3`: ตัดหน้าตัด `SPINE` เรียงรอบโค้งได้ครบ 8 เส้นเดี่ยว; `Level 5`: สร้าง Solid แผ่นฐาน (`_C01`) ได้ | `Level 3`: SOLIDWORKS Loft ล้มเหลวตรงมุมหักคมหน้าแปลน (`Solids=0`); `Level 5`: ยังไม่ Loft Contour รอง (`_C02` วงกลม) และไม่แยกชิ้นครีบ 4 แถว |

### B. ขนาดและประเภทโมเดลที่รองรับได้ตอนนี้
- **รูปแบบไฟล์:** `.stl`, `.obj`, `.ply`, `.3mf` (ตรวจจับ `.step`/`.igs` แยกต่างหาก)
- **ขนาด Mesh ที่ทดสอบจริงแล้ว:** `512` ถึง **`25,182` Triangles** (ไฟล์ ~`1.2 MB`) ทำงานจบใน ~`15–45 วินาที` ต่อชิ้น
- **ขีดจำกัดที่ยังไม่ดีพอสำหรับสแกนจริงขนาดใหญ่ (`100k – 1M+ Triangles`):**
  - `_clamp_scanner_outliers` และ `mesh_plane` บนไฟล์ `300k–1M tris` จะเริ่มช้าและกิน RAM เพราะยังไม่มี **Auto-Decimation Step** (ลดสามเหลี่ยมแบบรักษารูปทรงเหลือ `30k–60k tris` อัตโนมัติก่อน Smooth/Slice)

---

## 3. รายงานจุดที่ยังไม่ดี & แผนพัฒนาให้สมบูรณ์

เรียงตามลำดับความคุ้มค่า (Impact สูงสุดต่อ 1 รอบพัฒนา):

1. **[P0 — แก้ไปบางส่วนใน `v0.4.2`] 2-Direction Boundary Surface & Surface Trim (`TASK-01`):**
   - **สถานะ v0.4.2 (ทดสอบจริงใน SOLIDWORKS 2023):** `Level 3` สร้าง Solid ได้แล้วด้วย Segmented Loft + Knit (`--sections 20`, 3 mm: `Mean 0.426 mm`, `P95 0.736 mm`, `84%` ภายใน 0.5 mm) แต่ปลายขอบเปิดยังคลาดเคลื่อนสูงสุด ~17 mm และต้องใช้หน้าตัด >= 20 (ค่า 8 ให้ Mean 2.5 mm)
   - **จุดอ่อนเดิม:** `Level 3` (มุมหักหน้าแปลนคม) Loft ไม่ผ่าน และขอบเอียงด้านหน้า-หลังของ `Level 4 / 6` มี `Max Deviation` สูงตรงปลาย
   - **ต้องพัฒนา:** ดึง **3D Open Boundary Loop** เป็น Guide Rail + ใช้ `InsertNetBlend2` (Boundary Surface) หรือ Loft เลยขอบแล้ว `InsertSurfaceTrim` ตัดแต่งตามเส้นขอบจริง
2. **[P0 — เสร็จแล้วใน `v0.4.1`] Auto-Decimation สำหรับไฟล์สแกนจริงขนาดใหญ่ (`100k–1M+ tris`):**
   - **สถานะ:** เพิ่ม `auto_decimate=True` (ลดเหลือ `50,000 faces` อัตโนมัติเมื่อ `> 60,000 faces` ก่อน Smooth/Slice) + UI `Target Faces` & `Auto-decimate > 60k faces` + CLI `--target-faces` / `--no-auto-decimate` แล้ว (`fast-simplification`) ทดสอบผ่านบนไฟล์ `81,920 faces` (`81,920 -> ~50,000`)
3. **[P1] Multi-Contour & Multi-Body Decomposition (`TASK-02`):**
   - **จุดอ่อนตอนนี้:** `Level 5` ข้ามวงกลม `_C02` และไม่แยกครีบ 4 แถว
   - **ต้องพัฒนา:** Loft ทุก Contour Group (`_C01`, `_C02`, ...) และแยกชิ้นส่วนย่อย (`mesh.split()`) Slice ตามแกนที่เหมาะกับแต่ละชิ้น
4. **[P1] Large-Hole Bridging / Patching สำหรับสแกนแหว่ง:**
   - **จุดอ่อนตอนนี้:** `trimesh.fill_holes()` อุดได้เฉพาะรูสามเหลี่ยมเล็กๆ รูโหว่ใหญ่ที่เกิดจากมุมอับแสงสแกนเนอร์ยังทำให้เส้น Contour ขาดเป็น Open-split
   - **ต้องพัฒนา:** เพิ่ม Surface Patch / Poisson-or-RBF Hole Bridging หรือตัวเลือกข้าม/เชื่อม Gap ระดับ Contour
5. **[P2] Export `.STEP` / `.IGES` + PDF Report (`TASK-03`) และ Fiberglass Mold Assistant (`TASK-06`):**
   - ส่งมอบไฟล์กลาง `.STEP` สำหรับโรงงาน CNC กัดโมลด์ และเพิ่ม Draft / Parting Surface / Shrinkage X-Y-Z
