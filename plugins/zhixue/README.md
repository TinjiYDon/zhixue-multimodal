# 智学课堂 0.6.0
默认从用户提供的视频或链接建立课程，在 DeepSeek Harness / EduWork 的宿主进程内读取课程、检索字幕并提供关键帧，无需启动 FastAPI、Vue、数据库或配置智学登录令牌。

## 安装与使用
在支持本地 bundle 的客户端，通过插件管理器安装解压后包含 package.json 的目录。默认 mode 为 local。智学插件会使用客户端已有的模型配置。

本机媒体解析需要 Python、ffmpeg 和 ffprobe。Windows 可在上述命令已加入 PATH 后运行包内 setup.ps1，安装专用 Python 环境和 faster-whisper、yt-dlp。也可在插件配置 python 或环境变量 ZHIXUE_PYTHON 中指定已有这些依赖的解释器。源码开发时可直接复用项目 backend/.venv。首次语音转写需要下载 Whisper 模型，默认 tiny / CPU，可用 ZHIXUE_WHISPER_MODEL 指向其他模型或本地权重目录。

在聊天中附上视频（宿主须提供可读取的本机路径），或直接提供绝对路径、HTTP(S) 媒体直链、yt-dlp 支持的视频页面链接。例如“解析这个视频，然后说明老师在哪里介绍了学习目标”。工具调用顺序：

1. zhixue_import_video 接收 source 和可选 title，返回 job_id 和一个可打开的进度页。该页处理完成后显示课程时间轴和播放器。同一个视频和标题正在导入时，返回已有任务。
2. zhixue_import_status 查询下载、转写、抽帧和完成状态。默认等待最多 15 秒，完成后立即返回。可设置 wait_sec 为 0–20 秒。完成后使用 course_id。平台登录、受保护或不支持的链接可能失败，可提供本地视频。
3. zhixue_timeline 查看时间轴和右栏链接，可传 start_sec、end_sec 缩小范围。长时间轴给模型返回概览，网页仍保留所选时间范围的完整字幕和场景。zhixue_ask 检索原文，zhixue_frame 按场景序号取回图像和附近字幕。使用支持视觉的宿主模型解读图表。zhixue_courses 列出已经导入的课程。

## 课程数据
插件在本机临时处理视频，在用户目录 .zhixue/courses 中保存字幕、按时间抽取的画面和课程清单。可以用 coursesDir 自定义输出目录。成功入库的课程和失败记录重启后仍可查询。处理中关闭宿主后，重新提交原视频或链接即可重试。测试课程不随安装包分发。
语音识别自动检测语言，无音轨的视频只生成画面。每约 15 秒取一帧，长视频均匀采样至最多 120 帧。页码指抽取的场景编号。本地检索会减少提问套话的影响，优先引用带时间戳的字幕并避免重复引用字幕生成的场景摘要。新课程默认保存适合在线播放的本机 MP4。在问答证据页或字幕列表点击时间点可定位播放，也能展开对应画面。旧课程在重新导入前继续提供字幕和画面。若希望节省磁盘，可以在配置中设置 retainVideo: false，跳过新课程的视频副本。证据页链接在本机打开，选择 In-App Sidebar 时可在宿主右侧查看。
## 原服务兼容
已有智学后端的用户可显式选 mode: api 并配置 baseURL、tokenEnv。旧配置只设置 baseURL 或 tokenEnv 时也会沿用 API 模式。默认安装使用 mode: local。

