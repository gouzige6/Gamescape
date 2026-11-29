import json
from pathlib import Path


def _score_frame(frame, previous_frame, cv2):
    """用画面稳定性、亮度、色彩和清晰度做一个可解释的初版评分。"""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    brightness = float(gray.mean())
    saturation = float(
        cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)[:, :, 1].mean()
    )
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())

    if previous_frame is None:
        motion = 0.0
    else:
        previous_gray = cv2.cvtColor(previous_frame, cv2.COLOR_BGR2GRAY)
        motion = float(cv2.absdiff(gray, previous_gray).mean())

    # 这是候选排序，不是“理解审美”。参数后续会用真实素材调。
    brightness_score = max(0.0, 1.0 - abs(brightness - 135.0) / 135.0)
    color_score = min(saturation / 110.0, 1.0)
    detail_score = min(sharpness / 500.0, 1.0)
    stability_score = max(0.0, 1.0 - motion / 45.0)

    score = (
        brightness_score * 0.25
        + color_score * 0.25
        + detail_score * 0.25
        + stability_score * 0.25
    )
    return score


def find_scenic_shots(
    input_path,
    count=5,
    sample_interval=2.0,
    clip_duration=6.0,
    min_gap=8.0,
):
    try:
        import cv2
    except ImportError as error:
        raise ImportError(
            "自动识别需要 OpenCV。请先运行：python -m pip install -r requirements.txt"
        ) from error

    capture = cv2.VideoCapture(str(input_path))
    if not capture.isOpened():
        raise FileNotFoundError(f"无法打开视频：{input_path}")

    fps = capture.get(cv2.CAP_PROP_FPS)
    frame_count = capture.get(cv2.CAP_PROP_FRAME_COUNT)
    if fps <= 0 or frame_count <= 0:
        capture.release()
        raise ValueError("无法读取视频时长或帧率。")

    duration = frame_count / fps
    candidates = []
    previous_frame = None
    timestamp = 0.0

    while timestamp < duration:
        capture.set(cv2.CAP_PROP_POS_MSEC, timestamp * 1000)
        success, frame = capture.read()
        if success:
            score = _score_frame(frame, previous_frame, cv2)
            candidates.append({"start": timestamp, "score": score})
            previous_frame = frame
        timestamp += sample_interval

    capture.release()
    candidates.sort(key=lambda item: item["score"], reverse=True)

    selected = []
    for candidate in candidates:
        if all(abs(candidate["start"] - item["start"]) >= min_gap for item in selected):
            selected.append(
                {
                    "start": candidate["start"],
                    "duration": min(clip_duration, duration - candidate["start"]),
                    "score": round(candidate["score"], 3),
                }
            )
        if len(selected) >= count:
            break

    if not selected:
        raise ValueError("没有找到可用的候选镜头。")

    report_path = Path("output") / "candidates.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(selected, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"已生成候选报告：{report_path.resolve()}")
    return selected
