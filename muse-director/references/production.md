# 生成和验片

## 路线与授权

- 只要同款词、策划、拆解时，交付正文即可。样片目录是分析材料。对方明确要上传某个素材给指定平台做参考，才随生成任务发送该素材。不要整目录上传，也不要默认把样片本身作为视频输入。
- **Shotlab**。样片 04 的自述和 19 的录屏使用了 Musee 这个名称。若用户指定 Shotlab，按实际界面选择可用模型和参考方式，区分图像节点与视频节点，分别放静帧词和动态词。如果入口、权限或模型缺失，明确说明。不要自行换成其他服务。
- **本机 Muse**。用户要在本机用 Muse 生成时，读同级 `muse-media/SKILL.md` 和必要的 `references/prompting-and-params.md`，用该技能现有执行器。它调用 muse.ai。没有证据证明这与 Shotlab 的 Musee 是同一后端。只写提示词、分析或本地验片不需要登录。
- 不要从视频里的额度、价格或作者“直出”描述推断本次条件。区分计划中的镜头数、提交次数和最终剪辑段数。用户要一次直出就按一次设计，说明复杂多镜可能漏拍。不得自动扩成多轮付费试片。

## 本机输入对照

以已装的 `muse_media.py video --help` 和实际提示词组装逻辑为准。下表用于避免正文和调用参数相互抵消。

| 需求 | 处理 |
|---|---|
| 文生 | `--mode auto`，不带 `--ref`，正文不写“参照上次”“沿用图一”。把外观和第一帧构图写全。 |
| 单张图片 | 本机执行器会附加“以该图为起始帧”的要求。正脸照起拍却想从背后开始时，可用匹配的背影起始图加身份参考图，或经用户同意先制作起始图。只想要文字就给出配图条件。不要让相互冲突的指令一起提交。 |
| 两图及以上 | 每个文件单独一次 `--ref`，按同类出现顺序编号。纯多图用 `@Image1`、`@Image2` 逐一指定用途，本机执行器会要求按正文分工。未说明时默认第一张作主要起始画面。例如“@Image1 只定人物外观，@Image2 定背影开场构图与光线”。可自行排序，编号随文件顺序调整。意图能否落实需验片。 |
| 仅学习视频节奏 | 优先抽取节奏后重新写文字。明确要带视频参考时用 `auto` 并限定 `@Video1` 只提供哪些运动和切点。就地修改原视频用 `edit`，从末帧往后拍用 `extend`。这两种都需要真实视频输入。 |
| 时间与画幅 | 本机脚本接受 4–30 的整数秒。画幅从 `16:9`、`9:16`、`21:9`、`4:3`、`3:4`、`1:1` 选择。显式传时长和画幅。小数秒可用于镜头内部的节拍。短于下限的素材先拍足再截取，超过上限时按场景拆段。不得静默截短整片。 |
| Markdown 策划 | 策划文件可含多镜和验收说明。调用时只把本次任务的可粘贴正文保存为 UTF-8 纯文本，使用 `--prompt-file` 读取。不要把整份计划当参考图片或把剪辑备注发给模型。 |

提交前对照最终文件顺序逐项检查。无附件时删掉所有引用词和编号。单图若为 [多视角定妆拼版](character-sheet.md)，而用户要实景开场，先解决首帧冲突。图、视频混用时各自从 1 编起。当前本机驱动限制为最多 10 个参考文件、每个不超过 40 MiB、总计不超过 100 MiB、单个参考视频不超过 120 秒。超限先移除无关参考，需裁剪时保留原件。驱动更新后按实际限制执行。

音频方案单列。默认写无声。需新增声音时按用户要求与可用的 Sound 工具流程另行处理。需要对齐现有音轨时只使用用户提供或授权访问的素材。

### 调用顺序

1. 仅当需要出片时核对生成端、素材和用户指定的数量。需要时用 `muse-media` 的 `doctor` 做自检。当前工作目录新建本次任务独立目录保存提示词和输出。每个镜头组用明显的不同文件名，避免覆盖。
2. 例如已在当前制作目录保存 `shot-01.txt`，内容要求 10 秒横版文生，且用户已要求实际生成时，可在 PowerShell 运行下列命令。其他镜头按实际参数调整。生成素材来自用户授权的参考文件时逐个追加 `--ref`。

```powershell
$driver = '<muse-media安装目录>\scripts\muse_media.py' # 例如 ~/.agents/skills/muse-media/scripts/muse_media.py
$promptFile = (Get-Item -LiteralPath '.\shot-01.txt').FullName
$outputFile = Join-Path $PWD 'shot-01.mp4'
if (Test-Path -LiteralPath $outputFile) { throw '请为新版本使用独立输出路径' }
python $driver video --mode auto --prompt-file $promptFile --ratio 16:9 --duration 10 --output $outputFile
```

3. 检查返回的 `ok`、`path`、实际文件。若使用 `--async`，拿到 `job_id` 后用原执行器查询或等待该任务，确认实际结果再交付。任务状态不明时先核查，避免重复提交。失败时区分提交前失败和已受理未下载。沿用本次授权的账号和网络配置，不复用上一次临时放行。
4. 长片按创作意图选择独立多镜剪辑或连续续拍。独立组镜每段重复相同的外观和光向，用相邻动作接切。续拍核对末帧与新段开头有无重复。目标是成片且已获相应授权时，完成选段、组接、时长与画幅复核后交付文件。

## 本地复盘工具

随技能附带的 [review_clip.py](../scripts/review_clip.py) 只依赖 Python 标准库和本机 FFmpeg、FFprobe。默认在临时目录写 5×4 预览图，可用 `--out-dir <目录>` 直接存到当前复盘目录；指定切镜计划时另写切点对照图。报告会同时给出编码尺寸（`width`/`height`）、旋转角度（`rotation`）和实际显示宽高与朝向（`display_width`/`display_height`/`orientation`）。标准输出为 JSON，无需访问平台。以下命令可检查上例生成的文件，或将路径替换为用户指定的本地视频。

```powershell
$review = '<muse-director安装目录>\scripts\review_clip.py' # 例如 Join-Path $env:CODEX_HOME 'skills\muse-director\scripts\review_clip.py'
$clip = Get-Item -LiteralPath '.\shot-01.mp4' -ErrorAction Stop
$report = python $review $clip.FullName | ConvertFrom-Json
$report.preview
$report.candidate_changes_seconds
```

默认检查整片。若有第 19 条的原始录屏，可在 `$clip.FullName` 后加 `--start 74 --end 78`，查看一图三镜的文字。务必打开 `preview` 对照 `approx_seconds_by_row` 读图。需要读屏幕小字时，从原片取单帧，避免放大缩略图。

```powershell
$frame = Join-Path $env:TEMP ("muse-" + [guid]::NewGuid().ToString("N") + ".png")
ffmpeg -nostdin -v error -ss 2 -i $clip.FullName -frames:v 1 $frame
$frame
```

- `candidate_changes_seconds` 是相对原片起点的候选时间。默认阈值 0.18，相邻 0.08 秒内的连续突变合并。暗场漏切可尝试 `--threshold 0.10`，快速手持误报过多时提高。看候选时间前后各半秒，保留同一空间的闪光和遮挡。时间网格会漏掉快速插镜，必要时分段重看。
- `audio_stream` 只表示有无音轨。未听辨声音时，不能声称片中用了具体音效、台词或音乐。需要时另行核查。
- 核对源文件与成片的实测宽高、帧率和时长。自带旋转信息的文件还要检查实际显示方向。检查首帧、变化点两侧和结尾。只在确实看过画面后评价主体、运动与衔接。

### 切点核对

有明确的硬切时间时，用 `--cuts` 代替普通预览命令。连续一镜用 `--one-shot`。两种模式都解码整条选定的视频流、遇解码错误停止，不配合 `--start` 或 `--end`。另行检查音轨。以下以第 19 条的两次计划切换为例。

```powershell
$review = '<muse-director安装目录>\scripts\review_clip.py' # 例如 Join-Path $env:CODEX_HOME 'skills\muse-director\scripts\review_clip.py'
$clip = Get-Item -LiteralPath '.\shot-01.mp4' -ErrorAction Stop
$report = python $review $clip.FullName --cuts 3.5 7 --beats 7 --threshold 0.13 | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw '无法完成视频核对' }
$report.cut_checks
$report.beat_checks
$report.unmatched_candidates
$report.sheet_frames
$report.cut_sheet
```

- 看 `cut_checks`。按顺序一对一匹配，优先匹配更多计划点，再选总时间差小的组合。默认容差 0.25 秒，可设 `--tolerance 0.10`。时间单位为秒。正的 `offset` 表示候选晚于计划，负值表示较早。空值表示容差内没有配到候选，仍会在计划时间抽帧。
- 需要核对表演时加 `--beats`，如第 08 条改用 `--one-shot --beats 6 8 9.5`。每个动作点返回最接近前 0.3 秒、该时刻、后 0.3 秒的三帧，靠近片端可能重复。它们不会计为计划切点。打开 `cut_sheet` 判断肩膀何时转、眼神何时到、笑是否晚于对视，工具本身不判断表情。
- 按 `sheet_frames` 从左到右、从上到下找帧，编号从 0 开始。图中含首尾各两帧、切点两侧、动作采样和前六个额外候选的相邻帧。重合帧只放一次。用 `cut_checks` 和 `beat_checks` 内的 `frames` 对应到帧号。时间戳来自解码帧，不能拿平均帧率反推变帧率视频的帧号。
- `unmatched_candidates` 列全额外变化。一镜到底的变化全列在这里。对可疑位置再用普通模式分段看，例如 `--start 6.5 --end 7.5`。闪光和遮挡可能误报，慢转场可能漏报。无候选也要看完整预览和关键动作。切点命中不能证明表演正确。
- 将实测结果与目标分开写，例如“计划 7 秒切近，实际候选 7.083 秒。左手在切前提前抬起，建议在抬手前切换”。能用已有片段修正就先剪，保留原片，导出后重测。

### 发现偏差后

| 成片问题 | 首选修改 |
|---|---|
| 出洞像白闪换景 | 让同一条窗沿贯穿亮度变化，保留近处岩壁退出的路径，写清曝光回收后才看见远景。 |
| 穿窗突然跳到航拍 | 在两阶段之间增加一秒并行运动，让车身从一侧退场，地面目标逐渐缩小。 |
| 回头太早、贴脸 | 开始阶段始终给后脑和背包，给一次停步信号。摄影者同步停下，写明结尾仍要看见膝盖或腰部。 |
| 换手或换脸 | 减少同时动作，注明人物自身左右和道具接触点。先看切点两侧，必要时前移剪点避开错误。 |
| 镜头缺失或长短不准 | 先用已有素材修剪、重排。缺必要镜头时仅定位要补的段落，在授权范围内处理。 |
| 比例出错 | 查正文、参数和参考图构图是否一致。无法无损改幅时说明裁切对主体的影响，避免拉伸。 |
