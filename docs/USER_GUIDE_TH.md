# คู่มือการใช้งาน Mesh2CAD AI Workshop (MVP v0.1.0)

คู่มือฉบับย่อสำหรับใช้งานระบบแปลงไฟล์ 3D Mesh (`.stl`, `.obj`, `.ply`, `.3mf`) ให้เป็นเส้นอ้างอิงและไฟล์ SOLIDWORKS `.SLDPRT` อัตโนมัติ

---

## 1. สิ่งที่ระบบทำได้ในเวอร์ชันปัจจุบัน (MVP v0.1.0)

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
4. **สร้างระนาบหน้าตัดและเส้นอ้างอิงอัตโนมัติ (`System 05`)**
   - ตัดหน้าตัดตามแกน `X`, `Y` หรือ `Z` ได้ทั้งแบบระยะเท่ากัน (`uniform`) และแบบแปรผันอัตโนมัติตามความโค้งและการเปลี่ยนแปลงรูปทรง (`adaptive`)
   - เชื่อม Segment เป็นเส้นรอบรูปที่มีลำดับ (`Closed` / `Open Contours`)
   - ตรวจจับหน้าตัดที่เป็น **วงกลมแท้** เพื่อสร้างเป็น `Circle` ใน SOLIDWORKS แทน Spline และ Fit **B-Spline** ที่เรียบและคุมค่าความคลาดเคลื่อน (mm) ได้
5. **เชื่อมต่อ SOLIDWORKS 2023 และสร้างไฟล์ `.SLDPRT` จริง (`System 06`)**
   - เชื่อมต่อ SOLIDWORKS ที่เปิดอยู่ หรือเปิดแบบ Background อัตโนมัติผ่าน Early-Bound COM (`sldworks.tlb`)
   - แปลงหน่วยจาก `mm` เป็น `meters` ของ SOLIDWORKS และแปลงพิกัดเข้า Local Sketch Plane ด้วย `ModelToSketchTransform`
   - สร้าง Reference Planes (`REF_PLANE_Z_001`, ...), 2D Sketches (`SEC_Z_001_C01`, ...) และ 3D Reference Curves (`CURVE_SEC_Z_001_C01`, ...)
   - บันทึกไฟล์ `.SLDPRT` ใน `06_Solid/` และเปิดกลับขึ้นมาตรวจ Feature Tree เพื่อยืนยันความสมบูรณ์
6. **หน้าต่าง Desktop 3D Viewer & CLI**
   - แสดงผล 3D Mesh + Bounding Box + Coordinate Axes + เส้นหน้าตัดแบบหมุน/ซูม/แพนได้ด้วย `PySide6 + PyVista`

### สิ่งที่ยังไม่รวมใน MVP (อยู่ในแผนเฟสถัดไป)
- ยังไม่สร้าง Loft / Boundary Surface, Knit Surface เป็น Solid Body, Deviation Heatmap (Mesh-to-CAD) และโครงสร้างแม่พิมพ์ (Parting Line / Core & Cavity) โดยอัตโนมัติ (ต้องสร้าง Surface/Solid ต่อจาก Sketch/Curve ที่ระบบส่งเข้า SOLIDWORKS หรือรออัปเดต Phase ถัดไป)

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
   - กด `Browse Mesh...` เพื่อเลือกไฟล์ `.stl`, `.obj`, `.ply` หรือ `.3mf`
   - ตรวจสอบ `Project Dir` (ระบบตั้งชื่อโฟลเดอร์โปรเจกต์ให้อัตโนมัติ หรือกด `Folder...` เพื่อเปลี่ยน)
   - เลือก `Declared Unit` ให้ตรงกับหน่วยจริงของชิ้นงาน (เช่น `mm`) และติ๊ก `Unit confirmed against physical part`
   - กด `Import & Analyze Mesh` -> ดูโมเดล 3D ในแท็บ **3D Mesh & Curves Viewer** และอ่านรายงานในแท็บ **Mesh Analysis & Plan**
2. **ส่วนที่ 2 — Mesh Preparation & Alignment (System 03):**
   - เลือก `Alignment` (`z_up_pca` แนะนำสำหรับชิ้นงานที่มีฐานเรียบ, `pca`, หรือ `none` หากชิ้นงานตั้งแกนมาถูกแล้ว)
   - ติ๊ก `Seat minimum Z on Z = 0` และ `Fill small holes` ตามต้องการ
   - กด `Clean & Align Mesh`
3. **ส่วนที่ 3 — Reference Section Curves (System 05):**
   - เลือก `Section Axis` (`Z`, `Y` หรือ `X`)
   - เลือก `Placement`: `adaptive` (เพิ่มหน้าตัดอัตโนมัติตรงจุดโค้ง/จุดเปลี่ยนรูปทรง) หรือ `uniform`
   - กำหนด `Section Count` (จำนวนระนาบหน้าตัด) และ `Fit Tol (mm)` (ความคลาดเคลื่อนยอมรับได้ เช่น `0.05` mm)
   - กด `Generate Section Curves` -> เส้นสีเขียวคือวงกลมที่ตรวจจับได้, เส้นสีส้มคือ B-Spline และดูรายละเอียดทุกเส้นในแท็บ **Reference Curves**
4. **ส่วนที่ 4 — SOLIDWORKS Automation (System 06):**
   - ติ๊ก `Create 2D Sketches on Reference Planes` (แนะนำ) และเลือกติ๊ก `Also create 3D Reference Curves` หากต้องการ Curve 3 มิติด้วย
   - หากต้องการดู SOLIDWORKS ทำงานบนหน้าจอให้ติ๊ก `Show SOLIDWORKS window during build` (ถ้าไม่ติ๊กจะทำงานแบบ Background เร็วกว่า)
   - กด `Send to SOLIDWORKS & Save .SLDPRT` และติดตามผลในแท็บ **SOLIDWORKS & Task Log**
   - เมื่อสำเร็จ ไฟล์จริงจะถูกบันทึกใน `<Project Dir>\06_Solid\<ชื่อชิ้นงาน>_reference.SLDPRT`

---

## 3. วิธีใช้งานผ่าน Command Line (CLI)

### สร้างไฟล์ STL ตัวอย่างสำหรับทดสอบ
```powershell
cd C:\Users\User\.gemini\antigravity\scratch\mesh2cad
.\.venv\Scripts\python.exe samples\generate_samples.py
```

### รัน Pipeline เต็มรูปแบบจนได้ไฟล์ `.SLDPRT`
```powershell
.\.venv\Scripts\python.exe -m mesh2cad.cli run samples\test_b_lofted_duct.stl --project .\runs\my_duct --unit mm --align z_up_pca --axis Z --sections 10 --strategy adaptive --curve-tol 0.05 --3d-curves
```

### คำอธิบาย Options สำคัญของ `mesh2cad.cli run`
- `--project <path>`: โฟลเดอร์เก็บผลลัพธ์ของงานนั้น
- `--unit {mm,cm,m,inch}`: หน่วยของไฟล์ Mesh ต้นทาง (ค่าเริ่มต้น `mm`)
- `--align {none,pca,z_up_pca}`: วิธีจัดแนวแกน (ค่าเริ่มต้น `z_up_pca`)
- `--axis {X,Y,Z}`: แกนที่ใช้ตัดหน้าตัด (ค่าเริ่มต้น `Z`)
- `--sections <N>`: จำนวนระนาบหน้าตัด (ค่าเริ่มต้น `8`)
- `--strategy {uniform,adaptive}`: วิธีวางระยะหน้าตัด (ค่าเริ่มต้น `adaptive`)
- `--curve-tol <mm>`: ค่าความคลาดเคลื่อนสำหรับ Fit B-Spline/Circle (ค่าเริ่มต้น `0.05`)
- `--3d-curves`: สร้าง 3D Reference Curves เพิ่มเติมจาก 2D Sketches
- `--visible`: เปิดหน้าต่าง SOLIDWORKS ให้เห็นระหว่างสร้างโมเดล
- `--no-sw`: รันเฉพาะวิเคราะห์/เตรียม Mesh/สร้างหน้าตัดเป็น JSON โดยยังไม่ส่งเข้า SOLIDWORKS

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
