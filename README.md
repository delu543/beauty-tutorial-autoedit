# Beauty Tutorial Autoedit

**v1.0.0 · 真人美妆教学的本地工作台与 Agent Skill**

创作者说清为什么，观众看清落在哪一笔。以经过审片的第三版为质量基准，保留实拍、本人原声和可回看的示范。默认风格为 [平静干货 · 现代美妆杂志](profiles/calm-editorial-beauty/PROFILE.md)。

Agent 读 [SKILL.md](SKILL.md) 组织选镜与听审。引擎把经过核对的时间线、落点与旁注制作成 4K、1080p、SRT、两套跟练图卡和离线镜前练习包。脚本不猜测脸型、产品色号、选镜或客户立场。

## 新电脑三步

面向 macOS 或 Linux 的 POSIX shell。准备私库读取权限和 Git，推荐 Python 3.12，支持 3.11。只有其他版本时尝试通过 uv 或 Python 3 的 pip 引导安装。首次装机需联网下载公开依赖。准备数 GB 可用空间，长片另留工作空间。以下 OWNER 换成仓库所有者，命令在同一终端中依次运行。

1. 获取完整仓库，进入根目录。

```sh
git clone git@github.com:OWNER/beauty-tutorial-autoedit.git
cd beauty-tutorial-autoedit
```

2. 初始化独立环境并复查。运行时放在仓库外的用户缓存内，可先设置绝对路径 `BEAUTY_HOME` 并在后续终端保持一致。

```sh
scripts/setup.sh
scripts/setup.sh --check
```

3. 关联 Skill，跑合成素材验收。每次使用全新测试目录，桌面客户端重载后即可发现技能。

```sh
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

## 装机故障

`--check` 不下载安装。按 FAIL 项处理后重新运行安装与检查。脚本优先检查可用的 Node 20+、npm、FFmpeg、FFprobe 及支持 H.264 的 Chrome。缺少时在缓存补入 Node、匹配 CPU 的媒体工具和无头浏览器。Linux 最小系统可能还需安装浏览器共享库。可用 `BEAUTY_PYTHON`、`BEAUTY_CHROME` 指定已安装程序。网络受限时检查 PyPI、npm、公开字体与模型源的访问，保留哈希校验。

原生扩展在本机编译，缺少 C 编译器会用 NumPy。编码实际试跑后选取 VideoToolbox 或 libx264。用 `BEAUTY_NUMPY=1 BEAUTY_ENCODER=libx264 scripts/beauty smoke "$HOME/beauty-soft-check"` 验证兜底。使用同一发行版本与同一输入可复现剪辑规则、版式和技术门槛。编码器和浏览器版本会影响二进制与细节。

素材、客户名称、真实时间轴、音轨、问卷回复、截图、模型权重与交付物一律保留在本地独立目录。仓库只放通用源码与无身份示例。
