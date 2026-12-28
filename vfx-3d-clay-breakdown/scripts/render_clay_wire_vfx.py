# -*- coding: utf-8 -*-
"""
通用脚本：纯 3D 灰白素模（Sculpt Clay MatCap）+ 世界坐标锁定三维线框 + 主题化斜向扫光转场合成器。
支持主题: ice（极寒冰蓝）/ cosmic（星际穿越鎏金+深空视口）/ warm（暖调胶片）
自动提速：纯原片实拍段直接拷贝原帧到 comp_frames，仅在 960x540 上算对比用 wire_frames！
"""
import os
import math
import shutil
import argparse
import numpy as np
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

THEMES = {
    "ice": {
        "clay_tint": (0.968, 0.990, 1.020),
        "sky_top": (0.42, 0.46, 0.52),
        "sky_bot": (0.72, 0.76, 0.81),
        "fog_val": 0.73,
        "spec_gain": 0.16,
        "spec_pow": 30.0,
        "wire_lit": (0.82, 0.94, 1.00),
        "wire_edge": (0.52, 0.89, 1.00),
        "wire_dark": (0.14, 0.24, 0.30),
        "wipe_in_glow": (0.48, 0.92, 1.00),
        "wipe_hot": (0.48, 0.91, 1.00),
        "wipe_core": (0.92, 0.98, 1.00),
        "wipe_halo": (0.34, 0.84, 1.00),
        "mask_lum_floor": 0.0,
    },
    "cosmic": {
        "clay_tint": (0.965, 0.985, 1.025),
        "sky_top": (0.055, 0.070, 0.100),
        "sky_bot": (0.145, 0.175, 0.230),
        "fog_val": 0.24,
        "spec_gain": 0.25,
        "spec_pow": 24.0,
        "wire_lit": (0.78, 0.92, 1.00),
        "wire_edge": (1.00, 0.84, 0.54),
        "wire_dark": (0.10, 0.18, 0.26),
        "wipe_in_glow": (0.54, 0.88, 1.00),
        "wipe_hot": (1.00, 0.80, 0.38),
        "wipe_core": (1.00, 0.96, 0.86),
        "wipe_halo": (0.96, 0.66, 0.24),
        "isolate_fg_subject": True,
    },
    "warm": {
        "clay_tint": (1.015, 0.992, 0.960),
        "sky_top": (0.44, 0.43, 0.45),
        "sky_bot": (0.76, 0.74, 0.72),
        "fog_val": 0.72,
        "spec_gain": 0.15,
        "spec_pow": 28.0,
        "wire_lit": (1.00, 0.92, 0.78),
        "wire_edge": (1.00, 0.78, 0.46),
        "wire_dark": (0.28, 0.22, 0.16),
        "wipe_in_glow": (1.00, 0.86, 0.56),
        "wipe_hot": (1.00, 0.78, 0.40),
        "wipe_core": (1.00, 0.97, 0.90),
        "wipe_halo": (0.98, 0.72, 0.32),
        "mask_lum_floor": 0.0,
    },
}


def save_rgb_png(arr_u8: np.ndarray, path: Path):
    Image.fromarray(arr_u8).save(path, compress_level=3)


def load_rgb_u8(path: Path) -> np.ndarray:
    return np.asarray(Image.open(path).convert("RGB"), dtype=np.uint8)


def normalize_vec(v: np.ndarray, eps: float = 1e-6) -> np.ndarray:
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), eps)


def smoothstep(edge0, edge1, x):
    t = np.clip((x - edge0) / max(edge1 - edge0, 1e-6), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def ensure_normal_toward_camera(normal: np.ndarray, mask: np.ndarray) -> np.ndarray:
    out = normal.copy()
    valid = mask & (np.linalg.norm(out, axis=-1) > 0.1)
    if valid.sum() > 50 and float(np.median(out[..., 2][valid])) > 0:
        out[..., 2] = -out[..., 2]
    res = np.empty_like(out)
    res[..., 0] = out[..., 0]
    res[..., 1] = -out[..., 1]
    res[..., 2] = -out[..., 2]
    return normalize_vec(res)


def warp_with_flow(img: np.ndarray, flow: np.ndarray) -> np.ndarray:
    import cv2
    H, W = flow.shape[:2]
    gx, gy = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32))
    return cv2.remap(img, gx + flow[..., 0], gy + flow[..., 1], interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def load_moge_frame(moge_dir: Path, idx: int):
    d = np.load(moge_dir / f"f_{idx+1:04d}.npz")
    return d["depth"].astype(np.float32), d["normal"].astype(np.float32), d["mask"].astype(bool), d["intrinsics"].astype(np.float64)


def temporal_fuse_frame(idx: int, frame_files: list, moge_dir: Path, gray_cache: dict, dis_flow, scale_all: np.ndarray):
    import cv2

    n_total = len(frame_files)
    d_cur, n_cur, m_cur, intr_cur = load_moge_frame(moge_dir, idx)
    H, W = d_cur.shape
    valid_c = m_cur & (d_cur > 1e-4)
    med_c = float(np.median(d_cur[valid_c])) if valid_c.sum() > 100 else 1.0
    d_cur_s = np.where(valid_c, d_cur * (float(scale_all[idx]) / max(med_c, 1e-5)), 0.0)
    n_cur_cam = ensure_normal_toward_camera(n_cur, m_cur)

    def get_gray(i):
        if i not in gray_cache:
            rgb = load_rgb_u8(frame_files[i])
            gray_cache[i] = cv2.resize(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), (W, H), interpolation=cv2.INTER_AREA)
        return gray_cache[i]

    g_cur = get_gray(idx)
    for k in list(gray_cache.keys()):
        if abs(k - idx) > 3:
            del gray_cache[k]

    n_acc = n_cur_cam * 0.62
    d_acc = d_cur_s * 0.62
    w_acc = np.full((H, W), 0.62, dtype=np.float32)

    for nb in (idx - 1, idx + 1):
        if 0 <= nb < n_total:
            d_nb, n_nb, m_nb, _ = load_moge_frame(moge_dir, nb)
            valid_n = m_nb & (d_nb > 1e-4)
            med_n = float(np.median(d_nb[valid_n])) if valid_n.sum() > 100 else 1.0
            d_nb_s = np.where(valid_n, d_nb * (float(scale_all[nb]) / max(med_n, 1e-5)), 0.0)
            n_nb_cam = ensure_normal_toward_camera(n_nb, m_nb)

            g_nb = get_gray(nb)
            flow = dis_flow.calc(g_cur, g_nb, None)
            photo_err = np.abs(g_cur.astype(np.float32) - warp_with_flow(g_nb.astype(np.float32), flow))
            n_nb_w = warp_with_flow(n_nb_cam, flow)
            d_nb_w = warp_with_flow(d_nb_s, flow)
            m_nb_w = warp_with_flow(valid_n.astype(np.float32), flow)

            rel_dz = np.abs(d_nb_w - d_cur_s) / np.maximum(d_cur_s, 1e-3)
            conf = np.exp(-photo_err / 18.0) * np.exp(-rel_dz / 0.08) * np.clip(m_nb_w, 0.0, 1.0)
            wt = 0.19 * conf * valid_c.astype(np.float32)
            n_acc += n_nb_w * wt[..., None]
            d_acc += d_nb_w * wt
            w_acc += wt

    n_fused = normalize_vec(n_acc / np.maximum(w_acc[..., None], 1e-5))
    d_fused = np.where(valid_c, d_acc / np.maximum(w_acc, 1e-5), d_cur_s)
    return d_fused, n_fused, m_cur.astype(np.float32), intr_cur


def compute_multiscale_ssao(log_depth: np.ndarray, valid_f: np.ndarray) -> np.ndarray:
    H, W = log_depth.shape
    dirs = [(1, 0), (-1, 0), (0, 1), (0, -1), (0.707, 0.707), (-0.707, 0.707), (0.707, -0.707), (-0.707, -0.707)]
    radii_weights = [
        (max(2, int(round(W * 0.0045))), 0.42, 0.018),
        (max(6, int(round(W * 0.016))),  0.35, 0.045),
        (max(14, int(round(W * 0.042))), 0.23, 0.105),
    ]
    ao = np.zeros((H, W), dtype=np.float32)
    for r, wt, scale_dz in radii_weights:
        acc = np.zeros((H, W), dtype=np.float32)
        for dx, dy in dirs:
            ox, oy = int(round(dx * r)), int(round(dy * r))
            shifted = np.pad(log_depth, ((abs(oy), abs(oy)), (abs(ox), abs(ox))), mode="edge")
            y0, x0 = abs(oy) - oy, abs(ox) - ox
            diff = log_depth - shifted[y0:y0 + H, x0:x0 + W]
            occ = np.clip((diff - 0.002) / scale_dz, 0.0, 1.0)
            occ *= (1.0 - np.clip((diff - scale_dz * 3.5) / (scale_dz * 2.5), 0.0, 1.0))
            acc += occ
        ao += (acc / len(dirs)) * wt
    return 1.0 - np.clip(ao * valid_f, 0.0, 1.0) * 0.78


def clean_cosmic_foreground_mask(mask_f: np.ndarray, depth_s: np.ndarray) -> np.ndarray:
    """
    剔除深空场景中被 MoGe-2 误检为前景的远景黑洞/星云碎片连通域，
    同时保留主前景（最大连通域 + 紧邻的高密度近景物体，如贴壁宇航员与空间站主体）。
    """
    import cv2

    H, W = mask_f.shape
    raw_bin = ((mask_f > 0.5) & (depth_s > 1e-4)).astype(np.uint8)
    if raw_bin.sum() < 100:
        return mask_f

    # 1. 先按深度剔除明显远于前景的发光黑洞/光环区域（取右侧主体区中近深度做锚点，抗左侧大面积黑洞干扰！）
    right_zone = raw_bin[:, int(W * 0.55):] > 0
    if right_zone.sum() > 200:
        d_anchor = float(np.percentile(depth_s[:, int(W * 0.55):][right_zone], 55))
    else:
        d_anchor = float(np.percentile(depth_s[raw_bin > 0], 35))
    d_fg = ((raw_bin > 0) & (depth_s <= d_anchor * 1.98)).astype(np.uint8)
    # 轻微闭运算连接系绳/栏杆等极细部位，避免把宇航员和空间站切断
    k_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    d_fg_c = cv2.morphologyEx(d_fg, cv2.MORPH_CLOSE, k_close)

    # 2. 连通域过滤：只保留最大前景主体（以及面积够大且位置接近主体的组件）
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(d_fg_c, connectivity=8)
    if num_labels <= 1:
        return raw_bin.astype(np.float32)

    areas = stats[1:, cv2.CC_STAT_AREA]
    main_lbl = 1 + int(np.argmax(areas))
    main_area = int(areas.max())
    keep = np.zeros_like(raw_bin)
    mx = stats[main_lbl, cv2.CC_STAT_LEFT]
    mw = stats[main_lbl, cv2.CC_STAT_WIDTH]

    for lbl in range(1, num_labels):
        area = int(stats[lbl, cv2.CC_STAT_AREA])
        x0 = int(stats[lbl, cv2.CC_STAT_LEFT])
        x1 = x0 + int(stats[lbl, cv2.CC_STAT_WIDTH])
        # 保留最大主体；以及面积>=主体的12%且靠近右侧主体区的组件（如刚松开的宇航员/部件）
        if lbl == main_lbl or (area >= max(2500, int(main_area * 0.12)) and x1 >= mx - int(W * 0.08)):
            keep[labels == lbl] = 1

    # 仅保留原始有效掩膜与连通主体交集，保持边缘锐利（宇航员、系绳、喷嘴不臃肿）
    final_bin = keep & raw_bin
    # 轻微膨胀 3px 再和 raw_bin 相交，保留紧贴边缘的栏杆和精细天线
    k_dil = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    near_main = cv2.dilate(final_bin, k_dil, iterations=1)
    # 同时去掉任何明显比前景远很多且靠近左上角黑洞区的像素
    out_m = (near_main & d_fg).astype(np.float32)
    return out_m


def render_clay_and_wire(depth_s, n_cam, mask_f, intr_norm, R_wc, cam_pos, scene_scale, theme_cfg, out_w=1920, out_h=1080):
    import cv2

    if theme_cfg.get("isolate_fg_subject"):
        mask_f = clean_cosmic_foreground_mask(mask_f, depth_s)

    valid = (mask_f > 0.5) & (depth_s > 1e-4)
    max_d = float(np.percentile(depth_s[valid], 98)) * 1.4 if valid.sum() > 100 else 50.0
    d_safe = np.where(valid, np.clip(depth_s, 1e-3, max_d), max_d)
    log_d = np.log(d_safe)

    ssao = cv2.GaussianBlur(compute_multiscale_ssao(log_d, valid.astype(np.float32)), (0, 0), 1.1)
    n_sm = normalize_vec(cv2.bilateralFilter(n_cam.astype(np.float32), d=5, sigmaColor=0.22, sigmaSpace=2.2))

    n_hi = normalize_vec(cv2.resize(n_sm, (out_w, out_h), interpolation=cv2.INTER_LINEAR))
    d_hi = cv2.resize(d_safe, (out_w, out_h), interpolation=cv2.INTER_LINEAR)
    ssao_hi = cv2.resize(ssao, (out_w, out_h), interpolation=cv2.INTER_LINEAR)
    valid_hi = np.clip(cv2.GaussianBlur(cv2.resize(mask_f.astype(np.float32), (out_w, out_h), interpolation=cv2.INTER_LINEAR), (0, 0), 1.2), 0.0, 1.0)

    L_key = normalize_vec(np.array([0.42, 0.58, 0.70], dtype=np.float32))
    L_fill = normalize_vec(np.array([-0.68, 0.18, 0.71], dtype=np.float32))
    L_rim = normalize_vec(np.array([-0.76, 0.44, 0.48], dtype=np.float32))
    H_key = normalize_vec(L_key + np.array([0.0, 0.0, 1.0], dtype=np.float32))

    ndotl_key = np.clip((n_hi * L_key).sum(axis=-1), 0.0, 1.0)
    wrap_key = np.clip((ndotl_key + 0.24) / 1.24, 0.0, 1.0) ** 1.18
    ndotl_fill = np.clip((n_hi * L_fill).sum(axis=-1), 0.0, 1.0)
    ndotl_rim = np.clip((n_hi * L_rim).sum(axis=-1), 0.0, 1.0)
    fresnel = np.power(1.0 - np.clip(n_hi[..., 2], 0.0, 1.0), 2.5)
    spec = np.power(np.clip((n_hi * H_key).sum(axis=-1), 0.0, 1.0), theme_cfg["spec_pow"])

    curv = cv2.Sobel(n_hi[..., 0], cv2.CV_32F, 1, 0, ksize=3) * 0.25 + cv2.Sobel(n_hi[..., 1], cv2.CV_32F, 0, 1, ksize=3) * 0.25
    ridge = np.clip(curv * 0.95, 0.0, 0.26)
    cavity_dark = np.clip(-curv * 1.10, 0.0, 0.30)

    log_d_hi = np.log(np.maximum(d_hi, 1e-3))
    d_med = float(np.median(d_hi[valid_hi > 0.5])) if (valid_hi > 0.5).sum() > 200 else max(scene_scale, 1.0)
    dist_fog = np.clip((d_hi / max(d_med, 1e-3) - 1.55) / 2.8, 0.0, 0.44)

    hemi = 0.20 + 0.10 * n_hi[..., 1]
    lum = (
        hemi * (0.42 + 0.58 * ssao_hi)
        + 0.66 * wrap_key * (0.24 + 0.76 * ssao_hi)
        + 0.14 * ndotl_fill * (0.42 + 0.58 * ssao_hi)
        + 0.26 * ndotl_rim * fresnel
        + theme_cfg["spec_gain"] * spec
        + ridge * 0.68
        - cavity_dark * 0.72
    )
    lum = 0.03 + 0.92 * np.power(np.clip(lum, 0.05, 0.97), 1.03)
    lum = lum * (1.0 - dist_fog) + theme_cfg["fog_val"] * dist_fog

    tint = np.array(theme_cfg["clay_tint"], dtype=np.float32)
    clay = lum[..., None] * tint[None, None, :]

    yy = np.linspace(0.0, 1.0, out_h, dtype=np.float32)[:, None]
    xx_n = np.linspace(-1.0, 1.0, out_w, dtype=np.float32)[None, :]
    vign = 1.0 - 0.12 * np.clip(xx_n * xx_n * 0.6 + (yy - 0.5) ** 2 * 0.9, 0.0, 1.0)
    sky_top = np.array(theme_cfg["sky_top"], dtype=np.float32)
    sky_bot = np.array(theme_cfg["sky_bot"], dtype=np.float32)
    sky_bg = (sky_top[None, None, :] * (1.0 - yy[..., None]) + sky_bot[None, None, :] * yy[..., None]) * vign[..., None]

    clay = clay * valid_hi[..., None] + sky_bg * (1.0 - valid_hi[..., None])
    clay_u8 = np.clip(clay * 255.0, 0, 255).astype(np.uint8)

    gx_d = cv2.Sobel(log_d_hi, cv2.CV_32F, 1, 0, ksize=3) * 0.25
    gy_d = cv2.Sobel(log_d_hi, cv2.CV_32F, 0, 1, ksize=3) * 0.25
    grad_d = np.sqrt(gx_d * gx_d + gy_d * gy_d)
    edge_d = smoothstep(0.024, 0.068, grad_d)

    gx_n = np.stack([cv2.Sobel(n_hi[..., c], cv2.CV_32F, 1, 0, ksize=3) * 0.25 for c in range(3)], axis=-1)
    gy_n = np.stack([cv2.Sobel(n_hi[..., c], cv2.CV_32F, 0, 1, ksize=3) * 0.25 for c in range(3)], axis=-1)
    edge_n = smoothstep(0.18, 0.46, np.sqrt((gx_n ** 2).sum(axis=-1) + (gy_n ** 2).sum(axis=-1)))
    edge_f = np.clip(np.maximum(edge_d * 0.88, edge_n * 0.50) * valid_hi, 0.0, 1.0)

    fx, fy = float(intr_norm[0, 0]) * out_w, float(intr_norm[1, 1]) * out_h
    cx, cy = float(intr_norm[0, 2]) * out_w, float(intr_norm[1, 2]) * out_h
    uu, vv = np.meshgrid(np.arange(out_w, dtype=np.float32) + 0.5, np.arange(out_h, dtype=np.float32) + 0.5)
    pts_c = np.stack([(uu - cx) / max(fx, 1e-5) * d_hi, (vv - cy) / max(fy, 1e-5) * d_hi, d_hi], axis=-1)

    R_wc_f, t_wc_f = R_wc.astype(np.float32), cam_pos.astype(np.float32)
    pts_w = np.einsum("ij,hwj->hwi", R_wc_f, pts_c) + t_wc_f[None, None, :]

    n_cv = np.stack([n_hi[..., 0], -n_hi[..., 1], -n_hi[..., 2]], axis=-1)
    w_tri = np.power(np.abs(np.einsum("ij,hwj->hwi", R_wc_f, n_cv)) + 1e-4, 4.0)
    w_tri /= np.maximum(w_tri.sum(axis=-1, keepdims=True), 1e-5)

    def world_grid(ca, cb, cell_sz, line_px):
        ua, ub = ca / cell_sz, cb / cell_sz
        fw_a = np.maximum(np.abs(np.gradient(ua, axis=1)) + np.abs(np.gradient(ua, axis=0)), 1e-5)
        fw_b = np.maximum(np.abs(np.gradient(ub, axis=1)) + np.abs(np.gradient(ub, axis=0)), 1e-5)
        quad = 1.0 - smoothstep(line_px * 0.45, line_px * 1.25, np.minimum(np.abs(np.mod(ua - 0.5, 1.0) - 0.5) / fw_a, np.abs(np.mod(ub - 0.5, 1.0) - 0.5) / fw_b))
        uc = ua + ub
        fw_c = np.maximum(np.abs(np.gradient(uc, axis=1)) + np.abs(np.gradient(uc, axis=0)), 1e-5)
        diag = (1.0 - smoothstep(line_px * 0.35, line_px * 1.05, np.abs(np.mod(uc - 0.5, 1.0) - 0.5) / fw_c)) * 0.36
        fade = 1.0 - smoothstep(0.18, 0.42, np.maximum(fw_a, fw_b))
        return np.maximum(quad, diag) * fade

    def triplanar(cell_sz, line_px):
        return (
            world_grid(pts_w[..., 1], pts_w[..., 2], cell_sz, line_px) * w_tri[..., 0]
            + world_grid(pts_w[..., 0], pts_w[..., 2], cell_sz, line_px) * w_tri[..., 1]
            + world_grid(pts_w[..., 0], pts_w[..., 1], cell_sz, line_px) * w_tri[..., 2]
        )

    cut_mask = 1.0 - smoothstep(0.055, 0.14, grad_d)
    grid_raw = np.clip(triplanar(1.55, 0.92) * 0.88 + triplanar(0.50, 0.84) * 0.72 + triplanar(0.17, 0.78) * 0.42, 0.0, 1.0)
    grid_raw *= cut_mask * valid_hi * (1.0 - dist_fog * 0.45)

    wire_alpha = np.clip(np.maximum(grid_raw * 0.56, edge_f * 0.68), 0.0, 1.0)
    col_grid = np.array(theme_cfg["wire_lit"], dtype=np.float32)
    col_edge = np.array(theme_cfg["wire_edge"], dtype=np.float32)
    e_mix = np.clip(edge_f * 0.95, 0.0, 1.0)[..., None]
    wire_rgb = col_grid[None, None, :] * (1.0 - e_mix) + col_edge[None, None, :] * e_mix
    return clay_u8, np.concatenate([wire_rgb, wire_alpha[..., None]], axis=-1), edge_f, valid_hi


def composite_blackhole_into_layers(clay_u8, wire_rgba, edge_f, fg_valid_hi, orig_u8, bh_params, theme_cfg):
    """将 3D 黑洞事件视界球 + 弯曲吸积盘雕塑白模 + 球面经纬/轨道线框合成在前景主体(宇航员/空间站)之后！"""
    import blackhole_3d as bh3d

    out_h, out_w = clay_u8.shape[:2]
    bh_clay, bh_alpha, bh_wire_rgba, bh_edge = bh3d.render_blackhole_clay_and_wire(
        orig_u8,
        float(bh_params["cx"]),
        float(bh_params["cy"]),
        float(bh_params["r_bh"]),
        float(bh_params["tilt"]),
        out_w, out_h, theme_cfg,
    )
    # 前景主体（宇航员与空间站）严格遮挡黑洞！
    bg_vis = np.clip(1.0 - fg_valid_hi, 0.0, 1.0)
    a_bh = bh_alpha * bg_vis

    clay_f = clay_u8.astype(np.float32) / 255.0
    clay_merged = clay_f * (1.0 - a_bh[..., None]) + bh_clay * a_bh[..., None]
    clay_out = np.clip(clay_merged * 255.0, 0, 255).astype(np.uint8)

    # 合并线框层：前景用前景 wire_rgba，背景黑洞用球面经纬 + 吸积盘轨道线框（绝不覆盖前景！）
    bh_wa = bh_wire_rgba[..., 3:4] * bg_vis[..., None]
    fg_wa = wire_rgba[..., 3:4]
    out_wa = np.clip(fg_wa + bh_wa * (1.0 - fg_wa), 0.0, 1.0)
    out_wrgb = wire_rgba[..., :3] * fg_wa + bh_wire_rgba[..., :3] * (bh_wa * (1.0 - fg_wa))
    out_wrgb = np.where(out_wa > 1e-4, out_wrgb / np.maximum(out_wa, 1e-4), wire_rgba[..., :3])
    wire_out = np.concatenate([np.clip(out_wrgb, 0.0, 1.0), out_wa], axis=-1)

    edge_out = np.clip(np.maximum(edge_f, bh_edge * bg_vis), 0.0, 1.0)
    return clay_out, wire_out, edge_out


def blend_clay_and_wire(clay_u8: np.ndarray, wire_rgba: np.ndarray, theme_cfg: dict, wire_strength: float = 1.0) -> np.ndarray:
    clay_f = clay_u8.astype(np.float32) / 255.0
    a = np.clip(wire_rgba[..., 3:4] * wire_strength, 0.0, 1.0)
    dark_wire = np.array(theme_cfg["wire_dark"], dtype=np.float32)
    lit_wire = wire_rgba[..., :3]
    lum_bg = (clay_f[..., 0] * 0.299 + clay_f[..., 1] * 0.587 + clay_f[..., 2] * 0.114)[..., None]
    t_light = smoothstep(0.32, 0.72, lum_bg)
    wire_col = lit_wire * (1.0 - t_light * 0.78) + dark_wire[None, None, :] * (t_light * 0.78)
    return np.clip((clay_f * (1.0 - a) + wire_col * a) * 255.0, 0, 255).astype(np.uint8)


def get_timeline_bounds(n_total: int):
    f1 = int(round(n_total * 0.175))  # 纯白模结束 (~1.75s)
    f2 = int(round(n_total * 0.250))  # 线框扫入结束 (~2.50s)
    f3 = int(round(n_total * 0.417))  # 素模+线框停留结束 (~4.17s)
    f4 = int(round(n_total * 0.563))  # 扫光转场结束 (~5.63s)
    return f1, f2, f3, f4


def apply_scan_wipe(idx, n_total, orig_u8, clay_u8, wire_rgba, edge_f, theme_cfg):
    import cv2

    f1, f2, f3, f4 = get_timeline_bounds(n_total)
    if idx <= f1:
        return clay_u8.copy()
    if idx > f4:
        return orig_u8.copy()

    H, W = orig_u8.shape[:2]
    xx = np.linspace(0.0, 1.0, W, dtype=np.float32)[None, :]
    yy = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]

    if f1 < idx <= f2:
        p = (idx - f1) / max(f2 - f1, 1.0)
        p = p * p * (3.0 - 2.0 * p)
        scan_pos = -0.06 + 1.12 * p
        s = xx * 0.90 + (1.0 - yy) * 0.10
        m_wire = 1.0 - smoothstep(scan_pos - 0.02, scan_pos + 0.04, s)
        base_f = clay_u8.astype(np.float32) / 255.0
        cw_f = blend_clay_and_wire(clay_u8, wire_rgba, theme_cfg, 1.0).astype(np.float32) / 255.0
        out = base_f * (1.0 - m_wire[..., None]) + cw_f * m_wire[..., None]
        band = np.exp(-((s - scan_pos) / 0.008) ** 2)
        glow_col = np.array(theme_cfg["wipe_in_glow"], dtype=np.float32)
        return (np.clip(out + glow_col[None, None, :] * band[..., None] * 0.36, 0.0, 1.0) * 255.0).astype(np.uint8)

    if f2 < idx <= f3:
        return blend_clay_and_wire(clay_u8, wire_rgba, theme_cfg, 1.0)

    p = (idx - f3) / max(f4 - f3, 1.0)
    p = 0.5 - 0.5 * math.cos(math.pi * p)
    scan_pos = -0.14 + 1.28 * p
    s = xx * 0.78 + (1.0 - yy) * 0.22

    m_real = 1.0 - smoothstep(scan_pos - 0.012, scan_pos + 0.020, s)
    cw_f = blend_clay_and_wire(clay_u8, wire_rgba, theme_cfg, 1.0).astype(np.float32) / 255.0
    orig_f = orig_u8.astype(np.float32) / 255.0

    hot_zone = np.exp(-((s - (scan_pos + 0.036)) / 0.044) ** 2)
    hot_wire = np.clip(wire_rgba[..., 3] * 1.45 + edge_f * 1.15, 0.0, 1.0) * hot_zone
    hot_col = np.array(theme_cfg["wipe_hot"], dtype=np.float32)
    cw_hot = np.clip(cw_f + hot_col[None, None, :] * hot_wire[..., None] * 0.80, 0.0, 1.0)

    out = cw_hot * (1.0 - m_real[..., None]) + orig_f * m_real[..., None]

    core_line = np.exp(-((s - scan_pos) / 0.0026) ** 2)
    halo_line = np.exp(-((s - scan_pos) / 0.020) ** 2)
    core_col = np.array(theme_cfg["wipe_core"], dtype=np.float32)
    halo_col = np.array(theme_cfg["wipe_halo"], dtype=np.float32)
    glow = core_col[None, None, :] * core_line[..., None] * 0.70 + halo_col[None, None, :] * halo_line[..., None] * 0.24
    out = np.clip(out + glow, 0.0, 1.0)

    bloom_src = np.clip(glow - 0.14, 0.0, 1.0)
    bloom_hi = cv2.resize(cv2.GaussianBlur(cv2.resize(bloom_src, (W // 4, H // 4), interpolation=cv2.INTER_AREA), (0, 0), 7.5), (W, H), interpolation=cv2.INTER_LINEAR)
    return (np.clip(out + bloom_hi * 0.42, 0.0, 1.0) * 255.0).astype(np.uint8)


def load_cn_font(size: int = 20):
    for p in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\simhei.ttf"):
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def load_da3_arrays(da3_npz: Path):
    da3 = np.load(da3_npz)
    R_wc = da3["R_wc_all"] if "R_wc_all" in da3 else da3["R_wc_240"]
    cam_pos = da3["cam_pos_all"] if "cam_pos_all" in da3 else da3["cam_pos_240"]
    scale = da3["scene_scale_all"] if "scene_scale_all" in da3 else da3["scene_scale_240"]
    return R_wc, cam_pos, scale


def main():
    parser = argparse.ArgumentParser(description="渲染 3D 灰白素模 + 世界锁定三维线框 + 扫光转场")
    parser.add_argument("--frames-dir", required=True)
    parser.add_argument("--moge-dir", required=True)
    parser.add_argument("--da3-npz", required=True)
    parser.add_argument("--work-dir", required=True)
    parser.add_argument("--theme", default="ice", choices=list(THEMES.keys()))
    parser.add_argument("--diagnostic", action="store_true")
    parser.add_argument("--tag", default="iter1")
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--end", type=int, default=-1)
    parser.add_argument("--no-skip", action="store_true")
    args = parser.parse_args()

    import cv2
    import time

    frames_dir = Path(args.frames_dir)
    moge_dir = Path(args.moge_dir)
    work_dir = Path(args.work_dir)
    comp_dir = work_dir / "recon" / "comp_frames"
    wire_dir = work_dir / "recon" / "wire_frames"
    renders_dir = work_dir / "renders"
    for d in (comp_dir, wire_dir, renders_dir):
        d.mkdir(parents=True, exist_ok=True)

    frame_files = sorted(frames_dir.glob("frame_*.png"))
    if not frame_files:
        frame_files = sorted(frames_dir.glob("*.png"))
    n_total = len(frame_files)
    R_wc_all, cam_pos_all, scale_all = load_da3_arrays(Path(args.da3_npz))
    theme_cfg = THEMES[args.theme]
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    gray_cache = {}

    # cosmic 主题自动加载/计算黑洞 3D 追踪参数
    bh_track = None
    if args.theme == "cosmic":
        import sys
        sys.path.insert(0, str(Path(__file__).parent))
        import blackhole_3d as bh3d
        bh_cache = work_dir / "recon" / "bh_track.npz"
        bh_track = bh3d.track_blackhole_all_frames(frame_files, bh_cache, force=False)
        print(f"已启用 3D 黑洞白模与球面/轨道线框追踪: {bh_cache}")

    def bh_at(i):
        if bh_track is None:
            return None
        return {"cx": bh_track["cx"][i], "cy": bh_track["cy"][i], "r_bh": bh_track["r_bh"][i], "tilt": bh_track["tilt"][i]}

    if args.diagnostic:
        sample_idxs = [int(n_total * f) for f in (0.05, 0.15, 0.30, 0.48, 0.70, 0.90)]
        sample_idxs = [min(max(i, 0), n_total - 1) for i in sample_idxs]
        tw, th, bar_h = 640, 360, 34
        sheet = Image.new("RGB", (tw * 3, bar_h + th * len(sample_idxs)), (18, 22, 28))
        draw = ImageDraw.Draw(sheet)
        font = load_cn_font(20)
        for c, t in enumerate(["原视频", f"纯 3D 灰白素模 ({args.theme})", "3D 素模 + 世界锁定三维线框"]):
            draw.text((c * tw + 16, 6), t, fill=(230, 240, 250), font=font)

        for r, idx in enumerate(sample_idxs):
            orig_u8 = load_rgb_u8(frame_files[idx])
            d_f, n_f, m_f, intr = temporal_fuse_frame(idx, frame_files, moge_dir, gray_cache, dis, scale_all)
            clay_u8, wire_rgba, edge_f, fg_valid = render_clay_and_wire(
                d_f, n_f, m_f, intr, R_wc_all[idx], cam_pos_all[idx], float(scale_all[idx]), theme_cfg, out_w=960, out_h=540
            )
            if bh_track is not None:
                clay_u8, wire_rgba, edge_f = composite_blackhole_into_layers(clay_u8, wire_rgba, edge_f, fg_valid, orig_u8, bh_at(idx), theme_cfg)
            cw_u8 = blend_clay_and_wire(clay_u8, wire_rgba, theme_cfg, 1.0)
            y0 = bar_h + r * th
            sheet.paste(Image.fromarray(orig_u8).resize((tw, th), Image.BILINEAR), (0, y0))
            sheet.paste(Image.fromarray(clay_u8).resize((tw, th), Image.BILINEAR), (tw, y0))
            sheet.paste(Image.fromarray(cw_u8).resize((tw, th), Image.BILINEAR), (tw * 2, y0))
            draw.rectangle([8, y0 + 8, 128, y0 + 36], fill=(0, 0, 0))
            draw.text((14, y0 + 11), f"{(idx+1)/24.0:.1f}s (第{idx+1}帧)", fill=(255, 255, 255), font=load_cn_font(15))
            if r == 3:
                orig_960 = np.asarray(Image.fromarray(orig_u8).resize((960, 540), Image.BILINEAR))
                wipe_u8 = apply_scan_wipe(idx, n_total, orig_960, clay_u8, wire_rgba, edge_f, theme_cfg)
                save_rgb_png(wipe_u8, renders_dir / f"wipe_preview_{args.tag}.png")
            print(f"[DIAG] 已完成第 {idx+1}/{n_total} 帧")

        # 额外输出一张扫光线刚好穿过黑洞中心时刻的预览 (4.5s / f109)
        widx = min(int(n_total * 0.45), n_total - 1)
        if bh_track is not None:
            orig_w = load_rgb_u8(frame_files[widx])
            df_w, nf_w, mf_w, intr_w = temporal_fuse_frame(widx, frame_files, moge_dir, gray_cache, dis, scale_all)
            cl_w, wr_w, ed_w, fg_w = render_clay_and_wire(
                df_w, nf_w, mf_w, intr_w, R_wc_all[widx], cam_pos_all[widx], float(scale_all[widx]), theme_cfg, out_w=960, out_h=540
            )
            cl_w, wr_w, ed_w = composite_blackhole_into_layers(cl_w, wr_w, ed_w, fg_w, orig_w, bh_at(widx), theme_cfg)
            orig_w960 = np.asarray(Image.fromarray(orig_w).resize((960, 540), Image.BILINEAR))
            save_rgb_png(apply_scan_wipe(widx, n_total, orig_w960, cl_w, wr_w, ed_w, theme_cfg), renders_dir / f"wipe_bh_mid_{args.tag}.png")

        out_path = renders_dir / f"diag_6frames_{args.tag}.jpg"
        sheet.save(out_path, quality=92)
        print(f"DIAG_SAVED: {out_path}")
        return

    if args.full:
        t0 = time.time()
        end_idx = n_total if args.end < 0 else min(args.end, n_total)
        _, _, _, f4 = get_timeline_bounds(n_total)
        done = 0
        for idx in range(args.start, end_idx):
            out_comp = comp_dir / f"frame_{idx+1:04d}.png"
            out_wire = wire_dir / f"frame_{idx+1:04d}.png"
            if (not args.no_skip) and out_comp.exists() and out_wire.exists() and out_comp.stat().st_size > 10000:
                continue

            d_f, n_f, m_f, intr = temporal_fuse_frame(idx, frame_files, moge_dir, gray_cache, dis, scale_all)
            orig_u8 = load_rgb_u8(frame_files[idx])
            if idx > f4:
                shutil.copy2(frame_files[idx], out_comp)
                clay_u8, wire_rgba, edge_f, fg_valid = render_clay_and_wire(
                    d_f, n_f, m_f, intr, R_wc_all[idx], cam_pos_all[idx], float(scale_all[idx]), theme_cfg, out_w=960, out_h=540
                )
                if bh_track is not None:
                    clay_u8, wire_rgba, edge_f = composite_blackhole_into_layers(clay_u8, wire_rgba, edge_f, fg_valid, orig_u8, bh_at(idx), theme_cfg)
                save_rgb_png(blend_clay_and_wire(clay_u8, wire_rgba, theme_cfg, 1.0), out_wire)
            else:
                oh, ow = orig_u8.shape[:2]
                clay_u8, wire_rgba, edge_f, fg_valid = render_clay_and_wire(
                    d_f, n_f, m_f, intr, R_wc_all[idx], cam_pos_all[idx], float(scale_all[idx]), theme_cfg, out_w=ow, out_h=oh
                )
                if bh_track is not None:
                    clay_u8, wire_rgba, edge_f = composite_blackhole_into_layers(clay_u8, wire_rgba, edge_f, fg_valid, orig_u8, bh_at(idx), theme_cfg)
                cw_u8 = blend_clay_and_wire(clay_u8, wire_rgba, theme_cfg, 1.0)
                comp_u8 = apply_scan_wipe(idx, n_total, orig_u8, clay_u8, wire_rgba, edge_f, theme_cfg)
                save_rgb_png(comp_u8, out_comp)
                save_rgb_png(np.asarray(Image.fromarray(cw_u8).resize((960, 540), Image.BILINEAR)), out_wire)
            done += 1
            if done % 10 == 0 or idx == end_idx - 1:
                print(f"[{args.start}-{end_idx}] {idx+1}/{end_idx} (新算 {done}, 均速 {(time.time()-t0)/max(done,1):.2f}s/帧)", flush=True)
        print(f"RANGE_{args.start}_{end_idx}_DONE 新算 {done} 帧, 耗时 {time.time()-t0:.1f}s", flush=True)


if __name__ == "__main__":
    main()
