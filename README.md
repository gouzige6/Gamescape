# GameScape

一款面向游戏风景摄影的自动电影剪辑助手。

GameScape 的目标不是识别击杀或剧情，而是帮助游戏摄影师筛选清晰、
稳定、有氛围的风景镜头，并完成截取、拼接、调色和音乐卡点。

## 当前版本：v0.1

输入视频路径、开始时间和截取长度，程序调用 FFmpeg 输出高质量片段。

```powershell
python main.py input\demo.mp4 --start 00:00:10 --duration 5
```

默认输出位置：

```text
output/clip.mp4
```

也可以指定输出文件：

```powershell
python main.py input\demo.mp4 --start 00:00:10 --duration 5 --output output\sunset.mp4
```

## 项目结构

```text
GameScape/
├── input/       # 本地原始录像，不上传 GitHub
├── output/      # 生成的视频，不上传 GitHub
├── previews/    # 后续生成的候选镜头预览
├── main.py      # 当前程序入口
└── README.md
```

## 路线图

- v0.1：按时间截取单个高质量片段
- v0.2：读取镜头列表并批量截取、拼接
- v0.3：检测模糊、卡顿和剧烈晃动
- v0.4：根据清晰度、稳定性和色彩给镜头评分
- v0.5：生成候选风景镜头预览页
- v1.0：图形界面和音乐节拍剪辑

## 使用原则

请使用自己录制或获得授权的游戏素材。大型视频文件只保存在本地，
GitHub 仓库只存放代码和文档。
