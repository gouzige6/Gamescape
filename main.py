import argparse
import csv
import os
import shutil
import subprocess
from pathlib import Path


def find_ffmpeg():
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        return ffmpeg

    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        fallback = (
            Path(local_app_data)
            / "Programs"
            / "ffmpeg"
            / "bin"
            / "ffmpeg.exe"
        )
        if fallback.exists():
            return str(fallback)

    raise FileNotFoundError(
        "找不到 FFmpeg。请确认 FFmpeg 已安装，并重新打开终端。"
    )


def cut_video(input_path, output_path, start, duration):
    if not input_path.exists():
        raise FileNotFoundError(f"找不到输入视频：{input_path}")
    if duration <= 0:
        raise ValueError("片段时长必须大于 0 秒。")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        find_ffmpeg(),
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-ss",
        str(start),
        "-i",
        str(input_path),
        "-t",
        str(duration),
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "18",
        "-c:a",
        "aac",
        "-movflags",
        "+faststart",
        str(output_path),
    ]

    print(f"正在处理：{output_path.name}")
    subprocess.run(command, check=True)
    print(f"完成：{output_path.resolve()}")


def read_shot_list(list_path):
    shots = []
    with list_path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.reader(file)
        for line_number, row in enumerate(reader, start=1):
            if not row or row[0].strip().startswith("#"):
                continue
            if len(row) != 3:
                raise ValueError(
                    f"{list_path} 第 {line_number} 行格式错误，"
                    "应为：开始时间,时长,文件名"
                )
            start, duration_text, name = (item.strip() for item in row)
            try:
                duration = float(duration_text)
            except ValueError as error:
                raise ValueError(
                    f"{list_path} 第 {line_number} 行的时长不是数字。"
                ) from error
            shots.append((start, duration, name))
    if not shots:
        raise ValueError(f"{list_path} 里没有可处理的镜头。")
    return shots


def parse_args():
    parser = argparse.ArgumentParser(
        description="GameScape：从游戏录像中寻找并截取风景镜头。"
    )
    parser.add_argument("input", type=Path, help="输入视频路径")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--start", help="单个镜头的开始时间，例如 00:01:20")
    group.add_argument("--list", type=Path, help="批量镜头清单路径")
    group.add_argument(
        "--auto",
        action="store_true",
        help="自动扫描视频并截取评分较高的候选镜头",
    )
    parser.add_argument(
        "--duration",
        type=float,
        help="单个镜头的时长，单位为秒",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("output/clip.mp4"),
        help="单个镜头的输出路径",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("output"),
        help="批量或自动模式的输出文件夹",
    )
    parser.add_argument(
        "--count",
        type=int,
        default=5,
        help="自动模式输出的候选数量，默认 5",
    )
    return parser.parse_args()


def main():
    args = parse_args()

    try:
        if args.start is not None:
            if args.duration is None:
                raise ValueError("使用 --start 时必须同时提供 --duration。")
            cut_video(args.input, args.output, args.start, args.duration)
            return

        if args.list is not None:
            for index, (start, duration, name) in enumerate(
                read_shot_list(args.list), start=1
            ):
                safe_name = Path(name).stem
                output_path = args.output_dir / f"{index:02d}_{safe_name}.mp4"
                cut_video(args.input, output_path, start, duration)
            return

        from auto_scorer import find_scenic_shots

        shots = find_scenic_shots(args.input, count=args.count)
        for index, shot in enumerate(shots, start=1):
            output_path = args.output_dir / f"{index:02d}_candidate.mp4"
            cut_video(
                args.input,
                output_path,
                shot["start"],
                shot["duration"],
            )
        print("自动识别完成。请打开 output 文件夹查看候选片段。")
    except (
        FileNotFoundError,
        ImportError,
        ValueError,
        subprocess.CalledProcessError,
    ) as error:
        print(f"处理失败：{error}")
        raise SystemExit(1) from error


if __name__ == "__main__":
    main()
