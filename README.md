# Muse Skills 合集

个人整理与创作的 AI 视频创作、三维白模转场与协作技能（Agent Skills）合集，支持在 Codex、Antigravity 等兼容 `SKILL.md` 的助手中直接使用。

## 包含技能

| 技能 | 作用 | 主要依赖 |
| :--- | :--- | :--- |
| [`muse-director`](./muse-director) | **Muse 短片导演**：支持[按编号复拍](./muse-director/references/replicate.md)、混用画风与机位、提取[真实镜头感](./muse-director/references/camera.md)。共 60 条案例，含 52 条视频和 8 组图文，附 27 篇参考文档、52 张时间码拼图和本地核对/复盘脚本 | Python 3.11+（`review_clip.py` 另需 FFmpeg / FFprobe），实际出片时衔接 `muse-media` |
| [`muse-ship`](./muse-ship) | **Muse 账号舰队总览（`/muse-ship`）**：一键实时体检并汇总本机所有 Muse 账号的登录状态、免登凭证余期、文字/生图/生视频可用性、24 小时视频次数与冷却倒计时、剩余额度与代理绑定 | Python 3.9+；需先安装 [`muse-media`](https://github.com/towardsyoung/super-muse-skill) |
| [`tiwen`](./tiwen) | **追问澄清需求（`/tiwen`）**：在开工前先用日常大白话多轮追问关键细节，汇总确认单并等你点头后再执行，减少返工和理解偏差 | 无额外依赖 |
| [`vfx-3d-clay-breakdown`](./vfx-3d-clay-breakdown) | **3D 白模 + 三维线框扫光转场**：对任意视频做像素级逐帧对齐的三维灰白素模、世界坐标锁定拓扑线框与扫光转实拍成片，同时导出可旋转的 Blender 三维工程、左右对比验证片与双版干净封面 | GPU PyTorch、`MoGe-2`、`Depth-Anything-3`、Blender、FFmpeg |

## 目录结构

```text
muse-skills/
├── muse-director/
│   ├── SKILL.md
│   ├── agents/openai.yaml
│   ├── references/
│   │   ├── *.md                 # 导演、运镜、光色、分镜、复拍表与样片详解
│   │   ├── sources.json         # 已收录样片内容摘要登记表
│   │   └── frames/*.jpg         # 52 张带时间码的抽帧拼图（学习复拍参照）
│   └── scripts/
│       ├── library_changes.py   # 离线核对索引与路由覆盖，或核对本地样片变化
│       └── review_clip.py       # FFmpeg 预览与切点核对（含朝向识别与 --out-dir）
├── muse-ship/
│   ├── SKILL.md
│   └── scripts/
│       └── muse_ship.py         # 并发刷新并汇总本机 Muse 多账号状态
├── tiwen/
│   └── SKILL.md                 # 需求澄清多轮追问工作流
└── vfx-3d-clay-breakdown/
    ├── SKILL.md
    ├── references/
    │   └── technical-notes.md   # 原理说明与 Windows / Blender 避坑笔记
    └── scripts/                 # 相机解算、逐帧法线深度、白模渲染与 Blender 装配脚本
```

## 安装方式

将需要的技能文件夹复制到你的助手技能目录即可：

### Antigravity

```powershell
# 示例：安装到用户全局技能目录
foreach ($s in 'muse-director', 'muse-ship', 'tiwen', 'vfx-3d-clay-breakdown') {
    Copy-Item -Recurse ".\$s" "$env:USERPROFILE\.gemini\config\skills\$s"
}
```

### Codex

```powershell
# 示例：安装到 Codex 技能目录（若设置了 CODEX_HOME 则优先使用 $env:CODEX_HOME）
$codexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { "$env:USERPROFILE\.codex" }
foreach ($s in 'muse-director', 'muse-ship', 'tiwen', 'vfx-3d-clay-breakdown') {
    Copy-Item -Recurse ".\$s" "$codexHome\skills\$s"
}
```

## 使用示例

- **`tiwen`**
  - 「`/tiwen` 我想做一个 30 秒的校园宣传短片，先问清楚再开工。」
- **`muse-director`**
  - 「用 `muse-director` 借第 21 条的粉裙造型，按第 19 条三镜拍第 08 条的回眸，写 10 秒海边短片的纯文字提示词。」
  - 「保留刚才的侧跟，按第 36 条的半写实画风，借 53B 的走跑节奏和第 52 条的逆光发丝，写 8 秒车站重逢。」
  - 「只借第 60 条后半镜，换成毕业生走上台，最后把焦点留给第一排的家长。10 秒一镜，只给提示词。」
- **`vfx-3d-clay-breakdown`**
  - 「把这段 10 秒山地车速降视频做成像素级 3D 白模 + 世界锁定三维线框扫光转场，保留原视频音乐，再导出一版无字封面和标题封面。」
- **`muse-ship`**
  - 直接输入 `/muse-ship`（默认在线并发刷新空闲账号额度与状态，跳过忙碌账号）。
  - 也可手动运行脚本：
    ```powershell
    python "<muse-ship安装目录>/scripts/muse_ship.py"          # 实时在线刷新
    python "<muse-ship安装目录>/scripts/muse_ship.py" --fast   # 仅读取本地缓存
    python "<muse-ship安装目录>/scripts/muse_ship.py" --check  # 登录态巡检 + 实时额度
    python "<muse-ship安装目录>/scripts/muse_ship.py" --format json
    ```

## 核对样片库

在仓库根目录运行以下命令可检查 60 条案例的来源登记、索引、复拍表、详解、抽帧和 `SKILL.md` 路由是否配套。无需原视频或 Muse 账号。

```powershell
python -B .\muse-director\scripts\library_changes.py --check-index
```

按编号创作只需技能内的文字和时间码拼图。第 56 条仅能核对开头约 10.83 秒，第 58 条原图近黑，提供独立的情绪改写。要检查本地新增素材，见[核对素材变化](./muse-director/references/library.md)。

## 前置依赖与说明

- 本仓库**不包含**任何账号凭证、Cookie、代理信息、个人电脑路径或生成媒体文件。
- `muse-ship` 运行时默认读取 `~/.agents/skills/muse-media/scripts`（来自第三方开源项目 [towardsyoung/super-muse-skill](https://github.com/towardsyoung/super-muse-skill)）与 `~/.muse-media` 状态目录；`muse-director` 在需要调用本机出片时也衔接同一执行器。
- `vfx-3d-clay-breakdown` 需自行准备 Python 3.12 GPU 环境（含 PyTorch CUDA、`MoGe`、`Depth-Anything-3`）与 Blender；模型缓存路径通过环境变量 `HF_HOME` 配置。
- `muse-director/references/frames/` 中的 52 张时间码拼图仅用于构图、运镜、光色与切镜节奏的学习复拍参考；原作品版权归各自原作者所有。

## 许可

代码与原创文档遵循 [MIT License](./LICENSE)。第三方样片截图与引用链接版权归各自原作者所有。
