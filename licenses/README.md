# 第三方资源与许可

本仓库公开提供安装和使用入口。第三方依赖各自遵循其发行许可。代码仓库不分发字体文件、预编译扩展、模型、媒体编码器、浏览器或音乐。

## 字体

取自 [Google Fonts 版本库](https://github.com/google/fonts) 的固定提交。`fonts.json` 记录路径、修订号及字体与许可各自的 SHA-256。安装只拉取对应版本，核对成功后启用。独立页面为中文显示内嵌按需字体子集并携带版权及完整许可。

| 角色 | 字体 | 许可原文 |
|---|---|---|
| 正文 | Noto Sans SC | [SIL OFL 1.1](sans-OFL.txt) |
| 标题 | Noto Serif SC | [SIL OFL 1.1](serif-OFL.txt) |
| 展示数字 | Bodoni Moda | [SIL OFL 1.1](book-OFL.txt) |
| 辅助数字 | Space Grotesk | [SIL OFL 1.1](grotesk-OFL.txt) |

## 运行时

- 默认中文转写采用 [本地多语言 Whisper large-v3-turbo 转换版](https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo)。`transcription.json` 固定来源修订和五项校验值。运行时只查本地路径，替换模型请复核其来源与许可。
- Python 与 Node 依赖见根目录要求与锁文件。媒体工具优先使用宿主机可用的 FFmpeg 和 FFprobe，缺失时按平台通过 imageio-ffmpeg 和 ffprobe-installer 安装。浏览器供本地离线检查使用。具体编译版本和使用条款以安装的工具为准。分发运行时或商用前单独核对依赖与编码许可。
- 合成测试在本机生成几何图与非音乐测试音。项目音乐、图片、视频、商标和原声另行核权。保留权利人、授权用途、平台、期限和出处的记录。未经许可不把客户内容加入代码、样例、日志附件或公开测试。
