---
name: muse-ship
description: >
  当用户输入 `/muse-ship` 或要求查看、体检、管理所有本机 Muse 账号的详细情况（登录状态、免登凭证余期、文字/生图/生视频可用性、24h 视频次数与冷却倒计时、剩余词元额度、代理绑定）时激活。
---

# Muse 账号舰队总览（`/muse-ship`）

每次用户输入 `/muse-ship`，立刻运行下面的脚本，把本机所有 Muse 账号的详细状态整理成简洁易懂的简体中文报告展示给用户。

- **脚本路径**：当前技能目录下的 `scripts/muse_ship.py`（常见安装位置如 `~/.gemini/config/skills/muse-ship/scripts/muse_ship.py`）
- **默认行为**：**默认实时在线刷新**所有空闲且已登录账号的最新状态与额度（3 路并发，自动跳过忙碌中的账号，绝不打扰正在生成的任务）。
- **可选参数**：
  - `--fast`：仅秒读本地缓存（不联网打开浏览器）。
  - `--check`：额外执行登录态核验与自动续期。

## 标准执行方式

```powershell
# 实时在线刷新所有空闲账号的详细状态与额度（默认 Markdown 表格）
python "<muse-ship安装目录>/scripts/muse_ship.py"

# 仅快速读取本地缓存
python "<muse-ship安装目录>/scripts/muse_ship.py" --fast

# 同步做登录态核验 + 刷新实时额度
python "<muse-ship安装目录>/scripts/muse_ship.py" --check

# 需要机器可读结果时使用 JSON
python "<muse-ship安装目录>/scripts/muse_ship.py" --format json
```

## 给用户的回复要求

1. 直接把查到的**账号总数、可用数、视频冷却数、近 24 小时总出片量**和**账号明细表**用日常简体中文展示出来。
2. 清楚区分：**哪些账号现在能立刻用于文字/生图**、**哪些账号现在能立刻出视频**、**哪些账号已失效或冷却中**。
3. 如果发现有未登录/失效的账号，或者用户想继续加账号/查实时额度/解除冷却，顺手问一句要不要我立刻帮他弹窗登录或执行对应操作（复用 `muse-media` 的 `profile login` / `profile clear-cooldown` / `profile set-proxy`）。
