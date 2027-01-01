# 维护、复剪和发布

## 把改动放在正确的地方

| 需求 | 修改位置 | 必查 |
|---|---|---|
| 换一期 | 独立项目的 project.json 和 inputs | 重新标记脸、手、时码及版权。禁止把本期数据写回示例 |
| 换风格 | 新建 profiles 下的匿名目录，复制 PROFILE.md 与 style.json 后改 id、版本和参数 | `init "$P" --profile 新包名` 后检验新片。另跑默认包防退化 |
| 改剪辑判断 | SKILL.md 的路由、references 对应章节、风格说明 | 给出删或留的反例，人工复核原声和真实手法 |
| 新增一种图版 | engine/boards.py、cards.py、模板或配置、工程文档 | 合成例、越界或错位的失败例，横竖版和离线实机复看 |
| 调音、字幕或转场 | 对应引擎模块与 profile 参数 | 剪口负例、动作连续、双版解码回测、听审 |
| 更新依赖 | requirements.txt、package.json 和锁文件、licenses、setup.sh、environment.py | 独立缓存从零安装，缺项与成功路径都要有检查 |

风格参数控制字体角色、字重色板、提示时长、动作幅度、标记宽度、混音和审片参数。固定交付规格由核心协议与质检共同保护。要换版式尺寸，需同时适配绘制、图卡、浏览器验收与文档。独立风格包勿改用客户名。实际客户选择保存在外部项目。

## 每次变更

1. 独立分支上修改。给行为变化先补失败例。同步文档、测试、CHANGELOG 和体检项。更新 `engine/__init__.py`、`package.json` 和 `package-lock.json` 版本，依赖有变时用独立 `BEAUTY_HOME`，必要时同步两个运行时默认目录。已有版本须保留可检出的发布点。
2. 核对新文件。运行 `python3 scripts/release_audit.py --prepare`，它会拒绝异常路径、链接、二进制、大文件和常见凭证，并刷新 `release.json`。附加 `--terms-stdin` 可从标准输入读取仅供本次扫描的禁用词，每行一个，清单放仓库外，禁止把词表提交。项目、缓存、问卷回复等均不得放进工作树。
3. 用新检出目录跑 `scripts/setup.sh`、`scripts/setup.sh --check`、`scripts/beauty test` 和全链路 `smoke`。切换 `BEAUTY_NUMPY=1` 与 `BEAUTY_ENCODER=libx264` 再跑。对解压包断网复测。按 [验收清单](regression-guard.md) 记录机型、编码器、实测值与未测项。
4. 只有审美目标明确变更且审片通过后才更新 `tests/golden.json`。保留旧包，独立复核线稿、字体、配色、卡片与手机缩图。同一故障不得通过放宽阈值、删掉样例或重录基线自行消失。
5. 只暂存确认过的源码和清单。检查 `git status --short`、`git diff --cached --check`、`git diff --cached --stat` 与 `python3 scripts/release_audit.py --terms-stdin`。后者读取暂存对象并逐字节匹配发行清单。仓库首次发布只允许干净历史。后续所有新提交都要审核，不能靠删除最后一次提交中的敏感文件来修复历史。公开发布前核对目标账号、可见性、提交者邮箱、历史和本次授权。

## 回到旧片

每个运行名只用一次。`verify` 比对工作快照、输入指纹、发行清单和成品摘要。复剪前从原发行标签新检出一个目录，保持原项目风格副本。需要重用旧镜表时在新项目里按原快照恢复配置和原输入，不覆盖已有输出。历史制作没有工程指纹时，先在本地核对原片，再手工迁移，不推断缺失时码。

链接安装会跟随检出目录。建议固定安装到稳定检出，开发在另一份目录或 worktree，验证通过后再切换。复制安装使用新目录演练，保留旧目录以便退回。扩展、模型与字体可以重建，客户项目和审片文件需要按授权单独保护。

## 托管客户的更新通道

同一个公开仓库是唯一更新源。维护者使用手工检出和开发分支。提交到 main 后仍需发布新的、不可复用的正式版本标签 `v1.数字.数字`，客户才会在下次开新片时生效。预览标签、无标签改动和其他主版本不生效。切勿移动旧标签。每次升级先更新三个版本字段与发行清单，执行完整回归和隔离安装，再推送批准的提交和新标签。需要回退规则时基于旧内容制作更高的新版本。

旧项目的 `engine-lock.json` 保存版本与发行清单摘要，风格另行固定。维护者副本按 Git 检出，托管客户按版本分目录。客户的个人偏好、原声和实测记录不进入公开历史。美妆判断、规则和公开工具的改进必须脱敏后单独评估、测试和发布。

## 发布前的环境回归

在正常登录终端安装当前候选。不要给验收命令额外补入用户 PATH。默认缓存下先在完整 Git 检出目录执行以下命令，全部通过再标记正式版本。`release_audit.py` 读取 Git 暂存区，应先核对已暂存的内容。使用托管安装的无 Git 副本时回到源码仓库做发布审计。

```sh
scripts/setup.sh
env -i PATH=/usr/bin:/bin HOME="$HOME" scripts/setup.sh --check
env -i PATH=/usr/bin:/bin HOME="$HOME" scripts/beauty test
env -i PATH=/usr/bin:/bin HOME="$HOME" scripts/release_audit.py
CHECK="$HOME/beauty-minimal-$(date +%Y%m%d-%H%M%S)"
env -i PATH=/usr/bin:/bin HOME="$HOME" scripts/beauty smoke "$CHECK"
env -i PATH=/usr/bin:/bin HOME="$HOME" scripts/beauty verify "$CHECK/新片 with spaces" s01
```

确认匿名查询范围仅为本仓库的公开 HTTPS 标签。更新涉及下载时，再测试正常镜像、下载失败、哈希错误和无下载的缓存命中。客户不能被要求登录 GitHub 或把凭证放进镜像地址。

## v1.2 扩展回归

1. 在上面的同一精简环境运行 `scripts/beauty smoke-mobile "$CHECK-mobile"`。与默认 smoke 合并覆盖两种画幅和帧率、纯口播、仅卡、仅页、完整交付、真实转码、重复变速和带声预览。测试强制隔离创作者目录。每次使用新目录。
2. 在支持的 Apple 设备上可先用 `swiftc -O tests/apple_hdr.swift -o "$CHECK-dv"` 编译，再执行 `"$CHECK-dv" "$CHECK.mov"`。只生成灰阶、暖色和移动方块。以 ffprobe 复核 Profile 8、兼容标识 4、HLG 和 RPU 后，在上述 env 命令中附加 `BEAUTY_TEST_DV="$CHECK.mov"`。只能传入该合成测试文件。其他系统不声称完成 Dolby Vision 动态元数据验证。
3. 检查 mobile.json 的冷暖缓存时间、局部和终片同帧误差、授权状态和所有交付组合。用独立 CODEX_HOME 在正式版上验证免登录安装、从旧版自动升级和旧项目 resume，核实旧锁摘要未改变。仅发布源码。测试素材和记录不进入 Git。

## 新装与导演流程回归

- 换版时同步正式标签入口、安装文档和首屏提示词。先运行 `scripts/release_audit.py --prepare` 固定启动器里的客户端哈希和正式标签，再核对 release.json。启动器哈希从同一正式标签的 release.json 获取。不要只更改 main 或复用旧标签。
- 用隔离的 HOME、空技能目录、精简 PATH 验证无 Git、开发工具和预装浏览器的 Mac 启动。分别验证 --core、--check-core、完整安装、同版修复、离线重开与旧版 resume。有预下载的模型或字体应注明。发布后从匿名 HTTPS 端点实际重装和核验 tag、commit、清单、公开状态。
- 运行新装测试，覆盖混合文件夹、HEIC、转写重入、选段时钟、错误字幕、遮挡、漏手法及不同数字导航。在 smoke 工程执行 deliver，应因没有真实审片记录而失败，不能放宽规则让合成音通过审听。真人回测在仓库之外进行，记录匹配方法、漏词数和未覆盖条件，禁止把隐私样片或转写写进测试。

## 导演与参照回归

每次发布同时跑 smoke-director。确认省略静音手法的反例被发现，原始登记不会随镜表删除，九组对照能离线播放，缺审者不得交付。加案例同步更新 assets/studies.json、engine/atlas.py、[参照说明](study-library.md)、tests 与体检契约。对照时固定同源、同画幅、匹配响度，保留一项观众复述与一项创作者风格判断。没有真人未剪样本或未获直接同意时不声称完成客户盲验。
