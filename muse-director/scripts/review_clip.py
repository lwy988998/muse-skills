"""在本机读取视频流、抽取时间网格并定位可能的切镜。只写临时预览，不改原片。"""

import argparse
from bisect import bisect_left
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


def run(binary, *args):
    """直接传递路径，兼容空格、表情和中文文件名。"""
    result = subprocess.run(
        [binary, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        encoding="utf-8", errors="replace",
    )
    if result.returncode:
        raise ValueError(result.stderr.strip()[-800:] or f"{binary} 运行失败")
    return result


def compare_cuts(plan, points, tolerance):
    """按时间顺序一对一配对。优先匹配更多切点，其次选择总偏差最小的组合。"""
    best = [(0, 0, ())] * (len(plan) + 1)
    for point in points:
        previous = best.copy()
        for i, target in enumerate(plan, 1):
            best[i] = min(previous[i], best[i - 1])
            error = abs(point - target)
            if error <= tolerance + 1e-9:
                count, cost, pairs = previous[i - 1]
                best[i] = min(best[i], (count - 1, cost + error, pairs + ((target, point),)))
    matches = dict(best[-1][2])
    used = set(matches.values())
    checks = []
    for target in plan:
        actual = matches.get(target)
        checks.append({
            "target": target, "candidate": actual,
            "offset": None if actual is None else round(actual - target, 3),
        })
    return checks, [p for p in points if p not in used]


def make_cut_sheet(common, folder, times, checks, extra, beats=()):
    """用真实帧时间选出切点两侧和动作前后的画面。"""
    if len(times) < 2 or times != sorted(times):
        raise ValueError("无法得到连续的视频时间戳，不能核对切点")
    last = len(times) - 1
    selected = {0, 1, last - 1, last}

    def adjacent(at):
        index = max(1, min(last, bisect_left(times, at)))
        selected.update((index - 1, index))
        return [index - 1, index]

    for item in checks:
        # 无匹配时仍检查计划位置，便于发现低对比度剪切。
        point = item["candidate"]
        item["frames"] = adjacent(point if point is not None else item["target"])
    # 全部多余候选计入报告，限制快速运动引发的大量误报撑大预览图。
    extras = [{"candidate": t, "frames": adjacent(t)} for t in extra[:6]]
    # 连续动作即使没有切镜也要看前后。临近片头片尾时只取有效的帧。
    def nearest(at):
        right = min(last, bisect_left(times, at))
        if right and at - times[right - 1] <= times[right] - at:
            return right - 1
        return right

    actions = []
    for t in beats:
        frames = [nearest(t + delta) for delta in (-0.3, 0, 0.3)]
        selected.update(frames)
        actions.append({"target": t, "frames": frames,
                        "seconds": [round(times[i], 6) for i in frames]})
    indices = sorted(selected)
    select = "+".join(f"eq(n,{i})" for i in indices)
    sheet = folder / "cuts.jpg"
    filters = (f"select='{select}',"
               "scale=480:360:force_original_aspect_ratio=decrease:force_divisible_by=2,"
               f"tile=2x{(len(indices) + 1) // 2}:nb_frames={len(indices)}:padding=3")
    run("ffmpeg", "-v", "error", *common, "-vf", filters, "-frames:v", "1",
        "-q:v", "2", str(sheet))
    if not sheet.is_file():
        raise ValueError("切点对照图生成失败")
    return {
        "cut_sheet": str(sheet),
        "sheet_frames": [{"index": i, "seconds": round(times[i], 6)} for i in indices],
        "extra_samples": extras,
        "beat_checks": actions,
    }


def get_rotation(video):
    """读取视频流旋转角度元数据（常见于手机竖拍或侧置视频）。"""
    for item in video.get("side_data_list", ()) or ():
        if "rotation" in item:
            try:
                return int(round(float(item["rotation"]))) % 360
            except (TypeError, ValueError):
                pass
    raw = (video.get("tags") or {}).get("rotate")
    if raw is not None:
        try:
            return int(round(float(raw))) % 360
        except (TypeError, ValueError):
            pass
    return 0


def inspect(path, start, end, threshold, plan=None, tolerance=0.25, beats=(), out_dir=None):
    """输出原视频规格、预览时间和待人工复核的变化点。"""
    info = json.loads(run(
        "ffprobe", "-v", "error", "-show_streams", "-show_format",
        "-of", "json", str(path),
    ).stdout)
    streams = info.get("streams", [])
    video = next((s for s in streams if s["codec_type"] == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    if not video:
        raise ValueError("没有找到可分析的视频流")
    duration = next((float(x) for x in (
        video.get("duration"), info.get("format", {}).get("duration")
    ) if x and x != "N/A" and float(x) > 0), None)
    if not duration:
        raise ValueError("无法读取视频时长")
    if beats and plan is None:
        raise ValueError("请搭配 --one-shot 或 --cuts 核对动作时刻")
    if any(not 0 <= t < duration for t in beats):
        raise ValueError(f"动作时刻须在 0 至 {duration:.3f} 秒内，不含终点")
    if plan is not None:
        if start != 0 or end is not None:
            raise ValueError("切点核对使用整片，请去掉 --start 和 --end")
        if any(not 0 < t < duration for t in plan) or plan != sorted(set(plan)):
            raise ValueError(f"切点必须严格递增且在 0 和 {duration:.3f} 秒之间，不含首尾")
        if not math.isfinite(tolerance) or tolerance < 0:
            raise ValueError("切点容差必须是非负有限秒数")
    if end is None:
        end = duration
    if not (math.isfinite(end) and 0 <= start < min(end, duration)):
        raise ValueError(f"检查范围应落在 0 至 {duration:.3f} 秒内，结束时间须大于起点")
    if not 0 < threshold < 1:
        raise ValueError("变化检测阈值必须在 0 与 1 之间")
    end = min(end, duration)
    length = end - start
    window = ["-ss", str(start), "-t", str(length)] if plan is None else ["-xerror"]
    common = ["-hide_banner", "-nostdin", *window, "-i", str(path),
              "-map", f"0:{video['index']}", "-an", "-sn", "-dn"]

    # 先缩小画面再测帧间变化，排除音轨。亮闪和快速运动也可能命中。
    timeline = "showinfo@timeline=checksum=0," if plan is not None else ""
    detect = (f"setpts=PTS-STARTPTS,scale=384:-2,{timeline}"
              f"select='gt(scene,{threshold})',showinfo@changes=checksum=0")
    log = run("ffmpeg", *common, "-vf", detect, "-f", "null", "-").stderr
    # 同一切换有时连续两帧越过阈值，合并相邻的短促峰值。
    points = []
    previous = -math.inf
    for t in re.findall(r"showinfo@changes[^\n]*?pts_time:\s*([0-9.eE+-]+)", log):
        now = start + float(t)
        if now - previous > 0.08:
            points.append(now)
        previous = now

    # 预览自左向右、从上至下。按区间中点估计显示时间，实际取最邻近的帧。
    if out_dir is not None:
        folder = Path(out_dir).resolve()
        folder.mkdir(parents=True, exist_ok=True)
    else:
        folder = Path(tempfile.mkdtemp(prefix="muse-review-"))
    target = folder / "preview.jpg"
    grid = (f"setpts=PTS-STARTPTS,fps=20/{length:.8f},"
            "scale=288:234:force_original_aspect_ratio=decrease:force_divisible_by=2,"
            "tile=5x4:padding=2")
    run("ffmpeg", "-v", "error", *common, "-vf", grid, "-frames:v", "1",
        "-q:v", "2", str(target))
    if not target.exists():
        raise ValueError("未取得预览帧，请扩大时间范围")
    rotation = get_rotation(video)
    display_w, display_h = (
        (video["height"], video["width"]) if rotation in (90, 270)
        else (video["width"], video["height"])
    )
    orientation = (
        "landscape" if display_w > display_h
        else "portrait" if display_h > display_w
        else "square"
    )
    report = {
        "file": str(path), "seconds": round(duration, 3),
        "width": video["width"], "height": video["height"],
        "rotation": rotation,
        "display_width": display_w, "display_height": display_h,
        "orientation": orientation,
        "avg_frame_rate": video.get("avg_frame_rate"),
        "audio_stream": any(s["codec_type"] == "audio" for s in streams),
        "window": [round(start, 3), round(end, 3)],
        "candidate_changes_seconds": [round(p, 3) for p in points],
        "preview": str(target),
        "approx_seconds_by_row": [
            [round(start + (row * 5 + col + 0.5) * length / 20, 3)
             for col in range(5)] for row in range(4)
        ],
    }
    if plan is not None:
        times = [float(t) for t in re.findall(
            r"showinfo@timeline[^\n]*?pts_time:\s*([0-9.eE+-]+)", log)]
        checks, extra = compare_cuts(plan, points, tolerance)
        report.update(make_cut_sheet(common, folder, times, checks, extra, beats))
        report.update({
            "decoded_video_frames": len(times), "tolerance_seconds": tolerance,
            "cut_checks": checks, "unmatched_candidates": extra,
        })
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path, help="本地视频文件")
    parser.add_argument("--start", type=float, default=0, help="起点秒数")
    parser.add_argument("--end", type=float, help="终点秒数，默认到片尾")
    parser.add_argument("--threshold", type=float, default=0.18,
                        help="画面变化检测阈值，越大候选越少")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--cuts", type=float, nargs="+", metavar="秒",
                      help="按计划核对整片硬切，例如 --cuts 3.5 7")
    mode.add_argument("--one-shot", action="store_true", help="检查一镜到底的意外变化")
    parser.add_argument("--beats", type=float, nargs="+", default=(), metavar="秒",
                        help="配合 --one-shot 或 --cuts 取指定动作时刻及前后约 0.3 秒的帧")
    parser.add_argument("--tolerance", type=float, default=0.25,
                        help="计划切点与候选的最大时间差，默认 0.25 秒")
    parser.add_argument("--out-dir", type=Path,
                        help="保存预览图与切点对照图的目录，默认创建临时目录")
    args = parser.parse_args()
    if not args.video.is_file():
        parser.error("请传入存在的本地视频文件")
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            parser.error(f"找不到 {tool}，请检查本机环境")
    try:
        plan = [] if args.one_shot else args.cuts
        report = inspect(args.video.resolve(), args.start, args.end, args.threshold,
                         plan, args.tolerance, args.beats, args.out_dir)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    # Windows 的管道可能使用 GBK。转义非 ASCII 字符，解析 JSON 后能还原表情和中文路径。
    print(json.dumps(report, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
