# 从分镜到成片

项目清单来自用户提供的《大部分人用 Muse 做视频，其实只发挥了 10% 的实力》。标题里的百分比没有测量依据。按样片编号查[案例索引](samples.md)，要跨段接动作、做产品展示或反转短片，查[分镜设计](directing.md)。本页用于安排多段制作、剪辑与查找项目出处。

## 先判断哪一步需要做

- 只写提示词或分镜，交付到用户要求的阶段。只有明确要出片时才调用生成工具。已经有素材就先看片，能用现有片段剪出目标时不重复生成。
- 一句话确定观众先看到什么，哪个动作改变画面，最后留下什么。按目标时长安排成片时间线，给每个镜头写清景别、动作开始与结束、接下一个镜头的依据。跨镜固定衣服、道具的手别、主光方向和运动方向。
- 区分成片镜头、生成任务和后期操作。连续空间里的动作可以一镜完成。同一人换机位可用[一图三镜](storyboard.md)。换地点、换主体或需要精确控制剪点时，按段规划。用户要求一次直出时，把分段写进一份提示词，保持一次提交。
- 生成前单列参考图的任务和用途。给模型的正文只写本次画面，仓库链接、剪辑备注和未附带的图片编号都留在策划里。按[生成和验片](production.md)执行。
- 收片后把实际可用区间填回时间线，记录每一段的文件名、素材入点和出点、成片起止、切镜理由。先看切点前后的手和道具，重复动作只留一遍。少了必要镜头时先找替代素材，额外生成要符合用户授权。

## 把参考片变成分镜

1. 从片中定位关键动作。教程有字幕时用字幕找解说位置，再回看画面。分开记“录屏第 74 秒出现文字”和“文字要求生成到第 7 秒切近”。如果没有素材，只能依据现有文案和内置记录判断。
2. 每一镜只记一个变化、一个机位、一个可接的落点。把固定的人物特征与允许替换的主题分开。例如从海边改到林间车站，保留向左走、抬眼、切近手的顺序，改写逆光来源和前景遮挡。
3. 生成前检查每个文件的作用和每次任务的本地时间。生成后把计划剪点替换成实测值。写清“素材文件、源入点、源出点、成片位置、动作是否衔接”。视频有裁剪或变速时，重新计算字幕与声画位置。

## 示例　30 秒《最后一班海边列车》

以下是原创策划。借第 19 条的机位变化和第 02 条的树隙揭景。主角是穿白衬衫的成年写生者，左腕戴表，右手拿橘色画册。夕阳来自画面右侧。三个段落各占 10 秒，提交次数按实际需求决定。

| 成片时间 | 画面与剪点 | 验片时看哪里 |
|---|---|---|
| 0–10 秒 | 第 0–3.5 秒沿站台前侧倒退跟拍，第 3.5–7 秒平行侧跟，他听见动静抬眼，第 7–10 秒切手部，左手托住画册。橘色封面接橘色车窗倒影。 | 手表不换腕，托书动作只出现一次。 |
| 10–20 秒 | 车窗内一镜，先见倒影和近处掠过的树干，约第 14 秒树隙露出海面。最后让一根立柱从右往左擦过画面。 | 近树移得快，远处岬角移得慢。窗沿贯穿全镜。 |
| 20–30 秒 | 用同向掠过的站牌接立柱，人物在终点站面向海。第 24 秒切近，右手托住书脊，左手翻开封面。最后两秒停在画中的海岸线，纸角仍随风抖动。 | 站牌和立柱运动同向。结尾能看清海岸线，纸页没有穿过手指。 |

## 按需求增加后期

- **动效**只在画面需要解释信息时增加。例如产品内部结构用分层拆解，尺寸和层次按用户资料核对。真人短片可以靠动作接切，原画面足够清楚时直接保留。
- **卡点**用用户提供或授权访问的音轨确定节拍，先对齐关键动作，再看相邻镜头是否有足够时间完成。不为了卡点切掉动作结果。静音片按动作和停顿定剪点。
- **字幕**用实际对白或指定文案。先定剪辑顺序，再对齐入点、出点并校对专名。导出前检查断句、遮挡、首尾漏字和竖屏安全区。没有对白也没有文案时不自动添加。
- **导出**按目标画幅、时长和音轨要求输出，保留原片。核对实际分辨率、帧率、总时长和音轨，完整解码并查看主要切点。报告实测结果，说明缺镜或补剪。

## 把剪点落到帧上

- **先核长度。** 固定帧率时按每段实际使用的帧数相加，减去重叠转场占用的帧。硬切或只在原画面上叠字幕不减。以 24 fps 为例，三段各 240 帧，中间两次叠化各占 12 帧，最终 696 帧即 29 秒。目标若是 30 秒，需从现有素材多留共 24 帧，或改用硬切。变帧率素材以时间戳为准。
- **卡点对动作。** 确认节拍检测结果是秒、音频帧还是采样点，统一换成秒后才换算视频帧。正常速度下，成片落点等于音轨在成片的起点加原音轨节拍时刻，再减音轨源入点。例如从原音轨第 4 秒截起，放在成片第 1 秒，原第 6.5 秒的节拍就对到成片第 3.5 秒。在 24 fps 下是从 0 数起的第 84 帧。可以把落脚、目光相遇或杯盖合上对在这里，无需每拍切镜。检测为空或不可靠时回到可见动作。
- **对白随最终剪辑走。** 已有字幕先按剪辑区间裁切和移位。有语音无字幕时，在用户要求下按实际对白转写再对齐。每句对应成片中的实际镜头和说话人。数字、专名、重叠语音与无可靠时间戳的词单独听核。无法确认时保留句级时间或标注待核，不编造逐字时刻。

## 29 个 GitHub 项目的取舍

编号按原文章排列。“第 19 条样片”仍指日系一图三镜，“文章项目 19”才是后期效果库。逐项查阅仓库用途，对直接相关的项目另查技能正文、示例、规则或脚本。下表记录本技能采用的做法，不代表逐一安装或运行过这些项目。

常规 7 项用于构思、动作、分镜、连续性和验片。按需 10 项用于教程、短剧、产品、运动与后期。参考 12 项不接入生成流程。方法已改写在本地，链接只供追溯。生成参数以[本机执行器](production.md)为准，勿照搬其他工具的 10 秒上限、快照编号或默认口音。

| 文章项目 | 使用方式 | 提取的方法或未接入的原因 |
|---|---|---|
| [01 awesome-muse-skills](https://github.com/aicodedecode/awesome-muse-skills) | 常规 | [分镜设计](https://github.com/aicodedecode/awesome-muse-skills/blob/main/skills/storyboard-artist/SKILL.md)。先交代空间，再切动作或反应。保持拍摄侧与视线方向。 |
| [02 muse-skills-collection](https://github.com/muse-skill-collection/muse-skills-collection) | 参考 | 主仓是技能包说明，发行页按主题打包。现有本地流程无需整包装入。 |
| [03 muse-skills](https://github.com/jasonbitsmith/muse-skills) | 按需 | 第 151 例用字幕定位教程。拆片时分开记录教程时间、演示成片时间和实际画面。 |
| [04 MuseLink](https://github.com/Aenvo/MuseLink) | 参考 | 设备连接和任务调度。本机能直接读已授权素材，无需另开文件桥接。 |
| [05 muse-video-prompt-skill](https://github.com/masonmosen/muse-video-prompt-skill) | 常规 | [提示词](https://github.com/masonmosen/muse-video-prompt-skill/blob/master/references/prompt-template.md)、[角色连续性](https://github.com/masonmosen/muse-video-prompt-skill/blob/master/references/consistency.md)和[接缝复核](https://github.com/masonmosen/muse-video-prompt-skill/blob/master/references/stitch-workflow.md)。明确第一人称范围，复用外观短句，对照切点两侧。 |
| [06 muse-video-skill](https://github.com/LuoJiangYong/muse-video-skill) | 常规 | [简化策划](https://github.com/LuoJiangYong/muse-video-skill/blob/main/references/pipelines/fast-track.md)、[产品演示](https://github.com/LuoJiangYong/muse-video-skill/blob/main/references/scenes/product-demo.md)和[组装脚本](https://github.com/LuoJiangYong/muse-video-skill/blob/main/scripts/prompt_assembler.py)。短片直接写，复杂片先分配参考，再提取本次正文。 |
| [07 Muse-animated-short-film](https://github.com/sonlovinbot-team/Muse-animated-short-film) | 常规 | [关键帧实例](https://github.com/sonlovinbot-team/Muse-animated-short-film/blob/main/examples/the-last-lantern/FLOW.md)及[分段示例](https://github.com/sonlovinbot-team/Muse-animated-short-film/blob/main/examples/the-last-lantern/MEGA_PROMPTS.md)。连续段共享边界状态，固定角色特征，逐段写首尾动作。 |
| [08 stickman-video-director](https://github.com/CryptoYuyyy02/stickman-video-director) | 按需 | [五拍结构](https://github.com/CryptoYuyyy02/stickman-video-director/blob/main/references/viral-5beat-prompt.md)。问题先出现，同一规则递进、反转、回环。只用于合适的短剧，不采信播放量承诺。 |
| [09 Awesome-muse-video-prompts-and-skills](https://github.com/imagineVid/Awesome-muse-video-prompts-and-skills) | 常规 | 从镜头案例提取动作和机位，替换题材。数量敏感时指定唯一行动者，每次优先改一个变量。 |
| [10 motion-design-skill](https://github.com/LottieFiles/motion-design-skill) | 常规 | [动作原理](https://github.com/LottieFiles/motion-design-skill/blob/main/skills/motion-design/director/disney-principles.md)和[动作编排](https://github.com/LottieFiles/motion-design-skill/blob/main/skills/motion-design/director/choreography.md)。把预备、主动作、跟随和停稳写进表演，不照搬界面动效时长。 |
| [11 Motion](https://github.com/motiondivision/motion) | 参考 | 网页与应用动画库。镜头节奏已由项目 10 覆盖。 |
| [12 Remotion Skills](https://github.com/remotion-dev/skills) | 按需 | [转场重叠](https://github.com/remotion-dev/skills/blob/main/skills/remotion-markup/transitions.md)。剪辑时按帧扣掉相邻片段的重叠时长，普通叠加层不扣。 |
| [13 hairline](https://github.com/lucasmarkes/hairline) | 参考 | 随指针变化的线条图形。仅在另做交互图形时有用。 |
| [14 anatomy](https://github.com/wheresryan22/anatomy) | 按需 | [等距结构图](https://github.com/wheresryan22/anatomy/blob/main/SKILL.md)。拆解镜头保持视角、几何层次、明暗和前后遮挡一致。 |
| [15 anatomy-reveal-skill](https://github.com/annnguyentt/anatomy-reveal-skill) | 按需 | [产品展示](https://github.com/annnguyentt/anatomy-reveal-skill/blob/main/SKILL.md)。组织外观、微距、功能、分离与复位，核对部件数量。 |
| [16 Blender](https://github.com/blender/blender) | 参考 | 完整三维建模与渲染软件。需要精确几何资产时另外评估，不随普通 Muse 拍摄启动。 |
| [17 Three.js](https://github.com/mrdoob/three.js) | 参考 | 网页三维场景库，只有另做可控三维场景时才需编程接入。 |
| [18 react-three-rapier](https://github.com/pmndrs/react-three-rapier) | 按需 | 借刚体和碰撞体的关系，按接触、受力、离地检查运动。实际生成没有运行物理求解器。 |
| [19 react-postprocessing](https://github.com/pmndrs/react-postprocessing) | 按需 | 借景深与泛光示例，分别描述焦点和亮边，在逆光下保留主体轮廓。 |
| [20 three.quarks](https://github.com/Alchemist0823/three.quarks) | 按需 | 从粒子发射位置、初速、密度和寿命推导雪粉、水花与尘土的可见变化。 |
| [21 Tweakpane](https://github.com/cocopon/tweakpane) | 参考 | 交互调参面板，不能直接修改本机 Muse 视频参数。 |
| [22 GSAP](https://github.com/greensock/GSAP) | 参考 | 网页动画时间线。普通剪辑已有时间表，无需引入浏览器运行环境。 |
| [23 Lottie](https://github.com/airbnb/lottie-web) | 参考 | 播放特定格式的动画素材。没有这类素材时无需接入播放器。 |
| [24 Remotion](https://github.com/remotion-dev/remotion) | 参考 | 程序化视频合成引擎。采用项目 12 的时间计算即可，未引入渲染工程。 |
| [25 Manim](https://github.com/ManimCommunity/manim) | 参考 | 适合精确数学图解，普通人像和旅行片用不到公式动画。 |
| [26 Openverse](https://github.com/WordPress/openverse) | 参考 | 开放素材检索服务。当前任务使用用户指定的参考，不自动检索或下载。 |
| [27 librosa](https://github.com/librosa/librosa) | 按需 | [节拍检测](https://github.com/librosa/librosa/blob/main/librosa/beat.py)。只处理用户提供或授权访问的音轨，确认单位和剪辑偏移。检测不到节拍时按动作剪。 |
| [28 WhisperX](https://github.com/m-bain/whisperX) | 按需 | 转写后对齐。重叠说话、数字、专名和无词级时间的位置人工核对。 |
| [29 FFmpeg](https://github.com/FFmpeg/FFmpeg) | 常规 | [流信息](https://github.com/FFmpeg/FFmpeg/blob/master/doc/ffprobe.texi)与[视频滤镜](https://ffmpeg.org/ffmpeg-filters.html)。本机脚本核对视频流、真实时间戳和相邻帧。 |
