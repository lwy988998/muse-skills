---
name: vfx-3d-clay-breakdown
description: 对任意视频做像素级逐帧对齐的 3D 灰白素模（白模）+ 世界坐标锁定三维线框 + 扫光转场特效成片，并同步导出可旋转的 Blender 三维工程文件与左右对比验证视频。当用户要求做 3D 白模转场、VFX 幕后拆解、伪白模转实拍、线框扫光转场或把视频转成三维灰模与线框时激活。
---

# 逐帧精准对齐 3D 白模 + 三维线框扫光转场

把任意一镜到底（或连贯镜头）的视频，重建为 **100% 几何驱动、零 2D 色彩泄露** 的三维雕塑灰白素模（Sculpt Clay）与 **锁定在三维世界空间上的拓扑线框**，再用一道斜向炫光扫光线像素级无缝点燃成原画质成片，同时导出可在 Blender 5.3.1 里 360° 旋转查看的三维工程 `.blend`。

## 核心为什么震撼（绝非黑白滤镜）

1. **纯三维法线 + 多尺度深度光影**：白模完全由逐帧重建的三维表面法线（`MoGe-2`）、三尺度深度环境光遮蔽（Cavity/SSAO）与法线散度曲率凸棱高光着色，完全不混入原画面 RGB 色彩。
2. **光流时序稳像**：用 DIS 光流将相邻帧法线与深度对齐融合，消除单帧法线闪烁同时保持前景边缘锐利。
3. **世界锁定三维线框**：联合 `Depth-Anything-3` 解算的 3D 相机位姿，将每像素反投影到统一世界坐标系，计算三平面（Triplanar）多级 LOD 抗锯齿拓扑网格线，随镜头拉远自然透视缩放，严禁“贴纸式滑动”。
4. **像素级零穿帮扫光**：白模/线框与实拍成片共用同一帧像素坐标，斜向扫光线波前点亮三维线框与折痕，划过即还原为 100% 原画质成片，零跳帧、零错位。

原理细节与避坑要点见 [技术原理与避坑笔记](references/technical-notes.md)。

## 默认复用本机环境

- **Python GPU 环境**（需含 PyTorch CUDA、`MoGe`、`Depth-Anything-3`）：`<你的3D环境python路径>`（例如 `venv_3d\Scripts\python.exe`）
- **HuggingFace 权重缓存**（可选，建议放到空间充足的数据盘）：`$env:HF_HOME = '<你的HuggingFace缓存目录>'`
- **Blender 可执行文件**：`<你的Blender可执行文件路径>`（例如 `blender.exe` 或 `blender`）
- 若换到新机器，先用 `uv venv --python 3.12` 建环境并安装 GPU PyTorch、`microsoft/MoGe`、`ByteDance-Seed/Depth-Anything-3`（跳过 Windows 需编译的 `xformers`/`gsplat`/`flex-gemm`）。

## 主题配色（`--theme`）

| 主题名 | 适用题材 | 素模与背景氛围 | 扫光特效 |
| --- | --- | --- | --- |
| `ice` | 极寒、雪山、冰川、写实冷调户外 | 冷中性白模 + 亮冷灰视口天空渐变 | 冰青冷白扫光线 |
| `cosmic` | 星际穿越、太空、黑洞、科幻飞船 | 高质感冷银雕塑白模（微金属光泽）+ 深空炭蓝灰视口渐变 + **自动追踪重建 3D 卡冈图雅黑洞白模（事件视界核心球+球面经纬网+弯曲吸积盘轨道线框）** | 鎏金白炽核心 + 冰青波前线框扫光 |
| `warm` | 城市黄昏、日系夕阳、暖调人文 | 暖中性粘土灰模 + 柔和暖灰视口渐变 | 暖金白光扫光线 |

## 七步标准执行流程

设工作目录为 `<WORK>`，技能脚本目录为 `<SKILL_SCRIPTS>`（即当前技能安装目录下的 `scripts`，如 `~/.gemini/config/skills/vfx-3d-clay-breakdown/scripts`），原视频为 `<ORIG_VIDEO>`。

### 0. （可选）低清素材先高清重绘 & 边缘水印无痕微裁
- **低清素材高清化**：若原片分辨率偏低或压缩模糊（如 720p 重压缩），直接转白模容易丢失边缘细节。可先将原视频作为运镜与走位参考，交由视频模型重绘出高码率 `1080p` 实拍版（保持与原片一致的镜头轨迹和主体动作），再以高清版作为 `<ORIG_VIDEO>` 进入后续流程；原视频自带合适音乐时直接保留原音轨备用。
- **角落细窄水印去除**：若原片仅顶部/角落有一行细窄文字水印（例如高度占约 4%），优先**等比微裁该边沿**后再无损放回目标 `16:9`（如 `1920×1080`），比局部抹糊涂抹更干净、零残影，且不拉伸比例、不遮挡主体。

### 1. 抽取原视频全部帧并核对参数
```powershell
New-Item -ItemType Directory -Force -Path "<WORK>\recon\orig_frames","<WORK>\recon\da3_out","<WORK>\recon\moge_cache","<WORK>\renders","<WORK>\out" | Out-Null
ffmpeg -y -hide_banner -loglevel error -i "<ORIG_VIDEO>" -fps_mode passthrough "<WORK>\recon\orig_frames\frame_%04d.png"
ffprobe -v error -select_streams v:0 -show_entries stream=width,height,r_frame_rate,nb_frames,duration -of compact "<ORIG_VIDEO>"
```
记录精确分辨率、帧率 `FPS` 与总帧数 `N`。

### 2. 解算全程平滑 3D 相机轨迹（`Depth-Anything-3`）
```powershell
$env:HF_HOME = '<你的HuggingFace缓存目录>'
$env:PYTHONIOENCODING = 'utf-8'
& "<你的3D环境python路径>" "<SKILL_SCRIPTS>\solve_camera_da3.py" `
  --frames-dir "<WORK>\recon\orig_frames" `
  --out-dir "<WORK>\recon\da3_out"
```
确认输出 `summary.json` 中 `fov_x_deg` 全程稳定、相机位置轨迹平滑单调无突变（6GB 显存 OOM 会自动降到 16 关键帧 + 392 分辨率）。

### 3. 逐帧重建高精度 3D 法线/深度并导出 3 尺度 OBJ 网格（`MoGe-2`）
长片建议**两阶段推进**：先重建前 5 秒转场段并立刻进步骤 4 出诊断图把关，满意后再补齐后半段，避免浪费时间。
```powershell
& "<你的3D环境python路径>" "<SKILL_SCRIPTS>\run_moge_frames.py" `
  --frames-dir "<WORK>\recon\orig_frames" `
  --da3-npz "<WORK>\recon\da3_out\cam_poses.npz" `
  --out-dir "<WORK>\recon\moge_cache" `
  --res-level 9 --export-meshes
```
支持断点续跑；自动导出 `mesh_close.obj`、`mesh_mid.obj`、`mesh_wide.obj`（分别对应 15%、50%、90% 位置）。若为太空黑洞场景，追加 `--clean-cosmic` 自动剔除碎环，再由 `blackhole_3d.py` 倒序精准追踪并缓存 `recon\bh_track.npz`，在白模阶段与 Blender 工程里同步重建真正的 3D 黑洞实体。

### 4. 先出 6 帧诊断对比图 + 扫光预览图（强制目视把关！）
```powershell
& "<你的3D环境python路径>" "<SKILL_SCRIPTS>\render_clay_wire_vfx.py" `
  --frames-dir "<WORK>\recon\orig_frames" `
  --moge-dir "<WORK>\recon\moge_cache" `
  --da3-npz "<WORK>\recon\da3_out\cam_poses.npz" `
  --work-dir "<WORK>" `
  --theme cosmic --diagnostic --tag iter1
```
**必须目视检查** `<WORK>\renders\diag_6frames_iter1.jpg` 和 `wipe_preview_iter1.png`：
- 确认纯白模无任何 2D 色彩泄露、立体光影雕塑感强；
- 确认背景/天空/深空干净高级无杂块破洞；
- 确认三维线框纤细利落且贴合曲面、无粗青描边；
- 确认扫光方向正确（左下→右上推进）、辉光克制不遮主体。
有偏差先调参再重出 `iter2` 复核，满意后再进入全量渲染。

### 5. 并行全量渲染（纯实拍段轻量算对比线框 + 控内存并发）
按转场段帧数并行启动 `render_clay_wire_vfx.py --full --start <s> --end <e>`：一般机器用 **4 进程**；若本机内存偏紧，改用 **2 进程**并行更稳健，避免吃满内存。纯原片实拍后半段会自动直接复用原帧，仅在轻量分辨率（如 `960×540`）计算对比视频所需的白模线框，在保证零跳帧的同时大幅缩短渲染耗时。

### 6. 装配可旋转 Blender 5.3.1 三维工程与双视角证明图（可与步骤 5 并行）
```powershell
& "<你的Blender可执行文件路径>" --background `
  --python "<SKILL_SCRIPTS>\build_blender_scene.py" --python-exit-code 1 -- `
  --moge-dir "<WORK>\recon\moge_cache" `
  --da3-npz "<WORK>\recon\da3_out\cam_poses.npz" `
  --out-blend "<WORK>\场景_3D白模工程.blend" `
  --renders-dir "<WORK>\renders" `
  --theme cosmic
```
用 `read_file` 查看 `<WORK>\renders\00_blender_3d_proof.png`，确认主视角无遮挡、离轴俯瞰视角能看清多层三维地形与相机轨迹。

### 7. 封装成片、抽取终审图与参数校验
```powershell
& "<你的3D环境python路径>" "<SKILL_SCRIPTS>\finalize_and_review.py" `
  --work-dir "<WORK>" `
  --orig-video "<ORIG_VIDEO>" `
  --fps 24 `
  --main-name "主成片_3D白模转场.mp4" `
  --cmp-name "对比_原视频_vs_3D白模线框.mp4"
```
目视检查 `final_10frames_review.jpg`、`compare_4frames_review.jpg`、`00_blender_3d_proof.png`，并用 `ffprobe` 核实分辨率、帧率、时长与音轨完整无误。

### 8. 音轨处理（优先复用原视频音乐）与可选 AI 配乐
- **先查原视频音轨**：若原片已自带清晰且节奏贴合的背景音乐，直接保留并无损封装进主成片与对比片，无需重新生成配乐。
- **原音轨偏弱或无音乐时**：当原片音轨偏弱（如平均音量低于 `-18 dB`）或缺乏张力时，可在本地 GPU 上用 `facebook/musicgen-stereo-small`（32kHz 立体声，RTX 2060 约 25s/首）生成 3 版候选配乐，逐首试听挑选最佳一版，再按转场时间轴叠加：
  - 前半段白模/线框期：柔和高切滤镜铺陈配乐 + 克制节奏音效（如太空时钟滴答或极寒风声）+ 2.2s 轻盈空气掠过泛音；
  - 扫光爆发点（约 4.8s）：全频段敞开音乐高潮 + 低频 Sub Riser 与浑厚 Sub Boom 冲击；
  - 经 `loudnorm` 标准化到约 `-13.5 LUFS / -1.2 dB` 后，使用 `ffmpeg -c:v copy`（画面零重编码）无损替换进主成片与对比片。

### 9. （可选）导出双版高清封面（干净无参数字样）
如用户需要成片封面，优先从白模与实拍衔接最具冲击力的关键帧出发，同时导出两版：
- **纯净无字版**（PNG）：无任何文字、徽标或水印。
- **电影标题版**（JPG/PNG）：主副标题放在纯净天空或大面积留白区域，避开主体人物与核心光斑；半白模/半实拍封面的斜向扫光刃尽量落在主体后方或山脊线处，不横切主体；若文字落在较浅的白模底上，加一层柔和暗底渐变衬底提升对比度；**不要在封面上印 `1080P`、`4K`、`60fps` 等技术参数字样**。

## 最终验收清单
- [ ] `diag_6frames_*.jpg` 与 `wipe_preview_*.png` 已目视通过
- [ ] 主成片 10 帧抽帧图确认：纯白模 → 线框扫入 → 斜向扫光无缝咬合 → 完整原画质成片
- [ ] 对比片 4 帧抽帧图确认：标题清晰、左右同步、无黑帧/错位
- [ ] `00_blender_3d_proof.png` 确认真实三维深度与相机轨迹清晰无遮挡
- [ ] 两支成片 `ffprobe` 校验通过（含时长、分辨率、帧率、音轨；原片自带音乐时确认未丢失）
- [ ] 若要求导出封面：已目视检查纯净无字版与标题版均无遮挡主体、无 `1080P` 等多余参数字样
