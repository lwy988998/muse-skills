# -*- coding: utf-8 -*-
"""
通用脚本：使用 ByteDance-Seed/Depth-Anything-3 联合解算任意视频关键帧的 3D 相机外参/内参，
并用 Slerp + CubicSpline + Savitzky-Golay 平滑插值出全部 N 帧相机位姿与代表性深度尺度曲线。
"""
import os
import json
import time
import argparse
import numpy as np
from pathlib import Path
from PIL import Image
from scipy.spatial.transform import Rotation, Slerp
from scipy.interpolate import CubicSpline
from scipy.signal import savgol_filter


def pick_keyframes(n_total: int, max_kf: int = 25):
    if n_total <= max_kf:
        return list(range(n_total))
    idxs = np.linspace(0, n_total - 1, max_kf).round().astype(int).tolist()
    idxs = sorted(set(idxs))
    if idxs[0] != 0:
        idxs.insert(0, 0)
    if idxs[-1] != n_total - 1:
        idxs.append(n_total - 1)
    return idxs


def main():
    parser = argparse.ArgumentParser(description="用 Depth-Anything-3 解算全程平滑 3D 相机轨迹")
    parser.add_argument("--frames-dir", required=True, help="原视频帧 PNG 目录")
    parser.add_argument("--out-dir", required=True, help="相机位姿输出目录")
    parser.add_argument("--model", default="depth-anything/da3-base")
    parser.add_argument("--res", type=int, default=504)
    parser.add_argument("--max-kf", type=int, default=25)
    parser.add_argument("--ref-dist", type=float, default=5.0, help="中位帧归一化目标距离（米）")
    args = parser.parse_args()

    # 若需自定义模型缓存位置，请在运行前设置环境变量 HF_HOME
    import torch
    from depth_anything_3.api import DepthAnything3

    t0 = time.time()
    frames_dir = Path(args.frames_dir)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    frame_files = sorted(frames_dir.glob("frame_*.png"))
    if not frame_files:
        frame_files = sorted(frames_dir.glob("*.png"))
    n_total = len(frame_files)
    assert n_total >= 4, f"可用帧太少: {n_total}"

    kf_indices = pick_keyframes(n_total, args.max_kf)
    kf_images = [Image.open(frame_files[i]).convert("RGB") for i in kf_indices]
    orig_w, orig_h = kf_images[0].size
    print(f"总帧数={n_total}, 关键帧={len(kf_indices)}, 原图={orig_w}x{orig_h}")

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"加载 DA3 模型: {args.model} -> {device}, process_res={args.res}")
    model = DepthAnything3.from_pretrained(args.model).to(device=device)
    model.eval()

    process_res = args.res
    try:
        with torch.inference_mode():
            pred = model.inference(kf_images, process_res=process_res)
    except torch.cuda.OutOfMemoryError:
        print("显存不足，自动降为 16 关键帧 + process_res=392 重试...")
        torch.cuda.empty_cache()
        kf_indices = pick_keyframes(n_total, min(16, n_total))
        kf_images = [Image.open(frame_files[i]).convert("RGB") for i in kf_indices]
        process_res = 392
        with torch.inference_mode():
            pred = model.inference(kf_images, process_res=process_res)

    depths = np.asarray(pred.depth, dtype=np.float32)
    confs = np.asarray(pred.conf, dtype=np.float32) if pred.conf is not None else np.ones_like(depths)
    exts = np.asarray(pred.extrinsics, dtype=np.float64)
    ints = np.asarray(pred.intrinsics, dtype=np.float64)

    k_cnt, h_d, w_d = depths.shape
    R_cw_kf = exts[:, :3, :3].copy()
    t_cw_kf = exts[:, :3, 3].copy()
    for i in range(k_cnt):
        u, _, vt = np.linalg.svd(R_cw_kf[i])
        R = u @ vt
        if np.linalg.det(R) < 0:
            u[:, -1] *= -1
            R = u @ vt
        R_cw_kf[i] = R

    sx = orig_w / float(w_d)
    sy = orig_h / float(h_d)
    fx_kf = ints[:, 0, 0] * sx
    fy_kf = ints[:, 1, 1] * sy
    cx_kf = ints[:, 0, 2] * sx
    cy_kf = ints[:, 1, 2] * sy

    cam_pos_kf = np.array([-R_cw_kf[i].T @ t_cw_kf[i] for i in range(k_cnt)], dtype=np.float64)
    cam_rot_wc_kf = np.array([R_cw_kf[i].T for i in range(k_cnt)], dtype=np.float64)

    med_depth_kf = np.zeros(k_cnt, dtype=np.float64)
    for i in range(k_cnt):
        d = depths[i]
        c = confs[i]
        valid = np.isfinite(d) & (d > 1e-4)
        if valid.sum() > 100:
            c_thr = np.percentile(c[valid], 25)
            good = valid & (c >= c_thr)
            med_depth_kf[i] = float(np.median(d[good])) if good.sum() > 50 else float(np.median(d[valid]))
        else:
            med_depth_kf[i] = 1.0

    kf_t = np.asarray(kf_indices, dtype=np.float64)
    all_t = np.arange(n_total, dtype=np.float64)

    R_wc_all = Slerp(kf_t, Rotation.from_matrix(cam_rot_wc_kf))(all_t).as_matrix()
    cam_pos_all = np.stack([CubicSpline(kf_t, cam_pos_kf[:, j])(all_t) for j in range(3)], axis=-1)
    fx_all = CubicSpline(kf_t, fx_kf)(all_t)
    fy_all = CubicSpline(kf_t, fy_kf)(all_t)
    cx_all = CubicSpline(kf_t, cx_kf)(all_t)
    cy_all = CubicSpline(kf_t, cy_kf)(all_t)

    def safe_savgol(arr, win):
        w = min(win, len(arr) if len(arr) % 2 == 1 else len(arr) - 1)
        if w >= 5:
            return savgol_filter(arr, window_length=w, polyorder=2)
        return arr

    for j in range(3):
        cam_pos_all[:, j] = safe_savgol(cam_pos_all[:, j], 11)
    fx_all = safe_savgol(fx_all, 15)
    fy_all = safe_savgol(fy_all, 15)

    R_cw_all = np.transpose(R_wc_all, (0, 2, 1))
    t_cw_all = -np.einsum("nij,nj->ni", R_cw_all, cam_pos_all)

    K_all = np.zeros((n_total, 3, 3), dtype=np.float64)
    K_all[:, 0, 0] = fx_all
    K_all[:, 1, 1] = fy_all
    K_all[:, 0, 2] = cx_all
    K_all[:, 1, 2] = cy_all
    K_all[:, 2, 2] = 1.0

    scene_scale_raw = CubicSpline(kf_t, med_depth_kf)(all_t)
    scene_scale_all = np.maximum(safe_savgol(scene_scale_raw, 19), 1e-3)
    mid_idx = n_total // 2
    norm_factor = args.ref_dist / max(float(scene_scale_all[mid_idx]), 1e-4)
    cam_pos_m = cam_pos_all * norm_factor
    t_cw_m = t_cw_all * norm_factor
    scene_scale_m = scene_scale_all * norm_factor

    out_path = out_dir / "cam_poses.npz"
    np.savez_compressed(
        out_path,
        n_total=np.asarray(n_total, dtype=np.int32),
        kf_indices=np.asarray(kf_indices, dtype=np.int32),
        orig_wh=np.asarray([orig_w, orig_h], dtype=np.int32),
        R_cw_all=R_cw_all,
        t_cw_all=t_cw_m,
        R_wc_all=R_wc_all,
        cam_pos_all=cam_pos_m,
        K_all=K_all,
        scene_scale_all=scene_scale_m,
        da3_norm_factor=np.asarray(norm_factor, dtype=np.float64),
        depths_kf=depths.astype(np.float16),
    )

    fov0 = np.degrees(2 * np.arctan(orig_w / (2 * fx_all[0])))
    fovm = np.degrees(2 * np.arctan(orig_w / (2 * fx_all[mid_idx])))
    fove = np.degrees(2 * np.arctan(orig_w / (2 * fx_all[-1])))
    summary = {
        "model": args.model,
        "process_res": process_res,
        "n_total": int(n_total),
        "num_keyframes": int(k_cnt),
        "cam_pos_start": cam_pos_m[0].round(3).tolist(),
        "cam_pos_mid": cam_pos_m[mid_idx].round(3).tolist(),
        "cam_pos_end": cam_pos_m[-1].round(3).tolist(),
        "total_travel_m": round(float(np.linalg.norm(cam_pos_m[-1] - cam_pos_m[0])), 3),
        "scene_scale_start_mid_end": [
            round(float(scene_scale_m[0]), 3),
            round(float(scene_scale_m[mid_idx]), 3),
            round(float(scene_scale_m[-1]), 3),
        ],
        "fov_x_deg_start_mid_end": [round(float(fov0), 1), round(float(fovm), 1), round(float(fove), 1)],
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print("DA3_SUMMARY:", json.dumps(summary, ensure_ascii=False))
    print(f"已保存: {out_path}，耗时 {time.time()-t0:.1f}s")


if __name__ == "__main__":
    main()
