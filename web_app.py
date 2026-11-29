"""Local-only browser UI for GameScape."""

import json
import mimetypes
import re
import shutil
import subprocess
import tempfile
import threading
import uuid
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from auto_scorer import find_scenic_shots
from main import cut_video, find_ffmpeg


ROOT = Path(__file__).resolve().parent
INPUT = ROOT / "input"
OUTPUT = ROOT / "output"
WEB = ROOT / "web"
EXTENSIONS = {".mp4", ".mov", ".mkv", ".avi", ".webm"}
MAX_UPLOAD = 4 * 1024**3
jobs = {}
jobs_lock = threading.Lock()
exports = {}
exports_lock = threading.Lock()


def media_url(path):
    return "/media/" + quote(path.relative_to(ROOT).as_posix(), safe="/")


def start_job(video, count):
    job_id = uuid.uuid4().hex[:12]
    with jobs_lock:
        jobs[job_id] = {
            "id": job_id,
            "state": "running",
            "stage": "正在分析画面",
            "video": video.name,
            "clips": [],
            "error": None,
        }

    def work():
        try:
            shots = find_scenic_shots(video, count=count)
            destination = OUTPUT / job_id
            destination.mkdir(parents=True, exist_ok=True)
            clips = []
            for index, shot in enumerate(shots, start=1):
                with jobs_lock:
                    jobs[job_id]["stage"] = f"正在生成片段 {index}/{len(shots)}"
                output_path = destination / f"{index:02d}_candidate.mp4"
                cut_video(video, output_path, shot["start"], shot["duration"])
                clips.append({
                    "url": media_url(output_path),
                    "start": shot["start"],
                    "duration": shot["duration"],
                    "score": shot["score"],
                })
                with jobs_lock:
                    jobs[job_id]["clips"] = clips.copy()
            (destination / "candidates.json").write_text(
                json.dumps(shots, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            with jobs_lock:
                jobs[job_id].update(state="done", stage="已完成")
        except Exception as error:
            with jobs_lock:
                jobs[job_id].update(
                    state="error", stage="处理失败", error=str(error)
                )

    threading.Thread(target=work, daemon=True).start()
    return job_id


def combine_clips(files, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    if len(files) == 1:
        shutil.copyfile(files[0], destination)
        return

    # The candidates from one analysis share video/audio settings, so FFmpeg's
    # concat demuxer can join them in the requested order.
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", suffix=".txt",
        prefix="gamescape-", dir=destination.parent, delete=False
    ) as playlist:
        playlist_path = Path(playlist.name)
        for file in files:
            escaped = file.resolve().as_posix().replace("'", "'\\''")
            playlist.write(f"file '{escaped}'\n")
    try:
        subprocess.run([
            find_ffmpeg(), "-hide_banner", "-loglevel", "error",
            "-y", "-f", "concat", "-safe", "0", "-i", str(playlist_path),
            "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-c:a", "aac", "-movflags", "+faststart", str(destination),
        ], check=True)
    finally:
        playlist_path.unlink(missing_ok=True)


def start_export(files):
    export_id = uuid.uuid4().hex[:12]
    destination = OUTPUT / "edits" / f"{export_id}.mp4"
    with exports_lock:
        exports[export_id] = {
            "id": export_id, "state": "running", "stage": "正在合成视频",
            "url": None, "error": None,
        }

    def work():
        try:
            combine_clips(files, destination)
            with exports_lock:
                exports[export_id].update(
                    state="done", stage="成片已生成", url=media_url(destination)
                )
        except (OSError, subprocess.CalledProcessError) as error:
            destination.unlink(missing_ok=True)
            with exports_lock:
                exports[export_id].update(
                    state="error", stage="合成失败", error=str(error)
                )

    threading.Thread(target=work, daemon=True).start()
    return export_id


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def json_response(self, data, status=HTTPStatus.OK):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def error_response(self, message, status=HTTPStatus.BAD_REQUEST):
        self.json_response({"error": message}, status)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/api/videos":
            files = sorted(
                (
                    file for file in INPUT.iterdir()
                    if file.is_file() and file.suffix.lower() in EXTENSIONS
                ),
                key=lambda file: file.stat().st_mtime,
                reverse=True,
            )
            return self.json_response({
                "videos": [
                    {"name": file.name, "size": file.stat().st_size,
                     "url": media_url(file)}
                    for file in files
                ]
            })
        if path.startswith("/api/jobs/"):
            job_id = path.removeprefix("/api/jobs/")
            with jobs_lock:
                job = jobs.get(job_id)
                result = dict(job) if job else None
            return self.json_response(result) if result else self.error_response(
                "任务不存在，可能是服务重启了。", HTTPStatus.NOT_FOUND
            )
        if path.startswith("/api/exports/"):
            export_id = path.removeprefix("/api/exports/")
            with exports_lock:
                item = exports.get(export_id)
                result = dict(item) if item else None
            return self.json_response(result) if result else self.error_response(
                "合成任务不存在，可能是服务重启了。", HTTPStatus.NOT_FOUND
            )
        if path == "/api/latest-export":
            files = sorted(
                (OUTPUT / "edits").glob("*.mp4"),
                key=lambda file: file.stat().st_mtime,
                reverse=True,
            )
            return self.json_response({"url": media_url(files[0]) if files else None})
        if path == "/api/recent":
            clips = []
            reports = sorted(
                OUTPUT.glob("*/candidates.json"),
                key=lambda item: item.stat().st_mtime,
                reverse=True,
            )
            reports.append(OUTPUT / "candidates.json")
            for report in reports:
                if not report.is_file():
                    continue
                try:
                    shots = json.loads(report.read_text(encoding="utf-8"))
                    for index, shot in enumerate(shots, 1):
                        file = report.parent / f"{index:02d}_candidate.mp4"
                        if file.is_file():
                            clips.append({
                                "url": media_url(file),
                                "start": shot["start"],
                                "duration": shot["duration"],
                                "score": shot["score"],
                            })
                except (ValueError, KeyError, TypeError):
                    clips = []
                if clips:
                    break
            return self.json_response({"clips": clips})
        if path.startswith("/media/"):
            relative = unquote(path.removeprefix("/media/"))
            file = (ROOT / relative).resolve()
            if (
                not file.is_file()
                or not any(file.is_relative_to(folder.resolve()) for folder in (INPUT, OUTPUT))
                or file.suffix.lower() not in EXTENSIONS
            ):
                return self.error_response("文件不存在。", HTTPStatus.NOT_FOUND)
            return self.send_file(file, media=True)
        name = path.lstrip("/") or "index.html"
        if name not in {"index.html", "style.css", "app.js"}:
            return self.error_response("页面不存在。", HTTPStatus.NOT_FOUND)
        return self.send_file(WEB / name)

    def send_file(self, file, media=False):
        if not file.is_file():
            return self.error_response("文件不存在。", HTTPStatus.NOT_FOUND)
        size = file.stat().st_size
        start, end, status = 0, size - 1, HTTPStatus.OK
        range_header = self.headers.get("Range") if media else None
        if range_header:
            match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header)
            if not match or (not match[1] and not match[2]):
                return self.error_response("无效的播放范围。")
            if match[1]:
                start = int(match[1])
                end = min(int(match[2]), end) if match[2] else end
            else:
                start = max(size - int(match[2]), 0)
            if start >= size or start > end:
                self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
            status = HTTPStatus.PARTIAL_CONTENT
        length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", mimetypes.guess_type(file.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(length))
        if media:
            self.send_header("Accept-Ranges", "bytes")
            if status == HTTPStatus.PARTIAL_CONTENT:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        try:
            with file.open("rb") as source:
                source.seek(start)
                while length:
                    chunk = source.read(min(1024 * 1024, length))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    length -= len(chunk)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def do_POST(self):
        path = urlsplit(self.path).path
        if path == "/api/upload":
            return self.upload()
        if path not in {"/api/jobs", "/api/exports"}:
            return self.error_response("接口不存在。", HTTPStatus.NOT_FOUND)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length < 8192:
                raise ValueError("请求内容不正确。")
            data = json.loads(self.rfile.read(length))
            if path == "/api/exports":
                urls = data["clips"]
                if not isinstance(urls, list) or not 1 <= len(urls) <= 12:
                    raise ValueError("请选择 1 到 12 个候选片段。")
                files = []
                for url in urls:
                    if not isinstance(url, str) or not url.startswith("/media/output/"):
                        raise ValueError("候选片段地址不正确。")
                    file = (ROOT / unquote(url.removeprefix("/media/"))).resolve()
                    if (
                        not file.is_file()
                        or not file.is_relative_to(OUTPUT.resolve())
                        or not re.fullmatch(r"\d{2}_candidate\.mp4", file.name)
                    ):
                        raise ValueError("只允许合成已生成的候选片段。")
                    files.append(file)
                if len(set(files)) != len(files) or len({file.parent for file in files}) != 1:
                    raise ValueError("请从同一次分析结果中选择不同的片段。")
                with exports_lock:
                    if any(item["state"] == "running" for item in exports.values()):
                        raise ValueError("已有成片正在生成，请稍等。")
                return self.json_response(
                    {"id": start_export(files)}, HTTPStatus.ACCEPTED
                )
            count = int(data["count"])
            if not 1 <= count <= 12:
                raise ValueError("候选数量应在 1 到 12 之间。")
            name = data["video"]
            if not isinstance(name, str) or name != Path(name).name:
                raise ValueError("视频名称不正确。")
            video = INPUT / name
            if video.suffix.lower() not in EXTENSIONS or not video.is_file():
                raise ValueError("请选择 input 文件夹中的视频。")
            with jobs_lock:
                if any(job["state"] == "running" for job in jobs.values()):
                    raise ValueError("已有任务在运行，请等它完成。")
            return self.json_response({"id": start_job(video, count)}, HTTPStatus.ACCEPTED)
        except (ValueError, KeyError, TypeError) as error:
            return self.error_response(str(error))

    def upload(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            name = unquote(self.headers.get("X-Filename", ""))
            if not 0 < length <= MAX_UPLOAD:
                raise ValueError("视频必须小于 4 GB，且不能是空文件。")
            if not name or name != Path(name).name or "/" in name or "\\" in name:
                raise ValueError("文件名不正确。")
            if Path(name).suffix.lower() not in EXTENSIONS:
                raise ValueError("请选择 mp4、mov、mkv、avi 或 webm 视频。")
            INPUT.mkdir(exist_ok=True)
            stem = Path(name).stem
            target = INPUT / name
            if target.exists():
                target = INPUT / f"{stem}_{datetime.now():%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:4]}{Path(name).suffix}"
            temporary = INPUT / f".{uuid.uuid4().hex}.upload"
            try:
                with temporary.open("wb") as output:
                    remaining = length
                    while remaining:
                        chunk = self.rfile.read(min(1024 * 1024, remaining))
                        if not chunk:
                            raise ValueError("视频上传中断，请重试。")
                        output.write(chunk)
                        remaining -= len(chunk)
                temporary.replace(target)
            finally:
                temporary.unlink(missing_ok=True)
            return self.json_response({"name": target.name}, HTTPStatus.CREATED)
        except (ValueError, OSError) as error:
            return self.error_response(str(error))


def main():
    INPUT.mkdir(exist_ok=True)
    OUTPUT.mkdir(exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", 8765), Handler)
    server.daemon_threads = True
    print("GameScape 已启动：http://127.0.0.1:8765", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
