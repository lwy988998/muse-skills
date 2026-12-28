# -*- coding: utf-8 -*-
"""
通用 Blender 5.3.1 装配脚本：
  - 导入 MoGe-2 重建的三组断层裁剪 3D OBJ 网格（mesh_wide / mesh_mid / mesh_close）
  - 导入 Depth-Anything-3 解算的全程平滑相机轨迹 Cam_Main + 可视化轨迹线与起中终标记球
  - 配置 Blender 5.3.1 Cycles CUDA + OpenImageDenoise 与 ShaderNodeWireframe 灰白素模线框材质
  - 自动渲染主相机视角（隐藏轨迹球防遮挡）+ 离轴 3/4 俯瞰视角，并保存可 360° 旋转查看的 .blend 工程

用法:
  blender.exe --background --python build_blender_scene.py --python-exit-code 1 -- \
    --moge-dir <DIR> --da3-npz <NPZ> --out-blend <BLEND> --renders-dir <DIR> --theme cosmic
"""
import sys
import math
import argparse
import bpy
import numpy as np
from mathutils import Matrix, Vector
from pathlib import Path

R_CV_TO_BL = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, -1.0, 0.0]], dtype=np.float64)
DIAG_CV_CAM_TO_BL = np.diag([1.0, -1.0, -1.0])

WORLD_COLORS = {
    "ice": ((0.48, 0.54, 0.60, 1.0), 0.95),
    "cosmic": ((0.14, 0.17, 0.23, 1.0), 0.72),
    "warm": ((0.50, 0.48, 0.46, 1.0), 0.95),
}


def parse_args():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    else:
        argv = []
    p = argparse.ArgumentParser()
    p.add_argument("--moge-dir", required=True)
    p.add_argument("--da3-npz", required=True)
    p.add_argument("--out-blend", required=True)
    p.add_argument("--renders-dir", required=True)
    p.add_argument("--theme", default="ice")
    return p.parse_args(argv)


def setup_cycles_cuda(scene, n_total, res_x=960, res_y=540, samples=24):
    scene.render.engine = "CYCLES"
    scene.cycles.device = "GPU"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "CUDA"
    prefs.get_devices()
    for d in prefs.devices:
        d.use = (d.type == "CUDA")
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.03
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    scene.cycles.max_bounces = 4
    scene.cycles.diffuse_bounces = 2
    scene.cycles.glossy_bounces = 2
    scene.cycles.transmission_bounces = 2
    scene.cycles.ao_bounces = 2
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.resolution_percentage = 100
    scene.render.fps = 24
    scene.frame_start = 1
    scene.frame_end = int(n_total)
    scene.view_settings.view_transform = "AgX"


def make_clay_wire_material(name, base_col, wire_px=0.75, wire_col=(0.14, 0.30, 0.42, 1.0)):
    mat = bpy.data.materials.new(name)
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.56
    bsdf.inputs["Specular IOR Level"].default_value = 0.38

    wf = nt.nodes.new("ShaderNodeWireframe")
    wf.use_pixel_size = True
    wf.inputs["Size"].default_value = wire_px

    ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.samples = 2
    ao.inputs["Distance"].default_value = 1.6
    ao.inputs["Color"].default_value = base_col

    mix_ao = nt.nodes.new("ShaderNodeMix")
    mix_ao.data_type = "RGBA"
    mix_ao.blend_type = "MULTIPLY"
    mix_ao.inputs["Factor"].default_value = 0.65
    mix_ao.inputs["A"].default_value = base_col
    nt.links.new(ao.outputs["AO"], mix_ao.inputs["B"])

    mix_wire = nt.nodes.new("ShaderNodeMix")
    mix_wire.data_type = "RGBA"
    nt.links.new(wf.outputs["Fac"], mix_wire.inputs["Factor"])
    nt.links.new(mix_ao.outputs["Result"], mix_wire.inputs["A"])
    mix_wire.inputs["B"].default_value = wire_col

    nt.links.new(mix_wire.outputs["Result"], bsdf.inputs["Base Color"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def make_emissive_mat(name, color, strength=3.5):
    mat = bpy.data.materials.new(name)
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (*color, 1.0)
    em.inputs["Strength"].default_value = strength
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return mat


def import_obj(path: Path, name: str):
    if not path.exists():
        return None
    before = set(bpy.data.objects)
    bpy.ops.wm.obj_import(filepath=str(path), forward_axis="Y", up_axis="Z")
    added = [o for o in bpy.data.objects if o not in before]
    if not added:
        return None
    obj = added[0]
    obj.name = name
    for p in obj.data.polygons:
        p.use_smooth = True
    return obj


def build_blender_blackhole_3d(scene, cam_obj, da3_npz_path: Path, bh_track_path: Path, proof_frame_idx: int, dist_bg: float = 42.0):
    """在 Blender 5.3.1 世界空间中按照追踪的真实视线与视张角，建出完整 3D 卡冈图雅黑洞实体模型！"""
    import bmesh

    bh = np.load(bh_track_path)
    da3 = np.load(da3_npz_path)
    R_wc_all = da3["R_wc_all"] if "R_wc_all" in da3 else da3["R_wc_240"]
    cam_pos_all = da3["cam_pos_all"] if "cam_pos_all" in da3 else da3["cam_pos_240"]
    K_all = da3["K_all"] if "K_all" in da3 else da3["K_240"]
    orig_w, orig_h = da3["orig_wh"]

    idx = min(max(proof_frame_idx, 0), len(R_wc_all) - 1)
    cx_n = float(bh["cx"][idx])
    cy_n = float(bh["cy"][idx])
    r_n = float(bh["r_bh"][idx])
    tilt_rad = float(bh["tilt"][idx])

    # 在 proof_frame_idx 的 OpenCV 相机坐标系中沿像素射线放置黑洞
    fx, fy = float(K_all[idx, 0, 0]), float(K_all[idx, 1, 1])
    cx_p, cy_p = float(K_all[idx, 0, 2]), float(K_all[idx, 1, 2])
    u, v = cx_n * orig_w, cy_n * orig_h
    ray_c = np.array([(u - cx_p) / max(fx, 1e-5), (v - cy_p) / max(fy, 1e-5), 1.0], dtype=np.float64)
    ray_c /= np.linalg.norm(ray_c)
    center_cv = cam_pos_all[idx] + R_wc_all[idx] @ (ray_c * dist_bg)
    center_bl = Vector((R_CV_TO_BL @ center_cv).tolist())

    # 真实视张角换算 3D 事件视界半径
    r_world = max(2.2, (r_n * orig_w / max(fx, 1e-5)) * dist_bg)

    # 面向相机的局部旋转基准（X 右、Y 沿视线远离、Z 上）再绕视线倾转 tilt_rad
    cam_pos_bl = Vector((R_CV_TO_BL @ cam_pos_all[idx]).tolist())
    view_dir = (cam_pos_bl - center_bl).normalized()
    base_quat = view_dir.to_track_quat("Y", "Z")
    # 在 Blender 中绕视线 +Y 旋转 -tilt_rad 对齐原图卡冈图雅黑洞赤道倾角
    tilt_mat = Matrix.Rotation(-tilt_rad, 4, "Y")
    root = bpy.data.objects.new("BlackHole_Gargantua_Root", None)
    bpy.context.collection.objects.link(root)
    root.location = center_bl
    root.rotation_euler = (base_quat.to_matrix().to_4x4() @ tilt_mat).to_euler()

    mat_horizon = make_clay_wire_material("Mat_BH_EventHorizon", (0.04, 0.048, 0.065, 1.0), 1.05, (0.58, 0.88, 1.0, 1.0))
    mat_disk = make_clay_wire_material("Mat_BH_AccretionDisk", (0.76, 0.80, 0.85, 1.0), 1.35, (0.14, 0.34, 0.46, 1.0))

    # 1. 事件视界 3D 核心球
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=r_world, location=(0, 0, 0))
    sph = bpy.context.active_object
    sph.name = "BlackHole_EventHorizon"
    for p in sph.data.polygons:
        p.use_smooth = True
    sph.data.materials.append(mat_horizon)
    sph.parent = root

    # 2. 侧视倾斜赤道吸积盘环状网格（几乎正对边缘，微俯 2.5° 显示纤细震撼的横穿光盘！）
    bm = bmesh.new()
    n_ang, n_rad = 64, 12
    r_in, r_out = r_world * 1.03, r_world * 2.50
    verts_grid = []
    for j in range(n_rad):
        tr = j / (n_rad - 1)
        rr = r_in + (r_out - r_in) * tr
        row = []
        for i in range(n_ang):
            ang = (i / n_ang) * 2.0 * math.pi
            x = rr * math.cos(ang)
            y = rr * math.sin(ang)
            z = math.sin(ang * 2.0) * r_world * 0.015 * (1.0 - tr * 0.5)
            row.append(bm.verts.new((x, y, z)))
        verts_grid.append(row)
    for j in range(n_rad - 1):
        for i in range(n_ang):
            i2 = (i + 1) % n_ang
            f = bm.faces.new((verts_grid[j][i], verts_grid[j + 1][i], verts_grid[j + 1][i2], verts_grid[j][i2]))
            f.smooth = True
    disk_mesh = bpy.data.meshes.new("BH_AccretionDisk_Mesh")
    bm.to_mesh(disk_mesh)
    bm.free()
    disk = bpy.data.objects.new("BlackHole_AccretionDisk", disk_mesh)
    bpy.context.collection.objects.link(disk)
    disk.rotation_euler = (math.radians(2.8), 0.0, 0.0)
    disk.data.materials.append(mat_disk)
    disk.parent = root

    # 3. 上下弯曲引力透镜光子弧（略微收薄并在核心后方优雅拱起，带纤细 3D 弧面网格！）
    for side, sgn in [("Top", 1.0), ("Bottom", -1.0)]:
        bm_a = bmesh.new()
        na, nr = 40, 8
        ag = []
        for j in range(nr):
            tr = j / (nr - 1)
            rr = r_world * (1.02 + 0.56 * tr)
            row = []
            for i in range(na):
                t_i = i / (na - 1)
                ang = math.radians(8.0 + 164.0 * t_i)
                x = rr * math.cos(ang)
                z = sgn * rr * math.sin(ang)
                y = -r_world * (0.20 + 0.22 * math.sin(ang)) * (1.0 - tr * 0.4)
                row.append(bm_a.verts.new((x, y, z)))
            ag.append(row)
        for j in range(nr - 1):
            for i in range(na - 1):
                f = bm_a.faces.new((ag[j][i], ag[j + 1][i], ag[j + 1][i + 1], ag[j][i + 1]))
                f.smooth = True
        am = bpy.data.meshes.new(f"BH_LensedArc_{side}_Mesh")
        bm_a.to_mesh(am)
        bm_a.free()
        ao_obj = bpy.data.objects.new(f"BlackHole_LensedArc_{side}", am)
        bpy.context.collection.objects.link(ao_obj)
        ao_obj.data.materials.append(mat_disk)
        ao_obj.parent = root

    print(f"已创建真实 3D 卡冈图雅黑洞实体: center={tuple(round(v,2) for v in center_bl)}, r_world={r_world:.2f}m, tilt={math.degrees(tilt_rad):.1f}°")
    return root, center_bl, r_world


def main():
    args = parse_args()
    moge_dir = Path(args.moge_dir)
    renders_dir = Path(args.renders_dir)
    renders_dir.mkdir(parents=True, exist_ok=True)
    out_blend = Path(args.out_blend)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    da3 = np.load(args.da3_npz)
    R_wc_all = da3["R_wc_all"] if "R_wc_all" in da3 else da3["R_wc_240"]
    cam_pos_all = da3["cam_pos_all"] if "cam_pos_all" in da3 else da3["cam_pos_240"]
    K_all = da3["K_all"] if "K_all" in da3 else da3["K_240"]
    orig_w, orig_h = da3["orig_wh"]
    n_total = len(R_wc_all)

    scene = bpy.context.scene
    setup_cycles_cuda(scene, n_total)

    world = bpy.data.worlds.new("Clay_World")
    scene.world = world
    nt = world.node_tree
    nt.nodes.clear()
    bg = nt.nodes.new("ShaderNodeBackground")
    w_col, w_str = WORLD_COLORS.get(args.theme, WORLD_COLORS["ice"])
    bg.inputs["Color"].default_value = w_col
    bg.inputs["Strength"].default_value = w_str
    w_out = nt.nodes.new("ShaderNodeOutputWorld")
    nt.links.new(bg.outputs["Background"], w_out.inputs["Surface"])

    # 灯光
    key_d = bpy.data.lights.new("Key_Light", type="SUN")
    key_d.energy = 2.8
    key_d.angle = math.radians(12.0)
    key_d.color = (1.0, 0.96, 0.90) if args.theme == "cosmic" else (0.95, 0.98, 1.0)
    key = bpy.data.objects.new("Key_Light", key_d)
    bpy.context.collection.objects.link(key)
    key.rotation_euler = (math.radians(48), math.radians(-18), math.radians(38))

    fill_d = bpy.data.lights.new("Fill_Light", type="SUN")
    fill_d.energy = 0.90
    fill_d.angle = math.radians(35.0)
    fill_d.color = (0.72, 0.85, 1.0)
    fill = bpy.data.objects.new("Fill_Light", fill_d)
    bpy.context.collection.objects.link(fill)
    fill.rotation_euler = (math.radians(62), math.radians(24), math.radians(-135))

    # 导入三层 3D 网格
    mat_wide = make_clay_wire_material("Mat_Wide", (0.76, 0.80, 0.84, 1.0), 0.75, (0.18, 0.30, 0.40, 1.0))
    mat_mid = make_clay_wire_material("Mat_Mid", (0.80, 0.83, 0.87, 1.0), 0.75, (0.12, 0.36, 0.48, 1.0))
    mat_close = make_clay_wire_material("Mat_Close", (0.84, 0.87, 0.90, 1.0), 0.70, (0.08, 0.42, 0.54, 1.0))

    objs = []
    wide_obj = None
    for fname, name, mat in [("mesh_wide.obj", "Scene_Wide_3D", mat_wide), ("mesh_mid.obj", "Scene_Mid_3D", mat_mid), ("mesh_close.obj", "Scene_Close_3D", mat_close)]:
        o = import_obj(moge_dir / fname, name)
        if o:
            o.data.materials.clear()
            o.data.materials.append(mat)
            objs.append(o)
            if name == "Scene_Wide_3D":
                wide_obj = o
            print(f"已导入 {name}: 顶点数={len(o.data.vertices)}, 面数={len(o.data.polygons)}")

    # 相机与轨迹
    cam_data = bpy.data.cameras.new("Cam_Main")
    cam_data.sensor_fit = "HORIZONTAL"
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.05
    cam_data.clip_end = 1000.0
    cam_obj = bpy.data.objects.new("Cam_Main", cam_data)
    bpy.context.collection.objects.link(cam_obj)
    scene.camera = cam_obj

    path_pts_bl = []
    for i in range(n_total):
        R_bl = R_CV_TO_BL @ R_wc_all[i] @ DIAG_CV_CAM_TO_BL
        t_bl = R_CV_TO_BL @ cam_pos_all[i]
        path_pts_bl.append(t_bl)
        if i % 3 == 0 or i == n_total - 1:
            mat = Matrix.Identity(4)
            for r in range(3):
                for c in range(3):
                    mat[r][c] = float(R_bl[r, c])
                mat[r][3] = float(t_bl[r])
            cam_obj.matrix_world = mat
            cam_obj.keyframe_insert(data_path="location", frame=i + 1)
            cam_obj.keyframe_insert(data_path="rotation_euler", frame=i + 1)
            cam_data.lens = max(14.0, min(85.0, float(K_all[i, 0, 0] / orig_w * 36.0)))
            cam_data.keyframe_insert(data_path="lens", frame=i + 1)

    path_arr = np.asarray(path_pts_bl, dtype=np.float64)
    travel = float(np.linalg.norm(path_arr[-1] - path_arr[0]))
    r_ball = max(0.18, min(0.65, travel * 0.02))

    curve_data = bpy.data.curves.new("Cam_Path_Curve", type="CURVE")
    curve_data.dimensions = "3D"
    curve_data.bevel_depth = r_ball * 0.30
    curve_data.bevel_resolution = 4
    spline = curve_data.splines.new("POLY")
    spline.points.add(len(path_pts_bl) - 1)
    for i, pt in enumerate(path_pts_bl):
        spline.points[i].co = (float(pt[0]), float(pt[1]), float(pt[2]), 1.0)
    path_obj = bpy.data.objects.new("Cam_Path_Visual", curve_data)
    bpy.context.collection.objects.link(path_obj)
    path_obj.data.materials.append(make_emissive_mat("Mat_CamPath", (0.18, 0.88, 1.0), 4.0))

    marker_objs = [path_obj]
    for label, idx, col in [("CamMark_Start", 0, (0.2, 1.0, 0.4)), ("CamMark_Mid", n_total // 2, (1.0, 0.78, 0.15)), ("CamMark_End", n_total - 1, (1.0, 0.25, 0.25))]:
        pt = path_pts_bl[idx]
        bpy.ops.mesh.primitive_uv_sphere_add(radius=r_ball, location=(float(pt[0]), float(pt[1]), float(pt[2])))
        sp = bpy.context.active_object
        sp.name = label
        sp.data.materials.append(make_emissive_mat(f"Mat_{label}", col, 3.2))
        marker_objs.append(sp)

    # 包围盒核心中心（不用带步长切片！）
    if wide_obj is not None:
        nv = len(wide_obj.data.vertices)
        step = max(1, nv // 2000)
        verts_sample = np.array([wide_obj.matrix_world @ wide_obj.data.vertices[k].co for k in range(0, nv, step)])
        lo = np.percentile(verts_sample, 12, axis=0)
        hi = np.percentile(verts_sample, 88, axis=0)
        center = Vector(((lo[0] + hi[0]) * 0.5, (lo[1] + hi[1]) * 0.5, (lo[2] + hi[2]) * 0.5))
        span_c = float(min(max(hi[0] - lo[0], hi[1] - lo[1], travel * 1.6, 18.0), 70.0))
    else:
        center = Vector((0, 12, 0))
        span_c = 28.0

    proof_frame = min(int(n_total * 0.90) + 1, n_total)

    # cosmic 主题且有 bh_track.npz 时，在空间站远后方真实建出 3D 卡冈图雅黑洞！
    bh_track_path = Path(args.moge_dir).parent / "bh_track.npz"
    bh_info = None
    if args.theme == "cosmic" and bh_track_path.exists():
        # 放在空间站远后方（保持同样视张角，主视角与空间站留出干净宇宙呼吸间距）
        dist_bg = max(span_c * 1.35, 58.0)
        bh_info = build_blender_blackhole_3d(scene, cam_obj, Path(args.da3_npz), bh_track_path, proof_frame - 1, dist_bg=dist_bg)

    # 渲染主相机视角（隐藏轨迹球与近/中切片）
    tmp_cam = renders_dir / "_proof_cam.png"
    tmp_ovr = renders_dir / "_proof_overview.png"
    for m in marker_objs:
        m.hide_render = True
    for o in objs:
        if o.name in ("Scene_Mid_3D", "Scene_Close_3D"):
            o.hide_render = True

    scene.camera = cam_obj
    scene.frame_set(proof_frame)
    scene.render.filepath = str(tmp_cam)
    bpy.ops.render.render(write_still=True)

    # 渲染离轴俯瞰视角（展示全部 3 层 3D 网格 + 3D 黑洞 + 相机轨迹）
    for o in objs:
        o.hide_render = False
    for m in marker_objs:
        m.hide_render = False

    ovr_data = bpy.data.cameras.new("Cam_Overview_Proof")
    ovr_data.lens = 24.0
    ovr_data.clip_end = 1000.0
    ovr_obj = bpy.data.objects.new("Cam_Overview_Proof", ovr_data)
    bpy.context.collection.objects.link(ovr_obj)

    cam_start = Vector(path_pts_bl[0])
    cam_end = Vector(path_pts_bl[-1])
    if bh_info is not None:
        _, bh_center, bh_r = bh_info
        target = center * 0.45 + bh_center * 0.35 + cam_end * 0.20
        ovr_pos = cam_end + Vector((-max(span_c * 0.9, bh_r * 4.5), -max(span_c * 0.85, bh_r * 3.8), max(span_c * 0.65, bh_r * 2.8)))
    else:
        target = center * 0.50 + cam_start * 0.30 + cam_end * 0.20
        ovr_pos = cam_end + Vector((-span_c * 0.85, -span_c * 0.72, span_c * 0.62))
    ovr_obj.location = ovr_pos
    ovr_obj.rotation_euler = (target - ovr_pos).to_track_quat("-Z", "Y").to_euler()

    scene.camera = ovr_obj
    scene.render.filepath = str(tmp_ovr)
    bpy.ops.render.render(write_still=True)

    for m in marker_objs:
        m.hide_render = True
    scene.camera = cam_obj
    bpy.data.objects.remove(ovr_obj, do_unlink=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out_blend))
    print(f"BLENDER_SCENE_DONE: {out_blend}")


if __name__ == "__main__":
    main()
