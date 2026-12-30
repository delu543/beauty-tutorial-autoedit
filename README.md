# 美妆自动剪辑 · Beauty Tutorial Autoedit

**第一次粘贴安装提示词。以后把素材发给 Codex，说「自动剪辑」。**

适用于真人妆教、好物口播和线上美妆示范课。默认保留真实肤质、完整手法和创作者的原声判断。输出 4K 与 1080p 视频、字幕、横竖跟练卡和离线镜前跟练页。

## 第一次用

复制下面整段，发给有本地文件和终端权限的 Codex。仓库保持 **Public**，客户安装与更新均通过公开 HTTPS 完成，无需登录 GitHub 或提供令牌。首次安装需要联网和磁盘空间。支持 macOS 与 Linux 的 POSIX 环境，当前在 Apple 芯片 Mac 上验收。

```text
请在这台电脑的 Codex 里安装我的美妆自动剪辑工具，仓库是 https://github.com/delu543/beauty-tutorial-autoedit 。

请直接用公开 HTTPS 读取仓库和 README，在临时目录检出最新正式版 v1.x.x，核对来源后执行 python3 -I -B scripts/client.py install。依赖安装、环境检查和技能识别都由你完成，不需要我操作终端或登录 GitHub。保留已有文件和其他技能，不要上传我的素材。

以后我发素材说“自动剪辑”，请调用 beauty-tutorial-autoedit，自动区分原片、旁白、参考片和笔记，按已验证的美妆标准剪完并质检。新片自动检查这个仓库的正式更新，复剪保护旧版。只有缺少关键素材或必须由我决定时才问我。

装好后只告诉我能否使用，以及下一步怎么发素材。
```

## 以后怎么发素材

把这一期的原片、旁白、参考片、图片、手写笔记一起发到同一个对话。缺哪类都可以先发已有的。文件多、视频很大或对话无法读取原文件时，给出这期素材的本地文件夹路径。使用本地路径可以避免把整段原片作为聊天附件提交。

| 你要做的事 | 可以直接这样说 |
| --- | --- |
| 正常出片 | 自动剪辑 |
| 素材分几次发 | 先说「等我发完」，最后说「发完了，自动剪辑」 |
| 指定偏好 | 自动剪辑。保留我讲为什么要换色号那段，产品包装别停太久 |
| 复剪 | 把上一版眼妆示范多留两秒，保留原版 |
| 只要意见 | 先给我判断，别开剪 |

如果刚安装的技能还没有出现在会话里，重新打开 Codex 或新建对话，再说「用 $beauty-tutorial-autoedit 自动剪辑」。客户无需分轨、打时间码、写工程文件或手动更新。

**素材怎么保管**　默认每个新项目单独放入 `~/BeautyProjects`，只处理明确提供的文件或目录。安装器和制作脚本不会把客户资料传到 GitHub。聊天附件及 Agent 的处理范围由所用客户端和服务决定。项目里的原片副本、旁白、笔记和交付请自行妥善保管。

**什么时候更新**　托管安装只在开新片时检查此仓库的正式 v1 系列标签，下载后先校验、装机、测试，成功才切换。没有后台常驻进程。离线用上一个已安装版本。工作中的项目继续使用原来的规则。详细步骤见 [客户安装与更新](references/onboarding.md)。

---

## 维护者与其他 Agent

[SKILL.md](SKILL.md) 组织听审、选镜、时间轴与交付。引擎执行可验证的制作动作。镜头语义、手法边界和语音准确性需要逐片判断。原始风格包见 [平静干货 · 现代美妆杂志](profiles/calm-editorial-beauty/PROFILE.md)。

以下是手工检出方式，适合开发、固定版本或接入其他客户端。它会跟随所选检出目录，保留本地改动，不走客户自动升级路径。建议 Python 3.12，支持 3.11。

```sh
git clone https://github.com/delu543/beauty-tutorial-autoedit.git
cd beauty-tutorial-autoedit
scripts/setup.sh
scripts/setup.sh --check
python3 scripts/install_skill.py codex
scripts/beauty test
DEMO="$HOME/beauty-smoke-$(date +%Y%m%d-%H%M%S)"
scripts/beauty smoke "$DEMO"
scripts/beauty verify "$DEMO/新片 with spaces" s01
```

检查应为 7/7，验收记录在 `$DEMO/smoke.json`。样片为几何校准图和测试信号，能检验工程完整性。真实创作者的口音、选镜、自然妆效和节奏由 [人工审片](references/regression-guard.md) 决定。

## 安装到其他 Agent

在同一仓库任选所需的安装方式。Codex、Claude Code 分别遵循 `CODEX_HOME`、`CLAUDE_CONFIG_DIR`，默认使用 `~/.codex/skills` 和 `~/.claude/skills`。只创建同名新入口，遇到已有独立版本会停止。默认链接便于维护。只认实体目录的 Agent 使用 `--copy`，只复制清单内的发行文件。移至新机器后要重跑装机，不要搬虚拟环境。

```sh
python3 scripts/install_skill.py claude
python3 scripts/install_skill.py other --skills-dir "$HOME/agent/skills" --copy
```

技能调用示例为「用 beauty-tutorial-autoedit 处理这个妆教目录。先看现有资料，保留适用条件和关键手法，按默认风格制作并报告验收范围。」要求只评片时保持只读。需支持本地命令和文件访问。

## 开新片与复剪

```sh
P="$HOME/BeautyProjects/lesson-01"
scripts/beauty init "$P"
# 把获准用于本片的文件放入项目的 inputs 目录后执行
scripts/beauty inspect "$P" camera.mp4
scripts/beauty transcribe "$P" voice.wav
# 按工程格式核对并填写项目里的 project.json
scripts/beauty prepare "$P" listen01
scripts/beauty render "$P" v01
scripts/beauty verify "$P" v01
```

- 问卷可跳过。确有取舍需要客户决定时，在仓库外运行 `scripts/beauty brief "$HOME/BeautyProjects/brief-01"`，可附 `--questions` 指定六题配置。离线填写后由对方决定如何交回。参见 [收到回复后怎么剪](tools/brief/收到回复后怎么剪.md)。
- [工程字段和输出](references/project.md) 与 [合成示例](assets/episode.example.json) 对照阅读。已有项目只调整本期配置，保留原媒体与风格，换新的运行名。核验旧版时自动读取制作当时的快照。更换素材、风格或引擎时另建项目或独立检出旧版本。
- `runs/v01/delivery` 内按授权选择文件交付。把 `practice.zip` 解压再打开其中的 `index.html`，保留相对目录。在可播放本地 H.264/AAC 的浏览器使用。系统文件预览器可能阻止脚本。
- [导演判断](references/direction.md) · [实拍与版式](references/visuals.md) · [声音](references/audio.md) · [防退化验收](references/regression-guard.md) · [升级和发布](references/maintenance.md) · [依赖许可](licenses/README.md) · [变更记录](CHANGELOG.md)。

## 国内网络与精简 PATH

从 v1.1.1 起，首次装机可指定两个独立的 HTTPS 镜像。模型用 `HF_ENDPOINT`，字体用 `BEAUTY_FONTS_ENDPOINT`。默认分别是 `https://huggingface.co` 和 `https://raw.githubusercontent.com/google/fonts`。请使用可信、提供相同固定版本文件的镜像。无论从哪里下载，都必须匹配原始 SHA-256。镜像地址不能带口令或访问令牌。[镜像格式和分步排错](references/onboarding.md#国内网络首次装机)可直接交给 Codex 处理。

安装器将 FFmpeg、FFprobe、Node 和 npm 的位置固定在当前版本的运行目录，随后自动用精简 PATH 复查。无需修改 Shell 配置。若系统升级后移动了程序，在当前版本的技能根目录重新运行 `scripts/setup.sh`。复查命令为 `env -i PATH=/usr/bin:/bin HOME="$HOME" scripts/setup.sh --check`，默认安装应显示 `PASS environment 7/7`。手动设置了自定义缓存目录时，保持该目录设置一致。

## 装机故障

`--check` 不下载安装。按 FAIL 项处理后重新运行安装与检查。脚本优先检查可用的 Node 20+、npm、FFmpeg、FFprobe 及支持 H.264 的 Chrome。缺少时在缓存补入 Node、匹配 CPU 的媒体工具和无头浏览器。Linux 最小系统可能还需安装浏览器共享库。可用 `BEAUTY_PYTHON`、`BEAUTY_CHROME` 指定已安装程序。网络受限时检查 PyPI、npm、公开字体与模型源的访问，保留哈希校验。

原生扩展在本机编译，缺少 C 编译器会用 NumPy。编码实际试跑后选取 VideoToolbox 或 libx264。用 `BEAUTY_NUMPY=1 BEAUTY_ENCODER=libx264 scripts/beauty smoke "$HOME/beauty-soft-check"` 验证兜底。使用同一发行版本与同一输入可复现剪辑规则、版式和技术门槛。编码器和浏览器版本会影响二进制与细节。

素材、客户名称、真实时间轴、音轨、问卷回复、截图、模型权重与交付物一律保留在本地独立目录。仓库只放通用源码与无身份示例。
