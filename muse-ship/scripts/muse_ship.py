#!/usr/bin/env python3
"""muse_ship.py — 一键调查本机所有 Muse 账号的详细状态、凭证余期、视频冷却与额度。

默认模式（快速只读）：秒级读取 `~/.muse-media` 状态与锁状态，不抢占正在生成任务的账号。
可选模式：
  --check       对所有空闲且已启用的账号做一次无头登录态巡检与自动续期
  --live-quota  对所有空闲且已登录的账号在线刷新一次最新额度
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
import sys
import time
from typing import Any, Dict, List, Optional

MUSE_MEDIA_SCRIPTS = os.path.expanduser(r"~/.agents/skills/muse-media/scripts")
if os.path.isdir(MUSE_MEDIA_SCRIPTS) and MUSE_MEDIA_SCRIPTS not in sys.path:
    sys.path.insert(0, MUSE_MEDIA_SCRIPTS)

try:
    from lib.config import AppConfig, detect_browser
    from lib.driver import check_profile_health, query_profile_quota
    from lib.profiles import ProfileStore
except ImportError as exc:
    sys.stdout.write(
        json.dumps(
            {
                "ok": False,
                "error_code": "MISSING_MUSE_MEDIA",
                "error": f"未能导入 muse-media 底层模块（{MUSE_MEDIA_SCRIPTS}）: {exc}",
            },
            ensure_ascii=False,
        )
        + "\n"
    )
    sys.exit(1)


def _log(msg: str) -> None:
    ts = time.strftime("%H:%M:%S", time.localtime())
    sys.stderr.write(f"[{ts}] {msg}\n")
    sys.stderr.flush()


def _fmt_time(ts: Optional[float]) -> str:
    if not ts or ts <= 0:
        return "无"
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))


def _fmt_left(ts: Optional[float], now: float) -> str:
    if not ts or ts <= 0:
        return "无"
    diff = int(ts - now)
    if diff <= 0:
        return "已过期"
    days, rem = divmod(diff, 86400)
    hours, rem = divmod(rem, 3600)
    mins = rem // 60
    if days > 0:
        return f"剩 {days} 天 {hours} 小时"
    if hours > 0:
        return f"剩 {hours} 小时 {mins} 分钟"
    return f"剩 {mins} 分钟"


def _fmt_duration(seconds: int) -> str:
    if seconds <= 0:
        return "0 分钟"
    hours, rem = divmod(seconds, 3600)
    mins = rem // 60
    if hours > 0:
        return f"{hours} 小时 {mins} 分钟"
    return f"{mins} 分钟"


def _short_reason(text: str, limit: int = 80) -> str:
    s = " ".join((text or "").split())
    if len(s) <= limit:
        return s
    return s[:limit] + "…"


def _build_report(store: ProfileStore, now: float) -> Dict[str, Any]:
    raw_profiles = store.list_profiles()
    accounts: List[Dict[str, Any]] = []
    warnings: List[str] = []

    healthy_count = 0
    invalid_count = 0
    disabled_count = 0
    busy_count = 0
    video_ready_count = 0
    video_cooling_count = 0
    total_video_24h = 0

    for p in raw_profiles:
        name = p["name"]
        enabled = bool(p.get("enabled"))
        auth_ok = p.get("auth_ok")
        busy = bool(p.get("busy"))
        cd_left = int(p.get("video_cooldown_left") or 0)
        cd_until = p.get("video_cooldown_until")
        vid_24h = int(p.get("video_24h_count") or 0)
        total_video_24h += vid_24h

        if not enabled:
            disabled_count += 1
        if busy:
            busy_count += 1
        if auth_ok is True and enabled:
            healthy_count += 1
            if cd_left > 0:
                video_cooling_count += 1
            else:
                video_ready_count += 1
        elif auth_ok is False and enabled:
            invalid_count += 1

        quota = p.get("quota") or {}
        if quota.get("found"):
            quota_summary = {
                "plan": quota.get("plan") or "未知",
                "weekly_reset": quota.get("weekly_reset") or "未知",
                "weekly_used_pct": quota.get("weekly_used_pct"),
                "extra_left": quota.get("extra_left") or "无",
                "extra_expires": "从不过期" if quota.get("extra_expires") == "never" else (quota.get("extra_expires") or "未知"),
                "checked_at": _fmt_time(quota.get("checked_at")),
            }
        else:
            quota_summary = None

        text_and_image_ok = bool(enabled and auth_ok is True)
        video_ok = bool(enabled and auth_ok is True and cd_left <= 0)

        if not enabled:
            status_label = "已禁用"
        elif auth_ok is False:
            status_label = "未登录/失效"
            warnings.append(f"账号 {name} 当前未登录或已失效，需要重新登录。")
        elif auth_ok is None:
            status_label = "待巡检"
            warnings.append(f"账号 {name} 状态尚未确认，建议执行在线巡检。")
        elif busy:
            status_label = "忙碌中"
        elif cd_left > 0:
            status_label = "视频冷却中（文字/生图正常）"
            warnings.append(f"账号 {name} 视频冷却中，预计 {_fmt_time(cd_until)}（约 {_fmt_duration(cd_left)}后）恢复，文字和生图不受影响。")
        else:
            status_label = "正常空闲"

        proxy = p.get("proxy")
        proxy_str = proxy.get("server") if isinstance(proxy, dict) and proxy.get("server") else "直连"

        note_raw = str(p.get("note") or "")
        if "意外退出" in note_raw:
            note_display = "上次浏览器异常退出（需留意或重测）"
        else:
            note_display = _short_reason(note_raw, 60)

        accounts.append(
            {
                "name": name,
                "status": status_label,
                "enabled": enabled,
                "auth_ok": auth_ok,
                "busy": busy,
                "text_and_image_ok": text_and_image_ok,
                "video_ok": video_ok,
                "one_tap_ready": bool(p.get("one_tap_ready")),
                "proxy": proxy_str,
                "use_count": int(p.get("use_count") or 0),
                "video_24h_count": vid_24h,
                "video_cooldown_left": cd_left,
                "video_cooldown_left_text": _fmt_duration(cd_left) if cd_left > 0 else "无",
                "video_cooldown_until": _fmt_time(cd_until) if cd_left > 0 else "无",
                "video_cooldown_reason": _short_reason(p.get("video_cooldown_reason") or "", 100),
                "session_left": _fmt_left(p.get("sess_expires_at"), now),
                "onetap_left": _fmt_left(p.get("onetap_expires_at"), now),
                "last_used": _fmt_time(p.get("last_used")),
                "last_checked": _fmt_time(p.get("last_checked")),
                "quota": quota_summary,
                "note": note_display,
            }
        )

    return {
        "ok": True,
        "checked_at": _fmt_time(now),
        "summary": {
            "total": len(raw_profiles),
            "healthy": healthy_count,
            "invalid": invalid_count,
            "disabled": disabled_count,
            "busy": busy_count,
            "video_ready": video_ready_count,
            "video_cooling": video_cooling_count,
            "total_video_24h": total_video_24h,
        },
        "accounts": accounts,
        "warnings": warnings,
    }


def _render_markdown(report: Dict[str, Any], live_mode: bool = True, skipped_busy: Optional[List[str]] = None) -> str:
    s = report["summary"]
    mode_tag = "实时在线刷新" if live_mode else "本地快速缓存"
    lines = [
        f"### Muse 账号舰队体检报告（{report['checked_at']} · {mode_tag}）",
        "",
        f"- **账号总数**：{s['total']} 个（健康可用 **{s['healthy']}** 个 · 失效 **{s['invalid']}** 个 · 禁用 {s['disabled']} 个 · 忙碌 {s['busy']} 个）",
        f"- **视频通道**：立即可用 **{s['video_ready']}** 个 · 冷却中 **{s['video_cooling']}** 个 · 近 24 小时合计已生成 **{s['total_video_24h']}** 条",
        "",
        "| 账号 | 当前状态 | 文字/生图 | 视频 | 24h 视频 | 剩余额度 | 免登凭证 | 代理 | 最近使用 |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for a in report["accounts"]:
        ti = "可用" if a["text_and_image_ok"] else "不可用"
        vd = "可用" if a["video_ok"] else ("冷却中" if a["video_cooldown_left"] > 0 else "不可用")
        if a["quota"]:
            q = a["quota"]
            used = f"周已用 {q['weekly_used_pct']}%" if q["weekly_used_pct"] is not None else "周限额未知"
            q_str = f"{q['plan']} · {used} · {q['extra_left']}（{q['extra_expires']}）"
        else:
            q_str = "暂未查到"
        ot = f"有效（{a['onetap_left']}）" if a["one_tap_ready"] else "未就绪"
        lines.append(
            f"| `{a['name']}` | {a['status']} | {ti} | {vd} | {a['video_24h_count']} 条 | {q_str} | {ot} | {a['proxy']} | {a['last_used']} |"
        )

    if skipped_busy:
        lines.append("")
        lines.append(f"- **忙碌跳过**：{', '.join(skipped_busy)}（正在执行任务，已保留本地最新记录，未抢占）")

    if report["warnings"]:
        lines.append("")
        lines.append("**提醒事项**：")
        for w in report["warnings"]:
            lines.append(f"- {w}")

    return "\n".join(lines)


def _refresh_one_account(cfg: AppConfig, store: ProfileStore, name: str, do_check: bool, do_quota: bool) -> Dict[str, Any]:
    """对单个空闲账号执行在线登录态核验 / 实时额度刷新。"""
    res: Dict[str, Any] = {"name": name, "ok": True}
    if do_check:
        try:
            check_profile_health(cfg, store, name, wake_vm=False, log_fn=lambda m: _log(f"[{name}] {m}"))
        except Exception as exc:
            res["check_error"] = str(exc)
            res["ok"] = False
    if do_quota:
        # 若刚刚 check 后发现仍已登录，则刷新实时额度
        cur = store.get_profile(name) or {}
        if cur.get("auth_ok") is True or not do_check:
            try:
                query_profile_quota(cfg, store, name, log_fn=lambda m: _log(f"[{name}] {m}"))
            except Exception as exc:
                res["quota_error"] = str(exc)
                res["ok"] = False
    return res


def main() -> int:
    parser = argparse.ArgumentParser(description="一键实时调查本机所有 Muse 账号详细状态")
    parser.add_argument("--fast", action="store_true", help="仅读取本地缓存（不联网打开浏览器）")
    parser.add_argument("--check", action="store_true", help="同时执行在线登录态巡检与自动续期")
    parser.add_argument("--live-quota", action="store_true", help="强制开启实时额度刷新（默认已开启）")
    parser.add_argument("--workers", type=int, default=3, help="在线并发刷新数量（默认 3）")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown", help="输出格式（默认 markdown）")
    parser.add_argument("--home", help="状态根目录（默认 ~/.muse-media）")
    parser.add_argument("--browser", help="指定浏览器路径")
    args = parser.parse_args()

    cfg = AppConfig(browser_path=detect_browser(args.browser))
    if args.home:
        cfg.home_dir = os.path.abspath(os.path.expanduser(args.home))
    cfg.ensure_dirs()
    store = ProfileStore(cfg)

    live_mode = not args.fast
    do_quota = live_mode or args.live_quota
    do_check = bool(args.check)
    skipped_busy: List[str] = []

    if live_mode and (do_quota or do_check):
        targets: List[str] = []
        for p in store.list_profiles():
            if not p.get("enabled"):
                continue
            if p.get("busy"):
                skipped_busy.append(p["name"])
                continue
            if p.get("auth_ok") is False and not do_check:
                continue
            targets.append(p["name"])

        if targets:
            _log(f"开始实时刷新 {len(targets)} 个空闲账号（并发={max(1, min(args.workers, 4))}）...")
            with ThreadPoolExecutor(max_workers=max(1, min(args.workers, 4))) as pool:
                futs = {
                    pool.submit(_refresh_one_account, cfg, store, name, do_check, do_quota): name
                    for name in targets
                }
                for fut in as_completed(futs):
                    r = fut.result()
                    if not r.get("ok"):
                        _log(f"刷新 '{r['name']}' 异常: {r.get('check_error') or r.get('quota_error')}")

    report = _build_report(store, time.time())
    report["live_mode"] = live_mode
    report["skipped_busy"] = skipped_busy
    if args.format == "json":
        sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    else:
        sys.stdout.write(_render_markdown(report, live_mode=live_mode, skipped_busy=skipped_busy) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
