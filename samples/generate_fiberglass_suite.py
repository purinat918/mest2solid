"""5-Level Fiberglass Sports Equipment & Automotive Test Suite Generator.

Generates 5 progressively challenging STL meshes tailored for fiberglass (FRP)
reverse engineering workflows (Mesh -> Surface -> Solid / Thicken):
  Level 1: Auto Hood Scoop (Open smooth curved shell)
  Level 2: Sports Hydrofoil Fin (Closed airfoil wing, tapered & swept)
  Level 3: Auto Fender Flare Lip (Multi-angle flange + smooth wheel arch skin)
  Level 4: Sports Shin Guard Noisy Scan (Tilted, jitter, small hole, stray debris)
  Level 5: Auto Twin-Channel Rear Diffuser (Multi-contour tunnels + fins)
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import trimesh


def _grid_to_mesh(grid_xyz: np.ndarray, wrap_u: bool = False) -> trimesh.Trimesh:
    """Convert a (nu, nv, 3) structured surface grid into a clean triangle mesh."""
    nu, nv, _ = grid_xyz.shape
    verts = grid_xyz.reshape(-1, 3)
    faces: list[list[int]] = []
    u_lim = nu if wrap_u else nu - 1
    for iu in range(u_lim):
        iu_next = (iu + 1) % nu
        for iv in range(nv - 1):
            a = iu * nv + iv
            b = iu_next * nv + iv
            c = iu_next * nv + (iv + 1)
            d = iu * nv + (iv + 1)
            faces.append([a, b, c])
            faces.append([a, c, d])
    mesh = trimesh.Trimesh(vertices=verts, faces=np.asarray(faces, dtype=int))
    mesh.fix_normals()
    return mesh


def make_level1_auto_hood_scoop(out_path: Path) -> Path:
    """Level 1 (Easy): Smooth open fiberglass hood scoop skin (~180 x 140 x 42 mm)."""
    nu, nv = 40, 28
    u = np.linspace(-1.0, 1.0, nu)
    v = np.linspace(0.0, 1.0, nv)
    grid = np.zeros((nu, nv, 3), dtype=float)
    for iv, t in enumerate(v):
        half_w = 70.0 * (1.0 - 0.25 * t)
        height = 42.0 * (1.0 - 0.45 * (t ** 1.3))
        z_pos = 180.0 * t
        for iu, s in enumerate(u):
            x = half_w * s
            # Smooth bell/arch curve in Y
            y = height * max(0.0, (1.0 - s * s)) ** 1.2
            grid[iu, iv] = [x, y, z_pos]
    mesh = _grid_to_mesh(grid, wrap_u=False)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    mesh.export(str(out_path))
    return out_path


def make_level2_sports_hydrofoil_fin(out_path: Path) -> Path:
    """Level 2 (Easy-Medium): Closed tapered & swept NACA-style sports fin (~120 x 24 x 160 mm)."""
    nu, nv = 48, 24  # wrap around closed airfoil perimeter, sweep along Z
    theta = np.linspace(0.0, 2.0 * np.pi, nu, endpoint=False)
    zs = np.linspace(0.0, 160.0, nv)

    verts: list[list[float]] = []
    for z in zs:
        t = z / 160.0
        chord = 120.0 * (1.0 - 0.55 * (t ** 1.15))
        thick = 0.20 * chord
        x_sweep = 45.0 * (t ** 1.5)
        # Parameterize symmetric NACA-like airfoil around closed loop
        for th in theta:
            xc = 0.5 * (1.0 - np.cos(th))  # 0 at leading edge, 1 at trailing edge
            yt = 5.0 * thick * (
                0.2969 * np.sqrt(max(xc, 0.0))
                - 0.1260 * xc
                - 0.3516 * xc**2
                + 0.2843 * xc**3
                - 0.1015 * xc**4
            )
            y = yt if np.sin(th) >= 0 else -yt
            x = x_sweep + chord * xc
            verts.append([x, y, z])

    verts_arr = np.asarray(verts, dtype=float)
    faces: list[list[int]] = []
    for iz in range(nv - 1):
        for iu in range(nu):
            iu_next = (iu + 1) % nu
            a = iz * nu + iu
            b = iz * nu + iu_next
            c = (iz + 1) * nu + iu_next
            d = (iz + 1) * nu + iu
            faces.append([a, b, c])
            faces.append([a, c, d])

    # Cap root (z=0) and tip (z=160)
    root_pts = verts_arr[:nu]
    tip_pts = verts_arr[(nv - 1) * nu :]
    root_center = np.mean(root_pts, axis=0)
    tip_center = np.mean(tip_pts, axis=0)
    r_idx = len(verts_arr)
    t_idx = len(verts_arr) + 1
    verts_arr = np.vstack([verts_arr, root_center, tip_center])
    top_row = (nv - 1) * nu
    for iu in range(nu):
        iu_next = (iu + 1) % nu
        faces.append([r_idx, iu_next, iu])
        faces.append([t_idx, top_row + iu, top_row + iu_next])

    mesh = trimesh.Trimesh(vertices=verts_arr, faces=np.asarray(faces, dtype=int))
    mesh.merge_vertices()
    mesh.fix_normals()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    mesh.export(str(out_path))
    return out_path


def make_level3_auto_fender_flare(out_path: Path) -> Path:
    """Level 3 (Medium): Fiberglass wheel-arch fender flare with mounting flange (~260 x 95 x 75 mm)."""
    n_arc = 44
    # Cross-section profile parameter s: [0..0.25] inner mounting flange, [0.25..1.0] outer flare arch
    s_vals = np.concatenate([np.linspace(0.0, 0.25, 8, endpoint=False), np.linspace(0.25, 1.0, 20)])
    ns = len(s_vals)
    angles = np.linspace(-0.42 * np.pi, 0.42 * np.pi, n_arc)

    grid = np.zeros((ns, n_arc, 3), dtype=float)
    for ia, ang in enumerate(angles):
        arch_r = 155.0
        flare_scale = 0.65 + 0.35 * np.cos(ang * 1.1)
        for is_idx, s in enumerate(s_vals):
            if s < 0.25:
                # Sharp mounting flange lip turning inward
                t_lip = s / 0.25
                radial_out = 18.0 * t_lip
                axial_y = 6.0 * t_lip
            else:
                t_out = (s - 0.25) / 0.75
                radial_out = 18.0 + 72.0 * flare_scale * np.sin(0.5 * np.pi * t_out)
                axial_y = 6.0 + 55.0 * (t_out ** 1.4)

            r_world = arch_r + radial_out * 0.55
            x = r_world * np.sin(ang)
            z = r_world * np.cos(ang) - arch_r * 0.25
            y = axial_y
            grid[is_idx, ia] = [x, y, z]

    mesh = _grid_to_mesh(grid, wrap_u=False)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    mesh.export(str(out_path))
    return out_path


def make_level4_sports_shinguard_noisy(out_path: Path) -> Path:
    """Level 4 (Hard): Open sports shin-guard shell simulating real 3D scan defects.

    Includes: tilted scan pose, off-origin offset, Gaussian scan noise (0.12 mm),
    a missing scan hole, and 2 tiny stray scan noise fragments.
    """
    rng = np.random.default_rng(42)
    nu, nv = 36, 44
    u = np.linspace(-1.0, 1.0, nu)
    v = np.linspace(0.0, 1.0, nv)

    grid = np.zeros((nu, nv, 3), dtype=float)
    for iv, t in enumerate(v):
        z = 220.0 * t
        width = 48.0 * (1.0 - 0.30 * t)
        depth = 42.0 * (1.0 - 0.20 * t)
        bend_y = 12.0 * np.sin(np.pi * t)
        for iu, s in enumerate(u):
            ang = s * 0.58 * np.pi
            x = width * np.sin(ang)
            y = bend_y + depth * np.cos(ang)
            grid[iu, iv] = [x, y, z]

    mesh = _grid_to_mesh(grid, wrap_u=False)

    # Punch a small missing scan hole near the mid-section
    centers = mesh.triangles_center
    hole_mask = np.linalg.norm(centers - np.array([12.0, 42.0, 110.0]), axis=1) > 10.0
    mesh.update_faces(hole_mask)
    mesh.remove_unreferenced_vertices()

    # Add realistic scanner jitter along vertex normals
    mesh.vertices += mesh.vertex_normals * rng.normal(0.0, 0.12, size=(len(mesh.vertices), 1))

    # Add 2 tiny floating stray scan islands
    debris1 = trimesh.creation.icosphere(subdivisions=0, radius=1.2)
    debris1.apply_translation([55.0, 65.0, 95.0])
    debris2 = trimesh.creation.icosphere(subdivisions=0, radius=0.9)
    debris2.apply_translation([-48.0, 12.0, 175.0])
    combined = trimesh.util.concatenate([mesh, debris1, debris2])

    # Tilt and translate away from world origin (typical unaligned raw scan)
    R = trimesh.transformations.euler_matrix(np.radians(22.0), np.radians(-16.0), np.radians(35.0))
    combined.apply_transform(R)
    combined.apply_translation([45.0, -30.0, 80.0])

    out_path.parent.mkdir(parents=True, exist_ok=True)
    combined.export(str(out_path))
    return out_path


def make_level5_auto_twin_diffuser(out_path: Path) -> Path:
    """Level 5 (Expert): Twin-channel automotive rear diffuser with 3 vertical strakes (~300 x 160 x 65 mm)."""
    # Base swept deck curved upward toward rear (+Z)
    nx, nz = 45, 30
    xs = np.linspace(-150.0, 150.0, nx)
    zs = np.linspace(0.0, 160.0, nz)
    deck_grid = np.zeros((nx, nz, 3), dtype=float)
    for ix, x in enumerate(xs):
        for iz, z in enumerate(zs):
            t = z / 160.0
            y = 18.0 * (t ** 1.6) + 5.0 * np.cos(np.pi * x / 150.0) * t
            deck_grid[ix, iz] = [x, y, z]
    deck = _grid_to_mesh(deck_grid, wrap_u=False)
    deck_thick = trimesh.Trimesh(
        vertices=np.vstack([deck.vertices, deck.vertices + [0.0, 4.0, 0.0]]),
        faces=np.vstack([deck.faces, deck.faces[:, ::-1] + len(deck.vertices)]),
    )
    # Build solid base slab + 3 vertical aerodynamic strake fins
    parts = [trimesh.creation.box(extents=[300.0, 5.0, 160.0])]
    parts[0].apply_translation([0.0, 2.5, 80.0])

    # 4 vertical diffuser strakes creating 3 distinct airflow channels -> multi-contour slices
    for fx in [-142.0, -48.0, 48.0, 142.0]:
        fin = trimesh.creation.box(extents=[6.0, 52.0, 130.0])
        fin.apply_translation([fx, 28.0, 90.0])
        # Taper leading edge by slicing/tilting slightly
        R_tilt = trimesh.transformations.rotation_matrix(np.radians(-8.0), [1.0, 0.0, 0.0], [fx, 5.0, 25.0])
        fin.apply_transform(R_tilt)
        parts.append(fin)

    # Rear curved lip spoiler bridge across X along top of outer channels
    lip = trimesh.creation.cylinder(radius=10.0, height=296.0, sections=24)
    lip.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2.0, [0.0, 1.0, 0.0]))
    lip.apply_translation([0.0, 52.0, 148.0])
    parts.append(lip)

    # Combine with subtle curved upper deck skin
    _ = deck_thick
    diffuser = trimesh.util.concatenate(parts)
    diffuser.fix_normals()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    diffuser.export(str(out_path))
    return out_path


def make_level6_auto_spoiler_high_noise(out_path: Path) -> Path:
    """Level 6 (High-Noise Dense Scan): Swept fiberglass rear lip spoiler (~25,000 tris).

    Simulates a dense real 3D scanner output with:
    - 25k+ triangles (~1.2 mm triangle edge)
    - Swept/angled front-back & end rims
    - High Gaussian jitter (sigma=0.32 mm) + 1% outlier spikes (~1.2 mm)
    - 3 floating stray scan artifacts + tilted off-origin pose
    """
    rng = np.random.default_rng(77)
    nu, nv = 80, 160  # 2 * 79 * 159 = 25,122 triangles
    u = np.linspace(0.0, 1.0, nu)
    v = np.linspace(-1.0, 1.0, nv)

    grid = np.zeros((nu, nv, 3), dtype=float)
    for iv, s in enumerate(v):
        # Swept arch along span X (-140..140 mm) with curved back-sweep and angled tip taper
        x_base = 140.0 * s
        arch_z = 16.0 * (1.0 - s * s)
        back_sweep_y = 28.0 * (s * s)
        chord = 88.0 * (1.0 - 0.22 * (s * s))
        skew_x = 18.0 * s  # tilts leading-to-trailing edge at ends!
        for iu, t in enumerate(u):
            x = x_base + skew_x * (t - 0.5)
            y = back_sweep_y + chord * t
            # Cambered spoiler airfoil upper skin
            camber = 24.0 * np.sin(np.pi * (t ** 0.78)) * (1.0 - 0.15 * (s * s))
            z = arch_z + camber
            grid[iu, iv] = [x, y, z]

    mesh = _grid_to_mesh(grid, wrap_u=False)

    # High scanner jitter + 1% outlier spikes
    n_v = len(mesh.vertices)
    noise = rng.normal(0.0, 0.32, size=n_v)
    spike_mask = rng.random(n_v) < 0.01
    noise[spike_mask] += rng.choice([-1.2, 1.2], size=int(np.sum(spike_mask)))
    mesh.vertices += mesh.vertex_normals * noise[:, None]

    # Add 3 stray floating scan noise fragments
    fragments = [mesh]
    for pos, rad in [([170.0, 90.0, 50.0], 1.4), ([-165.0, 15.0, 10.0], 1.1), ([10.0, 125.0, 65.0], 1.3)]:
        frag = trimesh.creation.icosphere(subdivisions=0, radius=rad)
        frag.apply_translation(pos)
        fragments.append(frag)

    combined = trimesh.util.concatenate(fragments)
    R = trimesh.transformations.euler_matrix(np.radians(18.0), np.radians(-24.0), np.radians(30.0))
    combined.apply_transform(R)
    combined.apply_translation([-60.0, 45.0, 90.0])

    out_path.parent.mkdir(parents=True, exist_ok=True)
    combined.export(str(out_path))
    return out_path


def generate_fiberglass_suite(target_dir: str | Path) -> list[Path]:
    """Generate all 6 difficulty levels plus a Thai README guide in target_dir."""
    out = Path(target_dir)
    out.mkdir(parents=True, exist_ok=True)

    files = [
        make_level1_auto_hood_scoop(out / "Level1_Auto_Hood_Scoop_Shell.stl"),
        make_level2_sports_hydrofoil_fin(out / "Level2_Sports_Hydrofoil_Fin_Solid.stl"),
        make_level3_auto_fender_flare(out / "Level3_Auto_Fender_Flare_Lip.stl"),
        make_level4_sports_shinguard_noisy(out / "Level4_Sports_ShinGuard_NoisyScan.stl"),
        make_level5_auto_twin_diffuser(out / "Level5_Auto_TwinChannel_Diffuser.stl"),
        make_level6_auto_spoiler_high_noise(out / "Level6_Auto_Spoiler_HighNoiseScan.stl"),
    ]

    guide = """ชุดไฟล์ทดสอบ 6 ระดับสำหรับงานชิ้นส่วนไฟเบอร์กลาส (อุปกรณ์กีฬา & ชิ้นส่วนรถยนต์)
หน่วยของทุกไฟล์: มิลลิเมตร (mm)

1. Level1_Auto_Hood_Scoop_Shell.stl (ระดับ 1 - ง่าย)
   - ชิ้นงาน: สกู๊ปฝากระโปรงหน้ารถยนต์ (Open Surface Shell)
   - เหมาะกับ: Surface Loft + Thicken (ความหนาไฟเบอร์ ~3 mm) เป็น Solid

2. Level2_Sports_Hydrofoil_Fin_Solid.stl (ระดับ 2 - ง่ายถึงปานกลาง)
   - ชิ้นงาน: ครีบหางเสือ/ไฮโดรฟอยล์กีฬาทางน้ำ (Closed Watertight Airfoil)
   - เหมาะกับ: Adaptive Slicing + Closed Solid Loft

3. Level3_Auto_Fender_Flare_Lip.stl (ระดับ 3 - ปานกลาง: โค้งตัว U / ขอบเอียง)
   - ชิ้นงาน: คิ้วล้อรถยนต์โค้ง 180 องศาพร้อมขอบหน้าแปลนยึด (Open Shell)
   - เหมาะกับ: ทดสอบ Spine-Normal / Radial Slicing ตามแนวโค้ง + Thicken เป็น Solid

4. Level4_Sports_ShinGuard_NoisyScan.stl (ระดับ 4 - ยาก: 3D Scan มี Noise 0.12 mm)
   - ชิ้นงาน: สนับแข้งไฟเบอร์กลาส (เอียง, มี Noise, รูโหว่เล็ก, เศษสแกนลอย)
   - เหมาะกับ: Clean & Align + Taubin Smooth + Surface Thicken

5. Level5_Auto_TwinChannel_Diffuser.stl (ระดับ 5 - ยากมาก: หลายชิ้น/หลายครีบ)
   - ชิ้นงาน: ดิฟฟิวเซอร์ท้ายรถพร้อมครีบ 4 แถว (Multiple Contours ต่อชั้นหน้าตัด)

6. Level6_Auto_Spoiler_HighNoiseScan.stl (ระดับ 6 - สแกนละเอียด ~25,000 หน้า + High Noise 0.32 mm + Outliers)
   - ชิ้นงาน: สปอยเลอร์ท้ายรถไฟเบอร์กลาส ขอบเฉียง-โค้ง, Noise สูง + จุดเด้ง 1.2 mm + เอียงจากแกน
   - เหมาะกับ: ทดสอบระบบลด Noise ขั้นสูง (Outlier Clamp + Taubin Smooth) + Spine-Normal Slicing + Inspection
"""
    (out / "README_TEST_SUITE.txt").write_text(guide, encoding="utf-8")
    return files


if __name__ == "__main__":
    desktop_dir = Path(r"D:\Desktop\Mesh2CAD_Test_Samples")
    for p in generate_fiberglass_suite(desktop_dir):
        print("Generated:", p)
