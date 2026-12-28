# -*- coding: utf-8 -*-
"""
通用脚本：使用 microsoft/MoGe (MoGe-2) 逐帧重建任意视频全部帧的深度、三维法线与有效掩膜。
支持断点续跑、--bench 测速，以及 --export-meshes 自动导出近/中/远三组断层裁剪 3D OBJ 网格。
"""
import os
import json
import time
import argparse
import numpy as np
from pathlib import Path
from PIL import Image

R_CV_TO_BL = np.array([
    [1.0,  0.0,  0.0],
    [0.0,  0.0,  1.0],
    [0.0, -1.0,  0.0],
], dtype=np.float64)


def clean_cosmic_mask_for_obj(mask: np.ndarray, depth: np.ndarray) -> np.ndarray:
    """剔除深空黑洞碎环，只保留干净的前景空间站与宇航员 3D 网格（Blender 里单独建真 3D 黑洞实体）。"""
    import cv2

    H, W = mask.shape
    raw_bin = (mask & np.isfinite(depth) & (depth > 1e-4)).astype(np.uint8)
    if raw_bin.sum() < 100:
        return mask
    right_zone = raw_bin[:, int(W * 0.55):] > 0
    if right_zone.sum() > 200:
        d_anchor = float(np.percentile(depth[:, int(W * 0.55):][right_zone], 55))
    else:
        d_anchor = float(np.percentile(depth[raw_bin > 0], 35))
    d_fg = ((raw_bin > 0) & (depth <= d_anchor * 1.98)).astype(np.uint8)
    k_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    d_fg_c = cv2.morphologyEx(d_fg, cv2.MORPH_CLOSE, k_close)
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(d_fg_c, connectivity=8)
    if num_labels <= 1:
        return d_fg > 0
    areas = stats[1:, cv2.CC_STAT_AREA]
    main_lbl = 1 + int(np.argmax(areas))
    main_area = int(areas.max())
    mx = stats[main_lbl, cv2.CC_STAT_LEFT]
    keep = np.zeros_like(raw_bin)
    for lbl in range(1, num_labels):
        area = int(stats[lbl, cv2.CC_STAT_AREA])
        x1 = int(stats[lbl, cv2.CC_STAT_LEFT]) + int(stats[lbl, cv2.CC_STAT_WIDTH])
        if lbl == main_lbl or (area >= max(2500, int(main_area * 0.12)) and x1 >= mx - int(W * 0.08)):
            keep[labels == lbl] = 1
    k_dil = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    return (cv2.dilate(keep & raw_bin, k_dil, iterations=1) & d_fg) > 0


def export_obj_from_moge(
    out_obj: Path,
    img_rgb: np.ndarray,
    depth: np.ndarray,
    mask: np.ndarray,
    intrinsics_norm: np.ndarray,
    R_wc: np.ndarray,
    cam_pos: np.ndarray,
    target_scale: float,
    grid_w: int = 384,
    grid_h: int = 216,
    max_depth_ratio: float = 1.09,
):
    import cv2

    d_small = cv2.resize(depth.astype(np.float32), (grid_w, grid_h), interpolation=cv2.INTER_LINEAR)
    m_small = cv2.resize(mask.astype(np.float32), (grid_w, grid_h), interpolation=cv2.INTER_LINEAR) > 0.5
    valid = m_small & np.isfinite(d_small) & (d_small > 1e-4)

    if valid.sum() > 100:
        med = float(np.median(d_small[valid]))
        scale = target_scale / max(med, 1e-5)
    else:
        scale = 1.0
    d_scaled = np.where(valid, d_small * scale, 0.0)

    fx = float(intrinsics_norm[0, 0]) * grid_w
    fy = float(intrinsics_norm[1, 1]) * grid_h
    cx = float(intrinsics_norm[0, 2]) * grid_w
    cy = float(intrinsics_norm[1, 2]) * grid_h

    u, v = np.meshgrid(np.arange(grid_w, dtype=np.float64) + 0.5, np.arange(grid_h, dtype=np.float64) + 0.5)
    pts_c = np.stack([
        (u - cx) / max(fx, 1e-5) * d_scaled,
        (v - cy) / max(fy, 1e-5) * d_scaled,
        d_scaled,
    ], axis=-1)

    pts_w_cv = np.einsum("ij,hwj->hwi", R_wc, pts_c) + cam_pos[None, None, :]
    pts_w_bl = np.einsum("ij,hwj->hwi", R_CV_TO_BL, pts_w_cv)

    uu = u / grid_w
    vv = 1.0 - v / grid_h

    v00, v10, v01, v11 = valid[:-1, :-1], valid[:-1, 1:], valid[1:, :-1], valid[1:, 1:]
    z00, z10, z01, z11 = d_scaled[:-1, :-1], d_scaled[:-1, 1:], d_scaled[1:, :-1], d_scaled[1:, 1:]
    idx_grid = np.arange(grid_h * grid_w, dtype=np.int32).reshape(grid_h, grid_w)

    def ok_tris(ma, mb, mc, za, zb, zc):
        zmin = np.minimum(np.minimum(za, zb), zc)
        zmax = np.maximum(np.maximum(za, zb), zc)
        return ma & mb & mc & (zmin > 1e-4) & ((zmax / np.maximum(zmin, 1e-6)) <= max_depth_ratio)

    t1 = ok_tris(v00, v10, v01, z00, z10, z01)
    t2 = ok_tris(v10, v11, v01, z10, z11, z01)
    f1 = np.stack([idx_grid[:-1, :-1][t1], idx_grid[1:, :-1][t1], idx_grid[:-1, 1:][t1]], axis=-1)
    f2 = np.stack([idx_grid[:-1, 1:][t2], idx_grid[1:, :-1][t2], idx_grid[1:, 1:][t2]], axis=-1)
    faces = np.concatenate([f1, f2], axis=0)

    used_mask = np.zeros(grid_h * grid_w, dtype=bool)
    if len(faces) > 0:
        used_mask[faces.ravel()] = True
    remap = np.full(grid_h * grid_w, -1, dtype=np.int32)
    used_ids = np.nonzero(used_mask)[0]
    remap[used_ids] = np.arange(len(used_ids), dtype=np.int32) + 1

    verts_flat = pts_w_bl.reshape(-1, 3)[used_ids]
    uv_flat = np.stack([uu.ravel(), vv.ravel()], axis=-1)[used_ids]
    faces_remap = remap[faces]

    with open(out_obj, "w", encoding="utf-8") as f:
        f.write("# MoGe-2 reconstructed mesh -> Blender world\n")
        for vx, vy, vz in verts_flat:
            f.write(f"v {vx:.5f} {vy:.5f} {vz:.5f}\n")
        for tu, tv in uv_flat:
            f.write(f"vt {tu:.5f} {tv:.5f}\n")
        for a, b, c in faces_remap:
            f.write(f"f {a}/{a} {b}/{b} {c}/{c}\n")

    Image.fromarray(img_rgb).save(out_obj.with_suffix(".png"))
    return int(len(verts_flat)), int(len(faces_remap))


def main():
    parser = argparse.ArgumentParser(description="用 MoGe-2 逐帧重建深度与法线并导出 3D 网格")
    parser.add_argument("--frames-dir", required=True)
    parser.add_argument("--da3-npz", default="")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--model", default="microsoft/moge-2-vitl-normal")
    parser.add_argument("--infer-w", type=int, default=960)
    parser.add_argument("--infer-h", type=int, default=540)
    parser.add_argument("--res-level", type=int, default=9)
    parser.add_argument("--bench", action="store_true")
    parser.add_argument("--export-meshes", action="store_true")
    parser.add_argument("--export-meshes-only", action="store_true")
    parser.add_argument("--clean-cosmic", action="store_true", help="导出OBJ时清理远景黑洞碎环，仅保留前景主体")
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--end", type=int, default=-1)
    args = parser.parse_args()

    # 若需自定义模型缓存位置，请在运行前设置环境变量 HF_HOME
    import torch
    from moge.model.v2 import MoGeModel

    frames_dir = Path(args.frames_dir)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    frame_files = sorted(frames_dir.glob("frame_*.png"))
    if not frame_files:
        frame_files = sorted(frames_dir.glob("*.png"))
    n_total = len(frame_files)
    end_idx = n_total if args.end < 0 else min(args.end, n_total)

    if not args.export_meshes_only:
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        print(f"加载 MoGe-2: {args.model} -> {device}")
        t_load = time.time()
        model = MoGeModel.from_pretrained(args.model).to(device).eval()
        print(f"加载完成 ({time.time()-t_load:.1f}s)")

        if args.bench:
            picks = [min(int(n_total * 0.15), n_total - 1), min(int(n_total * 0.90), n_total - 1)]
            dts = []
            for idx in picks:
                im = Image.open(frame_files[idx]).convert("RGB").resize((args.infer_w, args.infer_h), Image.BILINEAR)
                ten = torch.from_numpy(np.asarray(im, dtype=np.float32) / 255.0).permute(2, 0, 1).to(device)
                torch.cuda.reset_peak_memory_stats()
                torch.cuda.synchronize()
                t1 = time.time()
                out = model.infer(ten, resolution_level=args.res_level, use_fp16=True)
                torch.cuda.synchronize()
                dt = time.time() - t1
                dts.append(dt)
                peak = torch.cuda.max_memory_allocated() / (1024 * 1024)
                print(f"[BENCH f{idx+1:04d}] dt={dt:.3f}s peak={peak:.0f}MB mask={float(out['mask'].float().mean()):.3f}")
            print(f"BENCH_DONE avg={np.mean(dts):.3f}s est_{n_total}={np.mean(dts)*n_total:.1f}s")
            return

        t_start = time.time()
        done = 0
        for idx in range(args.start, end_idx):
            out_npz = out_dir / f"f_{idx+1:04d}.npz"
            if out_npz.exists():
                continue
            im = Image.open(frame_files[idx]).convert("RGB").resize((args.infer_w, args.infer_h), Image.BILINEAR)
            ten = torch.from_numpy(np.asarray(im, dtype=np.float32) / 255.0).permute(2, 0, 1).to(device)
            out = model.infer(ten, resolution_level=args.res_level, use_fp16=True)

            depth = out["depth"].detach().cpu().numpy().astype(np.float32)
            mask = out["mask"].detach().cpu().numpy().astype(bool)
            depth_safe = np.clip(np.where(mask & np.isfinite(depth), depth, 0.0), 0.0, 60000.0).astype(np.float16)
            normal = out["normal"].detach().cpu().numpy().astype(np.float16) if out.get("normal") is not None else np.zeros((*depth.shape, 3), dtype=np.float16)
            intr = out["intrinsics"].detach().cpu().numpy().astype(np.float32)
            np.savez_compressed(out_npz, depth=depth_safe, normal=normal, mask=mask, intrinsics=intr)
            done += 1
            if done % 20 == 0 or idx == end_idx - 1:
                dt = time.time() - t_start
                print(f"MoGe-2 进度: {idx+1}/{end_idx} (新跑 {done} 帧, 均速 {dt/max(done,1):.2f}s/帧)", flush=True)

        (out_dir / "meta.json").write_text(
            json.dumps({"model": args.model, "infer_wh": [args.infer_w, args.infer_h], "res_level": args.res_level, "n_total": n_total}, indent=2),
            encoding="utf-8",
        )

    if (args.export_meshes or args.export_meshes_only) and args.da3_npz and Path(args.da3_npz).exists():
        da3 = np.load(args.da3_npz)
        R_wc_all = da3["R_wc_all"] if "R_wc_all" in da3 else da3["R_wc_240"]
        cam_pos_all = da3["cam_pos_all"] if "cam_pos_all" in da3 else da3["cam_pos_240"]
        scale_all = da3["scene_scale_all"] if "scene_scale_all" in da3 else da3["scene_scale_240"]

        targets = [
            ("mesh_close.obj", min(int(n_total * 0.15), n_total - 1), 384, 216, 1.09),
            ("mesh_mid.obj",   min(int(n_total * 0.50), n_total - 1), 384, 216, 1.09),
            ("mesh_wide.obj",  min(int(n_total * 0.90), n_total - 1), 480, 270, 1.11),
        ]
        for fname, idx, gw, gh, ratio in targets:
            npz_path = out_dir / f"f_{idx+1:04d}.npz"
            if not npz_path.exists():
                continue
            d = np.load(npz_path)
            img_rgb = np.asarray(Image.open(frame_files[idx]).convert("RGB"))
            m_use = d["mask"].astype(bool)
            d_use = d["depth"].astype(np.float32)
            if args.clean_cosmic:
                m_use = clean_cosmic_mask_for_obj(m_use, d_use)
            nv, nf = export_obj_from_moge(
                out_dir / fname, img_rgb,
                d_use, m_use, d["intrinsics"].astype(np.float64),
                R_wc_all[idx], cam_pos_all[idx], float(scale_all[idx]),
                grid_w=gw, grid_h=gh, max_depth_ratio=ratio,
            )
            print(f"导出 3D 网格 {fname} (第{idx+1}帧): 顶点={nv}, 三角面={nf}")
    print("MOGE_STAGE_DONE")


if __name__ == "__main__":
    main()
