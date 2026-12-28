# -*- coding: utf-8 -*-
"""
卡冈图雅风格黑洞（Gargantua）精准逐帧追踪（剔除前景遮罩干扰 + 内环亮边距离测半径 + 加权PCA测真实倾角）
与纯 3D 雕塑白模 + 球面经纬网格 + 平滑引力透镜轨道线框渲染器。
"""
import math
import numpy as np
from pathlib import Path
from PIL import Image, ImageDraw


def smoothstep(edge0, edge1, x):
    t = np.clip((x - edge0) / max(edge1 - edge0, 1e-6), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def normalize_vec(v: np.ndarray, eps: float = 1e-6) -> np.ndarray:
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), eps)


def compute_bh_glow_map(rgb_u8: np.ndarray) -> np.ndarray:
    f = rgb_u8.astype(np.float32) / 255.0
    r, g, b = f[..., 0], f[..., 1], f[..., 2]
    warm = np.clip((r * 0.65 + g * 0.45 - b * 0.85) * 1.75, 0.0, 1.0)
    luma = 0.299 * r + 0.587 * g + 0.114 * b
    return np.clip(warm * (0.30 + 0.90 * luma), 0.0, 1.0)


def _fit_bh_frame(rgb_u8: np.ndarray, prev=None, bg_mask_small=None):
    import cv2

    sw, sh = 384, 216
    sm = np.asarray(Image.fromarray(rgb_u8).resize((sw, sh), Image.BILINEAR), dtype=np.uint8)
    glow = compute_bh_glow_map(sm)
    luma = (0.299 * sm[..., 0] + 0.587 * sm[..., 1] + 0.114 * sm[..., 2]).astype(np.float32) / 255.0

    # 限制在左侧 58% 且排除已知前景宇航员/空间站区
    valid = np.ones((sh, sw), dtype=np.float32)
    valid[:, int(sw * 0.58):] = 0.0
    if bg_mask_small is not None:
        valid *= bg_mask_small
    glow_m = glow * valid
    glow_s = cv2.GaussianBlur(glow_m, (0, 0), 1.8)

    # 黑洞核心区域：周围亮但内部明显偏暗（先定位质心）
    # 二值化亮环
    thr = max(0.24, float(np.percentile(glow_s[glow_s > 0.05], 45)) if (glow_s > 0.05).sum() > 200 else 0.28)
    ring_bin = ((glow_s > thr) & (valid > 0.5)).astype(np.uint8)
    # 距离变换在内部暗圆中心取得局部极大值！
    inv_bin = (1 - ring_bin).astype(np.uint8)
    # 只在暖金包围盒内找暗核中心
    ys_b, xs_b = np.where(ring_bin > 0)
    if len(xs_b) < 40:
        return prev if prev is not None else (0.25, 0.35, 0.088, 0.0)

    bx0, bx1 = int(np.percentile(xs_b, 4)), int(np.percentile(xs_b, 96))
    by0, by1 = int(np.percentile(ys_b, 4)), int(np.percentile(ys_b, 96))

    # 粗-细圆环匹配：找真正被高亮度金环包围的暗圆中心和半径
    if prev is None:
        cxs = np.linspace(max(24, bx0 + 25), min(int(sw * 0.50), bx1 - 25), 25)
        cys = np.linspace(max(24, by0 + 20), min(sh - 30, by1 - 20), 25)
        rs = np.linspace(0.068 * sw, 0.112 * sw, 12)
    else:
        px, py, pr, _ = prev
        cxs = np.linspace(max(20, px * sw - 14), min(int(sw * 0.50), px * sw + 14), 13)
        cys = np.linspace(max(18, py * sh - 14), min(sh - 24, py * sh + 14), 13)
        rs = np.linspace(max(0.062 * sw, pr * sw - 4.5), min(0.125 * sw, pr * sw + 4.5), 9)

    ang_o = np.linspace(0, 2 * math.pi, 36, endpoint=False)
    # 避开水平赤道盘横穿核心的方向，只在上下左右高弧段测暗核与亮环
    arc_mask = np.abs(np.sin(ang_o)) > 0.32
    ca, sa = np.cos(ang_o[arc_mask]), np.sin(ang_o[arc_mask])
    dark_s = cv2.GaussianBlur(np.clip(1.0 - luma * 1.9, 0.0, 1.0) * valid, (0, 0), 1.6)

    def score_circle(cx, cy, r):
        # 内环缘(0.95r~1.12r)应极亮，外一点(1.18r)也亮
        rx = cx + ca * (r * 1.06)
        ry = cy + sa * (r * 1.06)
        ok_o = (rx >= 1) & (rx < sw - 1) & (ry >= 1) & (ry < sh - 1)
        if ok_o.sum() < 12:
            return -10.0
        o_vals = glow_s[ry[ok_o].astype(np.int32), rx[ok_o].astype(np.int32)]
        o_mean = float(o_vals.mean())
        o_q25 = float(np.percentile(o_vals, 25))
        # 核心内部(0.55r，仅上下半圆，避开正中央赤道横带)应漆黑！
        ix = cx + ca * (r * 0.56)
        iy = cy + sa * (r * 0.56)
        ok_i = (ix >= 1) & (ix < sw - 1) & (iy >= 1) & (iy < sh - 1)
        if ok_i.sum() < 10:
            return -10.0
        i_dark = float(dark_s[iy[ok_i].astype(np.int32), ix[ok_i].astype(np.int32)].mean())
        i_glow = float(glow_s[iy[ok_i].astype(np.int32), ix[ok_i].astype(np.int32)].mean())
        # 内缘再往里一点 (0.80r) 不应过亮（精准卡死事件视界外边缘，不偏小也不偏大！）
        mx = cx + ca * (r * 0.80)
        my = cy + sa * (r * 0.80)
        ok_m = (mx >= 1) & (mx < sw - 1) & (my >= 1) & (my < sh - 1)
        m_glow = float(glow_s[my[ok_m].astype(np.int32), mx[ok_m].astype(np.int32)].mean()) if ok_m.sum() > 6 else 0.0
        return o_mean * 1.15 + o_q25 * 1.10 + i_dark * 0.90 - i_glow * 1.65 - m_glow * 0.85

    best_s = -1e9
    best_c = (0.28 * sw, 0.35 * sh, 0.088 * sw)
    for r in rs:
        for cy in cys:
            for cx in cxs:
                sc = score_circle(cx, cy, r)
                if sc > best_s:
                    best_s = sc
                    best_c = (cx, cy, r)

    bcx, bcy, br = best_c
    for r in np.linspace(br - 2.5, br + 2.5, 6):
        for cy in np.linspace(bcy - 3.0, bcy + 3.0, 7):
            for cx in np.linspace(bcx - 3.0, bcx + 3.0, 7):
                sc = score_circle(cx, cy, r)
                if sc > best_s:
                    best_s = sc
                    best_c = (cx, cy, r)

    bcx, bcy, br = best_c

    # 用加权 2D PCA 计算赤道吸积盘的真实主轴倾角（取环外 1.15r ~ 2.9r 区域的高亮暖金点云！）
    yy, xx = np.mgrid[0:sh, 0:sw]
    dx = xx - bcx
    dy = yy - bcy
    dist_r = np.sqrt(dx * dx + dy * dy) / max(br, 1.0)
    wing_w = np.where((dist_r >= 1.25) & (dist_r <= 3.0) & (glow_s > 0.25) & (valid > 0.5), glow_s ** 2.0, 0.0)
    wsum = float(wing_w.sum())
    if wsum > 1.0:
        cxx = float((wing_w * dx * dx).sum() / wsum)
        cyy = float((wing_w * dy * dy).sum() / wsum)
        cxy = float((wing_w * dx * dy).sum() / wsum)
        tilt = 0.5 * math.atan2(2.0 * cxy, cxx - cyy)  # [-pi/2, pi/2]
        # 限制到 [-40°, +40°]
        tilt = max(-math.radians(40.0), min(math.radians(40.0), tilt))
    else:
        tilt = prev[3] if prev is not None else 0.0

    # 强制和前一帧倾角平滑连续（防止单帧微抖）
    if prev is not None:
        tilt = prev[3] * 0.65 + tilt * 0.35

    return (bcx / sw, bcy / sh, br / sw, tilt)


def track_blackhole_all_frames(frame_files: list, cache_path: Path, force: bool = False, check_img_path: Path = None):
    from scipy.signal import savgol_filter

    if cache_path.exists() and not force:
        d = np.load(cache_path)
        if len(d["cx"]) == len(frame_files) and int(d.get("ver", 0)) == 2:
            return {k: d[k] for k in ("cx", "cy", "r_bh", "tilt")}

    n = len(frame_files)
    cx_arr = np.zeros(n, dtype=np.float64)
    cy_arr = np.zeros(n, dtype=np.float64)
    r_arr = np.zeros(n, dtype=np.float64)
    t_arr = np.zeros(n, dtype=np.float64)

    # 倒序从最完整清晰的末帧追踪到第 0 帧
    prev = None
    for i in range(n - 1, -1, -1):
        rgb = np.asarray(Image.open(frame_files[i]).convert("RGB"), dtype=np.uint8)
        cx, cy, r, ang = _fit_bh_frame(rgb, prev=prev)
        cx_arr[i], cy_arr[i], r_arr[i], t_arr[i] = cx, cy, r, ang
        prev = (cx, cy, r, ang)
        if (n - i) % 40 == 0 or i == n - 1 or i == 0:
            print(f"[BH_V2<-] f{i+1:03d}/{n}: cx={cx:.3f} cy={cy:.3f} r={r:.3f} tilt={math.degrees(ang):.1f}°", flush=True)

    win = min(25, n if n % 2 == 1 else n - 1)
    if win >= 5:
        cx_arr = savgol_filter(cx_arr, win, 2)
        cy_arr = savgol_filter(cy_arr, win, 2)
        r_arr = savgol_filter(r_arr, win, 2)
        t_arr = savgol_filter(t_arr, win, 2)

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(cache_path, ver=np.asarray(2, dtype=np.int32), cx=cx_arr, cy=cy_arr, r_bh=r_arr, tilt=t_arr)

    if check_img_path is not None:
        idxs = [min(int(n * f), n - 1) for f in (0.05, 0.15, 0.30, 0.48, 0.70, 0.90)]
        tw, th = 640, 360
        sh = Image.new("RGB", (tw * 3, th * 2), (10, 12, 16))
        for k, idx in enumerate(idxs):
            im = Image.open(frame_files[idx]).convert("RGB").resize((tw, th), Image.BILINEAR)
            dr = ImageDraw.Draw(im)
            x, y, r, ang = cx_arr[idx] * tw, cy_arr[idx] * th, r_arr[idx] * tw, t_arr[idx]
            dr.ellipse([x - r, y - r, x + r, y + r], outline=(0, 255, 120), width=3)
            dx, dy = math.cos(ang) * r * 2.5, math.sin(ang) * r * 2.5
            dr.line([(x - dx, y - dy), (x + dx, y + dy)], fill=(0, 220, 255), width=2)
            dr.text((10, 10), f"f{idx+1} cx={cx_arr[idx]:.3f} cy={cy_arr[idx]:.3f} r={r_arr[idx]:.3f} tilt={math.degrees(ang):.1f}deg", fill=(255, 255, 255))
            sh.paste(im, ((k % 3) * tw, (k // 3) * th))
        sh.save(check_img_path, quality=92)
        print(f"BH_CHECK_SAVED: {check_img_path}")

    return {"cx": cx_arr, "cy": cy_arr, "r_bh": r_arr, "tilt": t_arr}


def render_blackhole_clay_and_wire(
    orig_u8: np.ndarray,
    cx_norm: float,
    cy_norm: float,
    r_norm: float,
    tilt_rad: float,
    out_w: int,
    out_h: int,
    theme_cfg: dict,
):
    """
    渲染像素级对齐、无锯齿的 3D 卡冈图雅黑洞白模 + 球面经纬网 + 光滑弯曲引力透镜吸积盘线框。
    """
    import cv2

    cx = cx_norm * out_w
    cy = cy_norm * out_h
    r_bh = max(r_norm * out_w, 16.0)

    uu, vv = np.meshgrid(np.arange(out_w, dtype=np.float32) + 0.5, np.arange(out_h, dtype=np.float32) + 0.5)
    dx = (uu - cx) / r_bh
    dy = (vv - cy) / r_bh
    rho = np.sqrt(dx * dx + dy * dy)

    # 旋转到黑洞赤道吸积盘坐标系（+X 沿主轴右偏，+Y 垂直吸积盘在图像上向下）
    ct, st = math.cos(tilt_rad), math.sin(tilt_rad)
    xd = dx * ct + dy * st
    yd = -dx * st + dy * ct

    L_key = normalize_vec(np.array([0.42, 0.58, 0.70], dtype=np.float32))
    L_fill = normalize_vec(np.array([-0.68, 0.18, 0.71], dtype=np.float32))
    L_rim = normalize_vec(np.array([-0.76, 0.44, 0.48], dtype=np.float32))
    H_key = normalize_vec(L_key + np.array([0.0, 0.0, 1.0], dtype=np.float32))

    # ==================== 1. 事件视界 3D 核心球 ====================
    sphere_mask = 1.0 - smoothstep(0.96, 1.01, rho)
    nz = np.sqrt(np.clip(1.0 - np.clip(rho, 0.0, 1.0) ** 2, 0.0, 1.0))
    N_sph = normalize_vec(np.stack([dx, -dy, nz], axis=-1))

    ndotl_s = np.clip((N_sph * L_key).sum(axis=-1), 0.0, 1.0)
    wrap_s = np.clip((ndotl_s + 0.18) / 1.18, 0.0, 1.0) ** 1.35
    fres_s = np.power(1.0 - np.clip(N_sph[..., 2], 0.0, 1.0), 2.3)
    spec_s = np.power(np.clip((N_sph * H_key).sum(axis=-1), 0.0, 1.0), 24.0)
    rim_s = np.clip((N_sph * L_rim).sum(axis=-1), 0.0, 1.0)

    lum_sph = np.clip(0.04 + 0.14 * wrap_s + 0.16 * fres_s * (0.45 + 0.55 * rim_s) + 0.08 * spec_s, 0.03, 0.42)
    sph_col = np.stack([lum_sph * 0.94, lum_sph * 0.98, lum_sph * 1.06], axis=-1)

    # 3D 球面经纬网（微仰 16° 显示立体球体弧线）
    tilt_x = math.radians(16.0)
    sx_p, sy_p, sz_p = xd, -yd, nz
    y_rot = sy_p * math.cos(tilt_x) - sz_p * math.sin(tilt_x)
    z_rot = sy_p * math.sin(tilt_x) + sz_p * math.cos(tilt_x)
    lat = np.arcsin(np.clip(y_rot, -1.0, 1.0))
    lon = np.arctan2(sx_p, np.maximum(z_rot, -1.0))

    def aa_periodic(coord, period, line_px=0.95):
        u = coord / period
        fw = np.maximum(np.abs(np.gradient(u, axis=1)) + np.abs(np.gradient(u, axis=0)), 1e-4)
        dist = np.abs(np.mod(u - 0.5, 1.0) - 0.5) / fw
        fade = 1.0 - smoothstep(0.18, 0.44, fw)
        return (1.0 - smoothstep(line_px * 0.40, line_px * 1.25, dist)) * fade

    lat_l = aa_periodic(lat, 2.0 * math.pi / 12.0, 0.92)
    lon_l = aa_periodic(lon, 2.0 * math.pi / 16.0, 0.92)
    horizon_rim = np.exp(-((rho - 0.992) / 0.014) ** 2)
    sph_wire = np.clip(np.maximum(np.maximum(lat_l, lon_l) * 0.58, horizon_rim * 0.92) * sphere_mask, 0.0, 1.0)

    # ==================== 2. 吸积盘 & 上下引力透镜光环 3D 雕塑白模 ====================
    orig_rs = orig_u8 if (orig_u8.shape[1] == out_w and orig_u8.shape[0] == out_h) else np.asarray(
        Image.fromarray(orig_u8).resize((out_w, out_h), Image.BILINEAR)
    )
    glow_raw = compute_bh_glow_map(orig_rs)

    # 宽阔平滑的卡冈图雅包络（完整包容两翼和上下双弧，边缘羽化不硬切！）
    env_disk = np.exp(-((xd / 2.85) ** 2 + (yd / 0.46) ** 2))
    env_halo = np.exp(-((rho - 1.22) / 0.62) ** 2) * (1.0 - smoothstep(1.95, 2.75, rho))
    bh_env = np.clip(np.maximum(env_disk, env_halo), 0.0, 1.0)

    # 球体正面赤道横带（压细优雅贴合原图卡冈图雅真实横穿亮度带）
    front_band = 1.0 - smoothstep(0.06, 0.16, np.abs(yd))
    inside_block = np.where(rho < 0.95, front_band, 1.0)
    bh_energy = glow_raw * bh_env * inside_block

    sigma = max(1.8, r_bh * 0.025)
    h_macro = cv2.GaussianBlur(bh_energy, (0, 0), sigma * 2.1)
    h_detail = cv2.GaussianBlur(bh_energy, (0, 0), max(0.8, sigma * 0.5))
    height = h_macro * 0.65 + h_detail * 0.35

    # 平滑宽裕的实体渐变，完全杜绝碎边锯齿
    disk_alpha = smoothstep(0.032, 0.22, h_macro)
    disk_alpha = np.where(rho < 0.96, disk_alpha * front_band * smoothstep(0.08, 0.28, h_detail), disk_alpha)

    gx_h = cv2.Sobel(height, cv2.CV_32F, 1, 0, ksize=3) * 1.25
    gy_h = cv2.Sobel(height, cv2.CV_32F, 0, 1, ksize=3) * 1.25
    rx_n, ry_n = dx / np.maximum(rho, 1e-4), -dy / np.maximum(rho, 1e-4)
    N_disk = normalize_vec(np.stack([-gx_h + rx_n * 0.34, gy_h + ry_n * 0.34, np.full_like(height, 0.72)], axis=-1))

    ndotl_d = np.clip((N_disk * L_key).sum(axis=-1), 0.0, 1.0)
    wrap_d = np.clip((ndotl_d + 0.28) / 1.28, 0.0, 1.0) ** 1.08
    fill_d = np.clip((N_disk * L_fill).sum(axis=-1), 0.0, 1.0)
    rim_d = np.clip((N_disk * L_rim).sum(axis=-1), 0.0, 1.0)
    spec_d = np.power(np.clip((N_disk * H_key).sum(axis=-1), 0.0, 1.0), 22.0)

    thickness = np.clip(np.power(bh_energy, 0.72), 0.0, 1.0)
    lum_d = np.clip(
        0.16 + 0.44 * wrap_d * (0.42 + 0.58 * thickness) + 0.14 * fill_d
        + 0.16 * rim_d * np.power(1.0 - np.clip(N_disk[..., 2], 0.0, 1.0), 2.0)
        + 0.18 * spec_d + 0.18 * thickness,
        0.10, 0.88
    )
    tint = np.array(theme_cfg["clay_tint"], dtype=np.float32)
    disk_col = lum_d[..., None] * tint[None, None, :]

    # ==================== 3. 干净丝滑的三维引力透镜与轨道线框 ====================
    # (a) 赤道倾斜吸积盘椭圆轨道网（柔和收口于白模实体内）
    persp_y = yd * 5.2
    rad_e = np.sqrt(xd * xd + persp_y * persp_y)
    ang_e = np.arctan2(persp_y, xd)
    eq_env = np.exp(-((yd / 0.19) ** 2)) * smoothstep(0.95, 1.12, np.where(rho < 0.95, 1.2, rad_e)) * smoothstep(0.20, 0.58, disk_alpha)
    eq_wire = np.maximum(aa_periodic(rad_e, 0.26, 0.85), aa_periodic(ang_e, 2.0 * math.pi / 24.0, 0.72) * 0.48) * eq_env

    # (b) 上下弯曲引力透镜同心光子弧（避开赤道带重叠 + 严格收口在白模实体内，零毛边！）
    ang_h = np.arctan2(yd, xd)
    halo_env = smoothstep(0.98, 1.10, rho) * (1.0 - smoothstep(1.62, 2.05, rho)) * smoothstep(0.22, 0.62, disk_alpha) * (1.0 - eq_env * 0.85)
    halo_wire = np.maximum(aa_periodic(rho, 0.18, 0.86), aa_periodic(ang_h, 2.0 * math.pi / 28.0, 0.72) * 0.48) * halo_env

    disk_wire = np.clip(np.maximum(eq_wire, halo_wire) * 0.68, 0.0, 1.0)

    # ==================== 4. 合成 ====================
    bh_alpha = np.clip(np.maximum(sphere_mask, disk_alpha), 0.0, 1.0)
    bh_clay = np.clip(sph_col * sphere_mask[..., None] * (1.0 - disk_alpha[..., None]) + disk_col * disk_alpha[..., None], 0.0, 1.0)

    col_cyan = np.array([0.74, 0.91, 1.00], dtype=np.float32)
    col_gold = np.array([1.00, 0.84, 0.52], dtype=np.float32)
    gold_mix = np.clip(np.maximum(horizon_rim, np.exp(-((rho - 1.18) / 0.26) ** 2) * disk_alpha), 0.0, 1.0)[..., None]
    wire_rgb = col_cyan[None, None, :] * (1.0 - gold_mix * 0.72) + col_gold[None, None, :] * (gold_mix * 0.72)

    wire_a = np.clip(np.maximum(sph_wire, disk_wire), 0.0, 1.0)
    bh_edge = np.clip(np.maximum(horizon_rim * 0.95, np.maximum(sph_wire * 0.85, disk_wire * 0.92)), 0.0, 1.0)
    bh_wire_rgba = np.concatenate([wire_rgb, wire_a[..., None]], axis=-1)
    return bh_clay, bh_alpha, bh_wire_rgba, bh_edge


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--frames-dir", required=True)
    p.add_argument("--out-npz", required=True)
    p.add_argument("--check-img", default="")
    p.add_argument("--force", action="store_true")
    a = p.parse_args()
    files = sorted(Path(a.frames_dir).glob("frame_*.png"))
    chk = Path(a.check_img) if a.check_img else None
    res = track_blackhole_all_frames(files, Path(a.out_npz), force=a.force, check_img_path=chk)
    for i in [0, 12, 36, 72, 115, 168, 216, len(files) - 1]:
        if i < len(files):
            print(f"f{i+1:03d}: cx={res['cx'][i]:.3f} cy={res['cy'][i]:.3f} r={res['r_bh'][i]:.3f} tilt={math.degrees(res['tilt'][i]):.1f}deg")
