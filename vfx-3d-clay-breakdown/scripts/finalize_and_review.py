# -*- coding: utf-8 -*-
"""
通用封装与终审抽帧脚本：
  - 使用 PIL 生成顶部中文标题条（零 ffmpeg drawtext 转义坑）
  - 封装主成片（1080p）与全程左右对比片（自动检测并无损复用原视频音轨；无音轨时优雅降级为纯视频）
  - 合成 00_blender_3d_proof.png（若 _proof_cam.png / _proof_overview.png 存在）
  - 抽取 10 帧主成片终审图 + 4 帧对比片终审图 + ffprobe 校验
"""
import os
import argparse
import subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont


def get_font(size):
    for p in (r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf"):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def has_audio_stream(video_path: Path) -> bool:
    try:
        out = subprocess.check_output([
            "ffprobe", "-v", "error", "-select_streams", "a:0",
            "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(video_path)
        ], text=True).strip()
        return bool(out)
    except Exception:
        return False


def main():
    parser = argparse.ArgumentParser(description="封装主成片、对比片并抽取终审图")
    parser.add_argument("--work-dir", required=True)
    parser.add_argument("--orig-video", required=True)
    parser.add_argument("--fps", type=int, default=24)
    parser.add_argument("--main-name", default="主成片_3D白模转场.mp4")
    parser.add_argument("--cmp-name", default="对比_原视频_vs_3D白模线框.mp4")
    args = parser.parse_args()

    work_dir = Path(args.work_dir)
    orig_video = Path(args.orig_video)
    out_dir = work_dir / "out"
    renders = work_dir / "renders"
    out_dir.mkdir(parents=True, exist_ok=True)
    renders.mkdir(parents=True, exist_ok=True)

    out_main = out_dir / args.main_name
    out_cmp = out_dir / args.cmp_name
    has_audio = has_audio_stream(orig_video)

    # 1. 封装主成片
    cmd_main = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-framerate", str(args.fps), "-i", str(work_dir / "recon" / "comp_frames" / "frame_%04d.png"),
    ]
    if has_audio:
        cmd_main += ["-i", str(orig_video), "-map", "0:v:0", "-map", "1:a:0", "-c:a", "copy", "-shortest"]
    cmd_main += ["-c:v", "libx264", "-crf", "17", "-preset", "slow", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out_main)]
    subprocess.run(cmd_main, check=True)
    print(f"已封装主成片: {out_main}")

    # 2. 生成顶部中文标题条并封装左右对比片
    bar = Image.new("RGB", (1920, 44), (16, 20, 26))
    draw = ImageDraw.Draw(bar)
    font = get_font(22)
    ltxt, rtxt = "原视频（1080p 实拍质感）", "逐帧 3D 灰白素模 + 世界锁定三维线框"
    lb, rb = draw.textbbox((0, 0), ltxt, font=font), draw.textbbox((0, 0), rtxt, font=font)
    draw.text(((960 - (lb[2] - lb[0])) // 2, 8), ltxt, fill=(235, 240, 246), font=font)
    draw.text((960 + (960 - (rb[2] - rb[0])) // 2, 8), rtxt, fill=(145, 232, 255), font=font)
    draw.line([(960, 6), (960, 38)], fill=(60, 74, 88), width=2)
    header_path = renders / "_cmp_header.png"
    bar.save(header_path)

    cmd_cmp = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-framerate", str(args.fps), "-i", str(work_dir / "recon" / "orig_frames" / "frame_%04d.png"),
        "-framerate", str(args.fps), "-i", str(work_dir / "recon" / "wire_frames" / "frame_%04d.png"),
        "-i", str(header_path),
    ]
    if has_audio:
        cmd_cmp += ["-i", str(orig_video)]
    cmd_cmp += [
        "-filter_complex", "[0:v]scale=960:540[l];[1:v]scale=960:540[r];[l][r]hstack=inputs=2[body];[2:v][body]vstack=inputs=2[v]",
        "-map", "[v]",
    ]
    if has_audio:
        cmd_cmp += ["-map", "3:a:0", "-c:a", "copy", "-shortest"]
    cmd_cmp += ["-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out_cmp)]
    subprocess.run(cmd_cmp, check=True)
    print(f"已封装对比片: {out_cmp}")

    # 3. 合成 Blender 双视角证明图（如有）
    pcam, povr = renders / "_proof_cam.png", renders / "_proof_overview.png"
    if pcam.exists() and povr.exists():
        L, R = Image.open(pcam).convert("RGB"), Image.open(povr).convert("RGB")
        w, h = L.size
        pout = Image.new("RGB", (w * 2, h + 40), (16, 20, 26))
        pout.paste(L, (0, 40))
        pout.paste(R, (w, 40))
        pd = ImageDraw.Draw(pout)
        pd.text((16, 7), "Blender 5.3.1 主相机视角（线框白模）", fill=(230, 240, 250), font=get_font(22))
        pd.text((w + 16, 7), "离轴 3/4 俯瞰视角（真实 3D 纵深与相机轨迹）", fill=(155, 238, 255), font=get_font(22))
        pout.save(renders / "00_blender_3d_proof.png")
        print(f"已生成 Blender 双视角证明图: {renders / '00_blender_3d_proof.png'}")

    # 4. 读取总时长并抽终审图
    dur = float(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out_main)
    ], text=True).strip())
    fracs_10 = [0.05, 0.15, 0.22, 0.33, 0.44, 0.48, 0.52, 0.65, 0.80, 0.95]
    tw, th = 480, 270
    s1 = Image.new("RGB", (tw * 5, th * 2 + 36), (14, 18, 24))
    d1 = ImageDraw.Draw(s1)
    d1.text((14, 6), "主成片终审抽帧（纯 3D 白模 → 线框扫入 → 斜向扫光转场 → 实拍成片）", fill=(230, 240, 250), font=get_font(18))
    ftag = get_font(16)
    for i, fr in enumerate(fracs_10):
        t = min(dur * fr, max(dur - 0.1, 0.0))
        tmp = renders / f"_rm_{i}.png"
        subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(out_main), "-frames:v", "1", str(tmp)], check=True)
        r, c = divmod(i, 5)
        x0, y0 = c * tw, 36 + r * th
        s1.paste(Image.open(tmp).convert("RGB").resize((tw, th), Image.BILINEAR), (x0, y0))
        d1.rectangle([x0 + 6, y0 + 6, x0 + 78, y0 + 30], fill=(0, 0, 0))
        d1.text((x0 + 12, y0 + 9), f"{t:.1f}s", fill=(255, 255, 255), font=ftag)
        tmp.unlink(missing_ok=True)
    s1.save(renders / "final_10frames_review.jpg", quality=92)

    fracs_4 = [0.05, 0.30, 0.65, 0.90]
    cw, ch = 1280, 389
    s2 = Image.new("RGB", (cw, ch * 4), (14, 18, 24))
    d2 = ImageDraw.Draw(s2)
    for i, fr in enumerate(fracs_4):
        t = min(dur * fr, max(dur - 0.1, 0.0))
        tmp = renders / f"_rc_{i}.png"
        subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(out_cmp), "-frames:v", "1", str(tmp)], check=True)
        y0 = i * ch
        s2.paste(Image.open(tmp).convert("RGB").resize((cw, ch), Image.BILINEAR), (0, y0))
        d2.rectangle([8, y0 + 34, 86, y0 + 58], fill=(0, 0, 0))
        d2.text((14, y0 + 36), f"{t:.1f}s", fill=(255, 255, 255), font=ftag)
        tmp.unlink(missing_ok=True)
    s2.save(renders / "compare_4frames_review.jpg", quality=92)

    for p in (out_main, out_cmp):
        sz = p.stat().st_size / (1024 * 1024)
        info = subprocess.check_output([
            "ffprobe", "-v", "error", "-show_entries", "stream=codec_type,codec_name,width,height,r_frame_rate,duration,sample_rate,channels",
            "-of", "compact", str(p)
        ], text=True).strip()
        print(f"=== {p.name} ({sz:.2f} MB) ===\n{info}")


if __name__ == "__main__":
    main()
