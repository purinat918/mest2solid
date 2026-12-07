# คู่มือการใช้งาน Mesh2CAD AI Workshop (v0.2.0)

คู่มือสำหรับใช้งานระบบแปลงไฟล์ 3D Mesh (`.stl`, `.obj`, `.ply`, `.3mf`) ให้เป็นเส้นอ้างอิง, **Surface**, และ **Solid Model** ใน SOLIDWORKS `.SLDPRT` อัตโนมัติ (เหมาะสำหรับงานชิ้นส่วนไฟเบอร์กลาส อุปกรณ์กีฬา และชิ้นส่วนรถยนต์)

---

## 1. สิ่งที่ระบบทำได้ในเวอร์ชันปัจจุบัน (v0.2.0)

### ทำได้แล้วและทดสอบจริงกับ SOLIDWORKS 2023 SP5.0
1. **นำเข้าไฟล์และจัดการโปรเจกต์แบบ Non-Destructive (`System 01`)**
   - รองรับไฟล์ Mesh: `.stl`, `.obj`, `.ply`, `.3mf`
   - ตรวจจับไฟล์ CAD B-Rep (`.step`, `.stp`, `.igs`, `.iges`) เพื่อแยกออกจาก Mesh และเตือนผู้ใช้
   - คัดลอกไฟล์ต้นฉบับเข้า `01_Original_Mesh/` พร้อมเก็บค่า SHA-256 และเตือนให้ยืนยันหน่วย (`mm`, `cm`, `m`, `inch`) โดยเฉพาะไฟล์ `.stl` ที่ไม่มีข้อมูลหน่วยในตัวไฟล์
   - สร้างโฟลเดอร์งานมาตรฐาน 10 โฟลเดอร์ (`01_Original_Mesh` ถึง `10_Reports`) และบันทึกประวัติการทำงานใน `10_Reports/transaction_log.jsonl`
2. **วิเคราะห์ขนาด คุณภาพ และรูปทรงเบื้องต้น (`System 02`)**
   - คำนวณ Bounding Box (`X, Y, Z, Center, Diagonal` หน่วย `mm`), จำนวน Vertices/Triangles, Surface Area และ Volume (เฉพาะเมื่อ Mesh ปิดสนิทและ Normal ถูกต้อง)
   - ตรวจข้อบกพร่อง: Open Boundary Edges, Non-manifold Edges, Duplicate Vertices, Degenerate Triangles, Aspect Ratio P95, Connected Components
   - วิเคราะห์ความโค้ง (Dihedral Angle) และตรวจจับพื้นที่เบื้องต้นแบบเรขาคณิต (`plane`, `cylinder_candidate`, `freeform`) พร้อมแนะนำแนวทางสร้างโมเดล
3. **ทำความสะอาดและจัดแนวชิ้นงาน (`System 03`)**
   - รวมจุดซ้ำ, ลบหน้าสามเหลี่ยมเสื่อมสภาพ/ซ้ำซ้อน, กรองเศษ Mesh แปลกปลอมขนาดเล็ก, ซ่อม Normal และอุดรูขนาดเล็ก
   - จัดแนวแกนอัตโนมัติ: `z_up_pca` (วางระนาบเรียบหลักขนาน XY + จัดแกนยาว), `pca` (แกนหลักตามความแปรปรวน), หรือ `none` (คงพิกัดเดิม) พร้อมวางฐานที่ `Z = 0`
4. **สร้างหน้าตัดและเส้นอ้างอิงอัตโนมัติ (`System 05`)**
   - ตัดหน้าตัดตามแกน `X`, `Y` หรือ `Z` ได้ทั้งแบบระยะเท่ากัน (`uniform`) และแบบแปรผันอัตโนมัติตามความโค้งและการเปลี่ยนแปลงรูปทรง (`adaptive`)
   - จัดเรียงทิศทางและจุดเริ่มของเส้นตัดข้ามชั้น (`Seam & Direction Alignment`) เพื่อป้องกัน Surface Loft บิดเป็นเกลียว
   - ตรวจจับหน้าตัดที่เป็น **วงกลมแท้** เพื่อสร้างเป็น `Circle` ใน SOLIDWORKS แทน Spline และ Fit **B-Spline** ที่เรียบและคุมค่าความคลาดเคลื่อน (mm) ได้
5. **สร้าง Surface และ Solid ใน SOLIDWORKS 2023 อัตโนมัติ (`System 06, 07, 09`)**
   - สร้าง Reference Planes (`REF_PLANE_*`), 2D Sketches (`SEC_*`), และ 3D Reference Curves (`CURVE_*`)
   - **โหมด `auto_solid` (ค่าเริ่มต้น):**
     - ถ้าเป็นหน้าตัดปิด (Closed Contours) → สร้าง **Lofted Solid (`LOFT_SOLID_001`)** โดยตรง (ถ้า Loft Solid ไม่ผ่านจะตกกลับเป็น Surface Loft ให้อัตโนมัติ)
     - ถ้าเป็นผิวเปิดด้านเดียว (Open Shell เช่น สแกนผิวไฟเบอร์กลาส) → สร้าง **Lofted Surface (`LOFT_SURFACE_001`)** แล้ว **Thicken (`THICKEN_SOLID_001`)** ตามความหนาไฟเบอร์ (`FRP Thicken mm` เช่น `3.0 mm`) ให้เป็น Solid Body จริง
   - เปิดไฟล์ `.SLDPRT` ซ้ำเพื่อตรวจจำนวน Surface/Solid Bodies และคำนวณ Volume (`mm^3`) / Surface Area (`mm^2`)
6. **หน้าต่าง Desktop 3D Viewer & CLI**
   - แสดงผล 3D Mesh + Bounding Box + Coordinate Axes + เส้นหน้าตัดแบบหมุน/ซูม/แพนได้ด้วย `PySide6 + PyVista`

### สิ่งที่ยังอยู่ในแผนถัดไป (`v0.3.0+`)
- ระบบตรวจความคลาดเคลื่อน Mesh-to-CAD Deviation (`mm` + Heatmap เขียว/เหลือง/แดง)
- การแบ่งโซนชิ้นงานหลายกิ่ง (เช่น Diffuser ครีบหลายแนว) และการออกแบบแม่พิมพ์ (`Draft`, `Parting Line`, `Core/Cavity`)

---

## 2. วิธีใช้งานผ่านหน้าต่างโปรแกรม (Desktop UI)

### เปิดโปรแกรม
เปิด PowerShell แล้วรันคำสั่ง:
```powershell
cd C:\Users\User\.gemini\antigravity\scratch\mesh2cad
.\.venv\Scripts\python.exe -m mesh2cad.ui
```

### ขั้นตอนการใช้งานทีละขั้นบนหน้าจอ
1. **ส่วนที่ 1 — File Intake & Units (System 01):**
   - กด `Browse Mesh...` เพื่อเลือกไฟล์ `.stl`, `.obj`, `.ply` หรือ `.3mf` (ลองใช้ไฟล์ทดสอบใน `D:\Desktop\Mesh2CAD_Test_Samples\`)
   - ตรวจสอบ `Declared Unit` (เช่น `mm`) และติ๊ก `Unit confirmed against physical part`
   - กด `Import & Analyze Mesh`
2. **ส่วนที่ 2 — Mesh Preparation & Alignment (System 03):**
   - เลือก `Alignment` (`z_up_pca`, `pca`, หรือ `none` สำหรับไฟล์ที่จัดแกนมาแล้ว) แล้วกด `Clean & Align Mesh`
3. **ส่วนที่ 3 — Reference Section Curves (System 05):**
   - เลือก `Section Axis` (`Z`, `Y`, `X`), `Placement` (`adaptive` / `uniform`), `Section Count`, และ `Fit Tol (mm)`
   - กด `Generate Section Curves` -> เส้นสีเขียวคือวงกลม, เส้นสีส้มคือ B-Spline
4. **ส่วนที่ 4 — SOLIDWORKS Surface & Solid (System 06-09):**
   - เลือก `Build Mode`:
     - `auto_solid`: เลือก Solid Loft / Surface+Thicken ให้อัตโนมัติตามลักษณะหน้าตัด
     - `surface_thicken`: บังคับสร้าง Surface Loft แล้ว Thicken เป็นแผ่นไฟเบอร์หนาตาม `FRP Thicken (mm)`
     - `solid_loft`: สร้าง Solid Loft จากหน้าตัดปิด
     - `surface_loft`: สร้างเฉพาะ Surface Loft (เผื่อเอาไป Trim/Fillet ต่อเองใน SOLIDWORKS)
     - `sketches_only`: สร้างเฉพาะ Plane + Sketch
   - กด `Build Surface / Solid in SOLIDWORKS (.SLDPRT)` แล้วรอรับไฟล์จริงใน `<Project Dir>\06_Solid\<ชื่อชิ้นงาน>_cad.SLDPRT`

---

## 3. วิธีใช้งานผ่าน Command Line (CLI)

### สร้างชุดไฟล์ทดสอบไฟเบอร์กลาส 5 ระดับบน Desktop
```powershell
cd C:\Users\User\.gemini\antigravity\scratch\mesh2cad
.\.venv\Scripts\python.exe samples\generate_fiberglass_suite.py
```

### รัน Pipeline เต็มรูปแบบจนได้ Surface / Solid `.SLDPRT`
```powershell
# ตัวอย่าง Level 1 (Open Fiberglass Shell -> Surface Loft + Thicken 3 mm -> Solid)
.\.venv\Scripts\python.exe -m mesh2cad.cli run "D:\Desktop\Mesh2CAD_Test_Samples\Level1_Auto_Hood_Scoop_Shell.stl" --project .\runs\hood_scoop --align none --axis Z --sections 6 --strategy adaptive --mode surface_thicken --thicken-mm 3.0

# ตัวอย่าง Level 2 (Closed Hydrofoil Fin -> Solid Loft)
.\.venv\Scripts\python.exe -m mesh2cad.cli run "D:\Desktop\Mesh2CAD_Test_Samples\Level2_Sports_Hydrofoil_Fin_Solid.stl" --project .\runs\hydrofoil_fin --align none --axis Z --sections 6 --strategy adaptive --mode solid_loft
```

### Options สำคัญของ `mesh2cad.cli run`
- `--mode {sketches_only,auto_solid,surface_loft,solid_loft,surface_thicken}`: โหมดสร้าง CAD (ค่าเริ่มต้น `auto_solid`)
- `--thicken-mm <mm>`: ความหนาแผ่นไฟเบอร์สำหรับโหมด `surface_thicken` (ค่าเริ่มต้น `3.0`)
- `--project <path>`, `--unit {mm,cm,m,inch}`, `--align {none,pca,z_up_pca}`, `--axis {X,Y,Z}`, `--sections <N>`, `--strategy {uniform,adaptive}`, `--curve-tol <mm>`, `--3d-curves`, `--visible`, `--no-sw`

---

## 4. โครงสร้างไฟล์ผลลัพธ์ในแต่ละโปรเจกต์

- `01_Original_Mesh/` — สำเนาไฟล์ Mesh ต้นฉบับ (ไม่ถูกแก้ไขหรือทับ)
- `02_Cleaned_Mesh/` — `cleaned_mesh.stl`, `aligned_mesh.stl`, `prep_report.json`
- `03_Analysis/` — `intake_record.json`, `analysis_report.json`
- `04_Reference_Curves/` — `reference_curves_<AXIS>.json` (พิกัดจุด, B-spline, ค่าความคลาดเคลื่อน)
- `06_Solid/` — ไฟล์ `<name>_reference.SLDPRT` ที่เปิดแก้ไขต่อใน SOLIDWORKS ได้ทันที
- `10_Reports/` — `solidworks_build_report.json`, `transaction_log.jsonl`, `backups/`

---

## 5. การนำ `.SLDPRT` ไปทำงานต่อใน SOLIDWORKS
1. เปิดไฟล์ใน `06_Solid/*.SLDPRT` ด้วย SOLIDWORKS 2023
2. ใน FeatureManager Design Tree จะเห็น `REF_PLANE_Z_001...`, `SEC_Z_001_C01...` (Sketch) และ `CURVE_SEC_Z_001_C01...` (ถ้าเลือก `--3d-curves`)
3. สามารถเลือก Sketch `SEC_Z_*` เพื่อทำคำสั่ง **Lofted Surface / Boss-Extrude / Lofted Boss** ต่อได้ทันทีโดยไม่ต้องเสียเวลาสร้าง Plane และวาดเส้น Contour ด้วยมือทั้งหมด
