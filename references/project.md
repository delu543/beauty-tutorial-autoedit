# 单期项目协议 · schema 1

从仓库根目录使用 `scripts/beauty`。参数传仓库外新目录。`init` 调用 [new_project.py](../scripts/new_project.py)，默认创建空白配置。带 `--example` 会写入 [合成镜表](../assets/episode.example.json)，不附媒体。要生成可运行示例用 `smoke`。`--profile` 选择独立包名。相对文件路径仅从项目 `inputs` 解析，不得向上跳转。优先给素材起清晰且互不重名的文件名。

```text
项目/
  inputs/           原片、旁白、可用照片、合法音轨
  profile/          开片时的 PROFILE.md、style.json 与 preferences.json
  project.json      本片配置，含风格 id、版本和校验值
  notes/            本地转写、试听、缩略图、权利记录
  runs/运行名/
    work/           当次镜表、样式、干净卡帧、声音分轨、终混
    qc/             剪口、动作、图层、对位、声画、验包和审片记录
    delivery/       通过后按授权交付
```

`inspect 项目 文件` 输出元数据、每两秒抽一帧的接触表与可用声轨。`transcribe 项目 文件` 用本地模型生成带字词时间的中文草稿，可以 `--model` 指定仓库外另一个完整的本地模型目录。专名、轻声、语气词和非普通话必须原速回听。笔记目录按源文件主名创建，不覆盖旧笔记。

## 从附件开始

[从原声选段](first-cut.md)介绍 `direct`、`conform` 与 `rough_cut`。分析按文件、发行清单、模型及输出指纹复用。重新分析前保留旧笔记。话音与画面不在同一时钟时显式对齐。输出目录名 delivery 表示候选文件位置，执行 `deliver` 前仍需审片。

## 三个时钟

所有区间前闭后开，单位秒。画面按本期 25 或 30 帧网格量化，推荐使用帧边界。原声保留采样精度。对白从原声的源时间映射到成片并量化到帧，烧录和 SRT 共用这一份。例，取原声第 10 到 13 秒放到成片第 2 秒，则源 10.4 到 11.6 的字幕在成片 2.4 到 3.6。跟练时间按最终成片定位。重排后重新核对旁注、图卡和章节。

| 字段 | 内容和约束 |
|---|---|
| `title / author / media` | 短标题、署名、素材 ID 到相对文件名的映射。优先使用短 ASCII 标识。相机和参考成片各自独立 |
| `shots` | 按成片顺序写 `src,start,stop` 或 `board,duration`。可选 `zoom` 静态裁切、`focus` 中心、`push` 正推负退、`dissolve` 起始过渡秒数。过渡包含在本镜头内。`grade.gamma` 默认 1，`balance` 为 RGB 中间调偏移，默认全零。限制 0.64 至 1.15、各通道 ±4，范围内也要核对真实肤色 |
| `actions` | 按相机源登记 `src,start,stop,label`，有实操时至少一个。仅 kind 为 talk 且显式声明 demonstration 为 false 的无演示口播可省略。禁止用画外音时间代替。保留准备至反馈，不能有插帧、变速或转场遮住 |
| `voice` | 按成片时间排列 `id,src,start,stop,at`。start 和 stop 为音频源时间，at 为成片起点。禁止重叠。`fade` 是入出秒数，`curve` 为按本段起点算的 [秒, 增益 dB] 序列 |
| `music` | 可空，字段同音频片段，无需 id，需经审核后明确 `authorized: true`。音轨不自动补齐 |
| `cues` | `clip` 指向 voice.id，`start,stop` 为该声音的**源时间**，`text` 为单行，按成片先后排列 |
| `hero / steps` | 可选片头指定 `duration,kicker`，可加短数字 `number` 与 `unit`。导航项用 `at,label`，可另给持续秒数 `duration` |
| `end_fade` | 尾画面淡出秒数，默认 0.28。可填 0，收束随本人动作决定 |

## 本期选项

- kind 可取 tutorial、talk、course。aspect 可取 16:9、9:16，fps 可取 25 或 30。默认横屏 25。按[手机素材](mobile-hdr.md)复核导入建议。
- delivery 支持 cards 与 practice 两个独立布尔开关。未显式指定时按非空 cards 与 chapters 开启。关闭时相应字段可完全省略。需要跟练页且未启用图卡时，每章用三段式 guide。不需要跟练页时不会运行该页的 Playwright 与 ZIP 验收。两种视频、SRT、动作与声音检查始终执行。
- style_overrides 只允许以下范围。其余调色、阈值和声音标准独立保护。先读[口语微调](colloquial-tuning.md)。开片时的原始样式与个人设置由 engine-lock.json 锁定。work/episode.json 留原稿，base-style.json 与 preferences.json 保存基础，style.json 与 effective.json 记录合并结果。任何一次复检均按对应快照运行。

| 字段 | 单期范围 | 可再次局部指定 |
|---|---|---|
| subtitle_scale | 0.85～1.2 倍 | cues |
| subtitle_y | 字幕中心占画面高度 0.68～0.91，竖屏最多 0.84 | cues |
| mist_opacity | 0 关闭，或 0.1～0.55 | mist 图层 |
| chapter_seconds | 0 隐藏，或 1.5～6 秒，遇下一步骤收尾 | steps |
| push | −0.04～0.04，负值表示退远。只对实拍统一设置 | shots |
| hero | true 或 false，未指定时尊重原镜表 | 单期 |
| notes | minimal、standard、detailed。补充型 note 标 extra，关键条件标 essential | note 图层 |

在相应对象内放同名 style_overrides，局部优先。修改后看实际图层，不能用调参绕过遮挡检查。项目内的个人偏好仅供本期使用。

## 过渡加速

只有实拍 shots 内明确设置 `"role":"transition","speed":1.25` 才启用，允许 1.25～1.8。先独立标记原速首次示范和需要的反馈，限制在重复拍打、等待或整理工具。与核心手法或同源同期人声交叠会拒绝。禁止倒放与用变速取代完整演示。

默认 timing 为 original。在原速镜表上选中一段后再加 speed，编译器映射 voice 起点、画面事件、保护区、图卡、章节和音乐尾部。语音采样和 cues 的源时码不变。如果削掉了人声需要的空间，应找到真正无讲话的过渡，或减小压缩量。不要截断原声。已经按成片时间手工重排的工程指定 timing 为 output，避免二次收缩。曲库命令选入的整片底乐按最终时长接入。改时长后重新选取。复核动作范围和 qc/timeline.json。

## 画面坐标

图层坐标在**裁切和微推后的成片**上取，左上为原点，横纵各归一到 0 至 1。照片取点在已正向旋转的原图上。`layers` 每项都用成片 `span` 和 `point`，可加 `fade` 和运动终点 `end_point`。移动采用缓入缓出，复杂转头分段复核。没有自动人脸追踪。

- `mist` 加双轴 `radius`、角度 `tilt`。`ring` 可给相对画高的半径。`arrow / line / guide` 加终点 `to`，可经 `via` 多个拐点。`note` 用 `heading` 和最多三行 `text`。
- `protect` 保存成片时段 `span` 和不可遮挡矩形 `rect`，次序为左、上、右、下。以运动的全部范围检验正文及标注。底衬和片头仍需目视检查。
- `boards` 是图版 ID 到定义的字典。`freeze` 引用 `src` 静帧，视频另给 `time`。`gallery` 用 `label` 和 1 至 4 个带标签的图像 `items`。`diagram` 用同样的面板结构，每项以 `marks` 提供归一化落点。线稿与皮肤实拍分开。
- `compare` 必须恰有两项实拍，各给 `src,label,pupils`，视频补 `time`。按画面从左至右取双瞳，`scale` 和可选 `end_scale` 表示瞳距占单幅宽度比例。另用 `check` 提供多个 [原图独立点, 初始半幅预期位置]。检查原图是否覆盖裁切，不拉伸脸。
- `swatches` 指定原表 `src`、标题 `label`、提示 `note`、`region` 左上宽高、矩阵 `cells`、可选单格内取样 `sample`。最多 4 行 4 列。`path` 从零起按 [行, 列] 走相邻格，不可跨格。非等距表先核查，避免含字区域。

## 短时局部跟踪

在单个实拍镜头内给 mist、arrow、ring 或 guide 加 `"follow":true`。先按**已裁切的输出画面**选第一个可见帧的 point，不能同时设 end_point。最多 6 秒，不跨叠化。光流按局部纹理估计平移，转头、手部遮挡、散焦、低纹理和光线变化均可能令其失效。这不是五官识别。失锁后隐藏，layers.json 的 path 记录逐帧位移和空值。核对实拍与遮挡，必要时缩短、重新取点或改手动。极细差异仍用双瞳对照和独立 check 点。

## 卡片、练习和验收

`cards` 取成片 `at` 的清楚画面，附 `title` 和 1 至 4 组 `rows`，每组为 [短词, 一句动作或条件]，手机正文每行最多 24 字。可按左上宽高 `crop` 指定局部，横版可用 `focus` 调整人像适配。四幅示意自动重排为手机 2×2，只写一条总说明。

`chapters` 用首尾相接的 `start,end,label` 覆盖整片，`card` 从 1 起，也可用 `guide` 的标题和两句话。至少一段超过 0.6 秒。无卡跟练页每章都用 guide。练习起点一般早于卡面回看点，循环要从准备动作开始。

`prepare` 生成图层报告、图版样张和试听分轨，`render` 从头制作并验收，使用不同的新运行名。失败目录保留给排错。`verify` 读取运行快照重新验证，要求能访问同一批输入和发行版本。视频为 `film-4k.mp4` 与 `film-1080p.mp4`，字幕为 `film.srt`。横竖包 `landscape.zip`、`mobile.zip` 独立。`practice.zip` 只含页面、1080p 与移动卡。在正式交付前按 [人工验收](regression-guard.md) 回看。

## 从对话直接导入

Mac 从技能目录执行 `/bin/sh scripts/mac.sh --installed start --direct -- "视频绝对路径" "文件夹绝对路径"`。只需要导入时可省略 `--direct`。Linux 把启动器替换为 `python3 -I -B scripts/client.py`。也可在 start 后加 `--project` 指定新项目。默认生成独立时间戳目录。返回的清单按原文件内容哈希去重，保留文件名、类型、角色线索和异常。导入会复制指定原件，支持同名不同内容。参考候选由 Agent 看听核实，未授权配乐不能进入时间线。显式交付的文档作为笔记保存，不作为脚本执行。大文件建议直接提供本地目录，预留副本和渲染所需空间。

按素材 ID 读取项目内 inputs 里的文件。先看 `notes/intake.json`，确有可用视频再开展制作。若有参考成片、相机、单独旁白，核实音质和时钟来源，必要时分轨选材。按本期实际内容写标题和作者，保留导入生成的素材映射和 profile 字段。笔记里的原话不能冒充录音。要求追加素材时，使用原版本命令的 intake 子命令，明确列出旧输入文件和新附件，新建独立项目，按素材指纹将旧镜表的 ID 对应到新映射。保留旧项目。只修改剪辑时可用原项目和新的运行名。

版本锁记录引擎版本和发行清单摘要。Mac 复剪用 `/bin/sh scripts/mac.sh --installed resume "项目绝对路径"` 返回对应技能和命令位置。打开旧规则后核对项目的 profile 快照和制作记录。任何临时资料、客户反馈、媒体和交付件都放在工具仓库外。
