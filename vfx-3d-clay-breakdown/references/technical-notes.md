# 技术原理与 Windows / Blender 5.3.1 避坑笔记

## 1. 为什么看起来是电影级真 3D 白模，而不是“黑白滤镜”？
- **零 2D RGB 泄露**：白模亮度 100% 由 `MoGe-2` 预测的三维法线向量 `N` 和深度图 `D` 计算，完全不读取原画面的灰度或色彩。
- **三点摄影棚包裹光 MatCap**：主光采用半兰伯特包裹光（Wrap Diffuse）保证暗部过渡柔顺，配合柔和冷补光、菲涅耳轮廓逆光和受控的 Blinn-Phong 陶瓷/微金属高光。
- **三尺度深度环境光遮蔽（SSAO / Cavity）**：直接在对数深度图上按 `0.45% / 1.6% / 4.2%` 画面宽度的三个半径做 8 方向遮蔽采样，精确勾勒衣物褶皱、头盔凹槽、岩石裂缝与宇航服关节阴影。
- **曲率凸棱高光与凹陷压暗**：对法线 `Nx, Ny` 求 Sobel 散度 `div(N)`，凸起棱角微微提亮，凹陷折缝适度压深，雕塑立体感拉满。
- **独立视口渐变背景**：天空或深空等无效深度区域（`~mask` 软羽化）单独填充高级三维软件视口渐变背景（`ice` 用冷灰亮渐变，`cosmic` 用深空炭蓝渐变），彻底摆脱真实画面杂乱噪点干扰。

## 2. 世界坐标锁定 3D 三维线框
- OpenCV 像素点反投影到相机坐标 `P_c = [(u-cx)/fx * z, (v-cy)/fy * z, z]`。
- 利用 `Depth-Anything-3` 解算并经过 `Slerp + CubicSpline + Savitzky-Golay` 平滑的 `R_wc[t], cam_pos[t]` 变换到统一世界坐标 `P_w = R_wc @ P_c + cam_pos`。
- 根据世界空间法线绝对值 `|N_w|^4` 做三平面（YZ / XZ / XY）加权混合，避免斜坡和侧面拉伸。
- 利用屏幕空间偏导数 `|dP/dx| + |dP/dy|` 自动控制线宽恒定约 `0.8–1.0 px`，并在三档八度尺度间混合 LOD，近景精细贴合细节、远景舒展不糊成一片，且在深度阶跃处自动断线防止跨物体乱连。

## 3. OpenCV ↔ Blender 坐标系无镜像变换
- OpenCV 世界系：`+X右, +Y下, +Z前`
- Blender 世界系：`+X右, +Y前, +Z上`
- 正交无镜像旋转矩阵：
  `R_CV_TO_BL = [[1, 0, 0], [0, 0, 1], [0, -1, 0]]`
- 相机朝向修正：`R_bl_cam = R_CV_TO_BL @ R_wc @ diag(1, -1, -1)`
- 导出 OBJ 时已提前变换到 Blender 世界坐标，在 Blender 导入时使用 `forward_axis='Y', up_axis='Z'` 避免重复旋转。

## 4. 关键避坑清单
1. **OpenCV Windows 中文路径**：`cv2.imread` / `cv2.imwrite` 遇到含中文字符的目录路径会直接失败。脚本内统一使用 `PIL.Image.open` / `Image.fromarray(...).save` 读写图片。
2. **HuggingFace 权重最新地址**：`MoGe-2` 官方权重在 `microsoft/moge-2-vitl-normal`（旧 `Ruicheng/` 路径已 404）；`Depth-Anything-3` 使用 `depth-anything/da3-base`。
3. **Depth-Anything-3 依赖精简**：克隆后 `--no-deps -e` 安装；Windows 上跳过 `xformers`、`gsplat`、`open3d`、`pycolmap`；如 `utils/export/__init__.py` 顶层强制 `from .colmap import ...` 报错，将其改为 `try...except ImportError` 即可。
4. **RTX 2060 6GB 显存安全线**：
   - `DA3` 一次 25 帧 @ `504` 会 OOM，自动回退到 16 关键帧 @ `392` 即可稳定解算（耗时约 65s）。
   - `MoGe-2 vitl-normal` @ `960×540`、`res-level=9` 峰值显存仅约 `2.8 GB`，均速约 `0.69s/帧`。
5. **扫光遮罩 `smoothstep` 方向坑**：自定义 `smoothstep(e0, e1, x)` 时若 `e0 > e1` 且写了 `max(e1 - e0, 1e-6)`，遮罩方向会反转！反向过渡必须写 `1.0 - smoothstep(lo, hi, x)`。
6. **FFmpeg Windows 中文标题坑**：避免在 `drawtext=fontfile='C:/Windows/Fonts/...'` 里纠结冒号转义，直接用 Python/PIL 预渲染 1920×44 顶部中文标题条 PNG，再用 `vstack` 拼上，零报错且抗锯齿更锐利。
7. **Blender 5.3.1 兼容**：
   - Cycles 强制 `compute_device_type = 'CUDA'` + `OPENIMAGEDENOISE`（**不要用 OPTIX**，在 RTX 2060 上易卡死）。
   - `bpy_prop_collection` 不支持带步长切片 `[::step]`，请用 `range(0, n, step)`。
   - `ShaderNodeWireframe` 开启 `use_pixel_size = True`（Size 约 `0.70–0.90`），拓扑线框在离轴俯瞰图和主视角里都清晰可见。
   - 渲染主相机视角前务必把 `Cam_Path_Visual` 和 `CamMark_*` 的 `hide_render` 设为 `True`，避免轨迹标记球挡在镜头正前方。
8. **Muse 媒体生成（Windows）**：不要使用 `--async`（Windows 下易报 `WORKER_EXITED`），改为同步运行并给足超时；长提示词使用 `--prompt-file`。
9. **低清素材与前景遮挡**：若源视频为重压缩 720p，直接重建深度容易发糊，可先按原运镜高清重绘至 1080p 再进流程；开阔无前风挡遮挡的外景（如山脊、海边坡道、窗外探出视角）通常比隔着前风挡反光拍摄的画面线框更锐利干净。
10. **音轨、水印与封面细节**：原视频若已自带合适配乐，直接通过 `ffmpeg` 保留音轨并检查未爆音，不必强制再生成 AI 配乐；角落细窄文字水印优先等比微裁边沿再无损还原画幅，避免涂抹残影；制作标题封面时，把斜向光刃放在主体后方，文字落在天空/留白处（浅底加柔和暗渐变衬底），并去掉 `1080P`、`4K`、`60fps` 等技术参数字样，同时保留一版纯净无字封面。
11. **长片先测前段与并发控内存**：超过 10 秒的视频可先重建前 5 秒深度出诊断图把关，再补齐后半段；并行渲染时若本机内存偏紧，优先用 2 进程而非 4 进程，避免换页降速或被系统终止。
