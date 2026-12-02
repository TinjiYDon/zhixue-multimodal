# 智学课堂 · 可回看的课堂证据

智学课堂是一个 DeepSeek Harness（DSH）工具插件。学生在聊天中添加一段课程视频或提供视频链接，就能按问题查找讲解片段，再从引用跳回原视频。适合复习时确认一个概念的定义、定位老师讲过的例子，或结合课件画面追问。默认使用本机课程库，无需部署智学服务或申请校内账号。

## Windows 快速开始

1. 从 [插件发布页](https://github.com/TinjiYDon/zhixue-multimodal/releases/tag/dsh-plugin-v0.6.0) 下载 `zhixue-dsh-classroom-0.6.0.tgz`，解压到固定目录。确认该目录内有 `package.json` 与 `cordis.patch.yml`。也可克隆仓库并检出同名 Tag，直接使用 `plugins/zhixue`。
2. 确认 `python`、`ffmpeg`、`ffprobe` 已加入 PATH，再在该目录运行 `powershell -File .\setup.ps1`。脚本在当前用户的 `~/.zhixue/runtime` 创建 Python 环境，安装 `faster-whisper` 与 `yt-dlp`。已有解析环境可通过插件配置 `python` 或环境变量 `ZHIXUE_PYTHON` 指定解释器。
3. 在 DSH 中通过插件管理器安装本地 bundle，指向第 1 步解压后的目录。有关管理工具的宿主支持可参阅 [DSH Plugin Manager](https://github.com/deepseek-ai/deepseek-harness/tree/master/packages/boot/plugin-manager)。支持该工具的会话可调用 `plugin_manager`，传入 `action=install_bundle` 和绝对目录 `target`。必要时重启宿主，然后确认工具列表出现 `zhixue_import_video`。
4. 在新会话用「添加文件」选择一段自己有权使用的 MP4，然后问「导入这段录像。老师是在哪里介绍行星轨道的？请给出原文和时间戳。」也可在消息中给出本机绝对路径或可访问的视频直链。等进度页显示课程后，点击回答的证据链接与时间戳即可回看。
5. 想在聊天旁看证据页，可在支持该功能的宿主中开启右侧浏览器，并将聊天链接设置为 *In-App Sidebar*。需解读画面细节时，请选择支持图像输入的宿主模型。

## 工具接口

| 工具 | 输入 | 结果 |
| --- | --- | --- |
| `zhixue_import_video` | `source`，可选 `title` | `job_id`、状态和进度链接 |
| `zhixue_import_status` | `job_id`，可选 `wait_sec`（0–20） | 当前阶段、失败原因或 `course_id` |
| `zhixue_courses` | 无 | 本机课程列表 |
| `zhixue_timeline` | `course_id`，可选 `start_sec`、`end_sec` | 字幕、场景和时间轴链接 |
| `zhixue_ask` | `course_id`、`question` | 原文、时间段、证据不足标记与回看链接 |
| `zhixue_frame` | `course_id`、`page` | 关键帧附件及相邻字幕 |

## 技术方案与数据访问

Cordis bundle 将六个工具注册到宿主。工具调用本地 Python、FFmpeg 和 Whisper，从视频生成带时间戳的字幕与采样画面。插件在本地检索原文，并把证据交还宿主模型组织回答。侧栏证据页由仅监听回环地址的本地 HTTP 服务提供，播放器按需分段读取视频。

- 本地库默认位于 `~/.zhixue/courses`，也可配置 `coursesDir`。默认保存可回看的 MP4 副本，可用 `retainVideo: false` 关闭新课程的视频保留。已完成课程及任务记录可在重启后查询。中断任务可重新提交原来源。
- 本地模式处理文件，无智学 API Key。下载安装依赖、首次获取 Whisper 权重、导入网址或使用云端模型时会联网。若宿主使用云端模型，送给它的相关字幕和画面适用该供应商的数据规则与费用。视频输入只用于课程导入。
- 链接下载依赖 yt-dlp。登录限制、网站兼容性或视频保护可能导致失败，可改用本地文件。字幕检索基于词项匹配。画面按间隔抽取，回答需要画面细节时应核对原视频。已有智学服务的部署可另外配置 `mode: api`、`baseURL`、`tokenEnv`。

## 验证和复现

- Windows x64，DSH Desktop 0.2.2-rc.2 所带的 CLI/Web 运行时，智学 0.6.0。隔离环境中，35.08 秒录像生成 10 段字幕和 3 张关键帧。实测 Web 文件上传、模型替身取图、右栏证据页和播放器跳转。
- 0.4.0 曾用 `ecnu-max` 实测工具调用及画面读数。0.6.0 的完整回归使用本机模型替身。EduWork 独立发行版和 Electron 原生拖放仍待验证。
- 源码目录执行 `npm test`，可在无需模型密钥的情况下复现 9 项自动测试。执行 `npm pack` 可打包本地 bundle。测试素材为生成的轨道示意和示例文本，不包含实际课堂视频、账号、密钥或运行日志。
- 社区集成建议先评估可选安装。项目问题和复现反馈可提交至[智学项目 Issues](https://github.com/TinjiYDon/zhixue-multimodal/issues)。插件许可当前待团队确认。
