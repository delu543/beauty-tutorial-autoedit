# 单期项目协议 · schema 1

从仓库根目录使用 `scripts/beauty`。参数传仓库外新目录。`init` 调用 [new_project.py](../scripts/new_project.py)，默认创建空白配置。带 `--example` 会写入 [合成镜表](../assets/episode.example.json)，不附媒体。要生成可运行示例用 `smoke`。`--profile` 选择独立包名。相对文件路径仅从项目 `inputs` 解析，不得向上跳转。优先给素材起清晰且互不重名的文件名。

```text
项目/
  inputs/           原片、旁白、可用照片、合法音轨
  profile/          开片时的 PROFILE.md 与 style.json
  project.json      本片配置，含风格 id、版本和校验值
  notes/            本地转写、试听、缩略图、权利记录
  runs/运行名/
    work/           当次镜表、样式、干净卡帧、声音分轨、终混
    qc/             剪口、动作、图层、对位、声画、验包和审片记录
    delivery/       通过后按授权交付
```

`inspect 项目 文件` 输出元数据、每两秒抽一帧的接触表与可用声轨。`transcribe 项目 文件` 用本地模型生成带字词时间的中文草稿，可以 `--model` 指定仓库外另一个完整的本地模型目录。专名、轻声、语气词和非普通话必须原速回听。笔记目录按源文件主名创建，不覆盖旧笔记。

## 三个时钟

所有区间前闭后开，单位秒。剪画面用 25 帧网格，即 0.04 秒整数倍。原声保留采样精度。对白从原声的源时间映射到成片并量化到帧，烧录和 SRT 共用这一份。例，取原声第 10 到 13 秒放到成片第 2 秒，则源 10.4 到 11.6 的字幕在成片 2.4 到 3.6。跟练时间按最终成片定位。重排后重新核对旁注、图卡和章节。

| 字段 | 内容和约束 |
|---|---|
| `title / author / media` | 短标题、署名、素材 ID 到相对文件名的映射。优先使用短 ASCII 标识。相机和参考成片各自独立 |
| `shots` | 按成片顺序写 `src,start,stop` 或 `board,duration`。可选 `zoom` 静态裁切、`focus` 中心、`push` 正推负退、`dissolve` 起始过渡秒数。过渡包含在本镜头内。`grade.gamma` 默认 1，`balance` 为 RGB 中间调偏移，默认全零。限制 0.64 至 1.15、各通道 ±4，范围内也要核对真实肤色 |
| `actions` | 按相机源登记 `src,start,stop,label`，至少一个。禁止用画外音时间代替。保留准备至反馈，不能有插帧、变速或转场遮住 |
| `voice` | 按成片时间排列 `id,src,start,stop,at`。start 和 stop 为音频源时间，at 为成片起点。禁止重叠。`fade` 是入出秒数，`curve` 为按本段起点算的 [秒, 增益 dB] 序列 |
| `music` | 可空，字段同音频片段，无需 id，需经审核后明确 `authorized: true`。音轨不自动补齐 |
| `cues` | `clip` 指向 voice.id，`start,stop` 为该声音的**源时间**，`text` 为单行，按成片先后排列 |
| `hero / steps` | 可选片头指定 `duration,kicker`，可加短数字 `number` 与 `unit`。导航项用 `at,label`，可另给持续秒数 `duration` |
| `end_fade` | 尾画面淡出秒数，默认 0.28。可填 0，收束随本人动作决定 |

## 画面坐标

图层坐标在**裁切和微推后的成片**上取，左上为原点，横纵各归一到 0 至 1。照片取点在已正向旋转的原图上。`layers` 每项都用成片 `span` 和 `point`，可加 `fade` 和运动终点 `end_point`。移动采用缓入缓出，复杂转头分段复核。没有自动人脸追踪。

- `mist` 加双轴 `radius`、角度 `tilt`。`ring` 可给相对画高的半径。`arrow / line / guide` 加终点 `to`，可经 `via` 多个拐点。`note` 用 `heading` 和最多三行 `text`。
- `protect` 保存成片时段 `span` 和不可遮挡矩形 `rect`，次序为左、上、右、下。以运动的全部范围检验正文及标注。底衬和片头仍需目视检查。
- `boards` 是图版 ID 到定义的字典。`freeze` 引用 `src` 静帧，视频另给 `time`。`gallery` 用 `label` 和 1 至 4 个带标签的图像 `items`。`diagram` 用同样的面板结构，每项以 `marks` 提供归一化落点。线稿与皮肤实拍分开。
- `compare` 必须恰有两项实拍，各给 `src,label,pupils`，视频补 `time`。按画面从左至右取双瞳，`scale` 和可选 `end_scale` 表示瞳距占单幅宽度比例。另用 `check` 提供多个 [原图独立点, 初始半幅预期位置]。检查原图是否覆盖裁切，不拉伸脸。
- `swatches` 指定原表 `src`、标题 `label`、提示 `note`、`region` 左上宽高、矩阵 `cells`、可选单格内取样 `sample`。最多 4 行 4 列。`path` 从零起按 [行, 列] 走相邻格，不可跨格。非等距表先核查，避免含字区域。

## 卡片、练习和验收

`cards` 取成片 `at` 的清楚画面，附 `title` 和 1 至 4 组 `rows`，每组为 [短词, 一句动作或条件]，手机正文每行最多 24 字。可按左上宽高 `crop` 指定局部，横版可用 `focus` 调整人像适配。四幅示意自动重排为手机 2×2，只写一条总说明。

`chapters` 用首尾相接的 `start,end,label` 覆盖整片，`card` 从 1 起，也可用 `guide` 的标题和两句话。至少一段带卡且超过 0.6 秒。练习起点一般早于卡面回看点，循环要从准备动作开始。

`prepare` 生成图层报告、图版样张和试听分轨，`render` 从头制作并验收，使用不同的新运行名。失败目录保留给排错。`verify` 读取运行快照重新验证，要求能访问同一批输入和发行版本。视频为 `film-4k.mp4` 与 `film-1080p.mp4`，字幕为 `film.srt`。横竖包 `landscape.zip`、`mobile.zip` 独立。`practice.zip` 只含页面、1080p 与移动卡。在正式交付前按 [人工验收](regression-guard.md) 回看。
