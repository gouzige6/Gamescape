import argparse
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
        "没有找到 FFmpeg。请重新打开终端后再试，或检查 FFmpeg 是否已安装。"
    )


def cut_video(input_path, output_path, start, duration):
    if not input_path.exists():
        raise FileNotFoundError(f"输入视频不存在：{input_path}")

    output_path.parent.mkdir(parents=True, exist_ok=True)

    command = [
        find_ffmpeg(),
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-ss",
        start,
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

    print(f"正在截取：{start} 开始，共 {duration} 秒", flush=True)
    subprocess.run(command, check=True)
    print(f"完成：{output_path.resolve()}")


def parse_args():
    parser = argparse.ArgumentParser(
        description="从游戏录像中截取一个高质量风景镜头。"
    )
    parser.add_argument("input", type=Path, help="输入视频路径")
    parser.add_argument(
        "--start",
        required=True,
        help="开始时间，例如 00:01:20",
    )
    parser.add_argument(
        "--duration",
        required=True,
        type=float,
        help="截取长度，单位为秒",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("output/clip.mp4"),
        help="输出文件路径，默认是 output/clip.mp4",
    )
    return parser.parse_args()


def main():
    args = parse_args()

    try:
        cut_video(args.input, args.output, args.start, args.duration)
    except (FileNotFoundError, subprocess.CalledProcessError) as error:
        print(f"处理失败：{error}")
        raise SystemExit(1) from error


if __name__ == "__main__":
    main()
