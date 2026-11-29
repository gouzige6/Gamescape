# GameScape

GameScape 是一个面向游戏风景摄影的自动剪辑小工具。
它可以从游戏录像中截取单个镜头，也可以根据镜头清单批量生成多个片段。

当前正在开发自动识别模式：程序会抽样分析画面的亮度、色彩、清晰度和稳定性，
先找出候选风景镜头。它是可解释的第一版评分器，不是已经学会审美的 AI。

## 环境

- Python 3.10 或更高版本
- FFmpeg

## 网页工作台

首次运行先安装依赖：

```powershell
python -m pip install -r requirements.txt
```

在项目文件夹运行：

```powershell
python web_app.py
```

浏览器打开 `http://127.0.0.1:8765`。可以从 `input` 文件夹选素材，
或点“从电脑添加视频”，然后设置候选数量并点击“开始寻找镜头”。
分析完成后可直接在页面中预览和下载候选片段。页面仅在本机开放，
视频不会上传到互联网；添加视频只会复制到本地 `input` 文件夹。
按 `Ctrl+C` 可关闭网页服务。每次分析结果存放在 `output` 的独立子文件夹中。
候选片段可以勾选、按上下箭头调整顺序并合成为一条视频；
成片保存在 `output/edits`，刷新页面也能找到最近一次成片。
目前尚不支持调色或自动评价“艺术性”。

## 单个镜头

在 GameScape 文件夹中打开终端：

```powershell
python main.py "input\demo.mp4" --start 00:00:10 --duration 5
```

默认输出到 `output\clip.mp4`。

也可以指定输出文件：

```powershell
python main.py "input\demo.mp4" --start 00:00:10 --duration 5 --output "output\sunset.mp4"
```

## 批量镜头

编辑 `shots.txt`，每一行写：

```text
开始时间,时长,片段名称
```

例如：

```text
00:00:10,5,山谷远景
00:00:30,8,湖边日落
```

运行：

```powershell
python main.py "input\demo.mp4" --list shots.txt
```

生成的片段会放在 `output` 文件夹中，例如：

```text
output\01_山谷远景.mp4
output\02_湖边日落.mp4
```

## 自动寻找候选风景

第一次使用自动识别前，安装图像分析依赖：

```powershell
python -m pip install -r requirements.txt
```

运行自动模式：

```powershell
python main.py "input\demo.mp4" --auto --count 5
```

程序会在 `output` 中生成候选片段和 `candidates.json` 报告。
候选片段需要人工检查，后续版本再加入菜单、战斗和镜头晃动过滤。

## 文件夹

```text
GameScape/
├─ input/       # 原始录像，只保存在本地
├─ output/      # 生成的视频，只保存在本地
├─ previews/    # 后续用于保存预览图
├─ web/         # 网页界面
├─ web_app.py   # 本地网页服务
├─ auto_scorer.py
├─ main.py
├─ shots.txt
└─ README.md
```

请使用自己录制或获得授权的游戏素材。
