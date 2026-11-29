import json
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import web_app


class WebAppTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "input").mkdir()
        (self.root / "output").mkdir()
        (self.root / "input" / "scene.mp4").write_bytes(b"video bytes for testing")
        self.patches = [
            patch.object(web_app, "ROOT", self.root),
            patch.object(web_app, "INPUT", self.root / "input"),
            patch.object(web_app, "OUTPUT", self.root / "output"),
            patch.object(web_app, "jobs", {}),
            patch.object(web_app, "exports", {}),
        ]
        for item in self.patches:
            item.start()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), web_app.Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def request(self, path, data=None, headers=None):
        request = Request(self.base + path, data=data, headers=headers or {})
        return urlopen(request, timeout=5)

    def test_index_and_video_list(self):
        with self.request("/") as response:
            self.assertIn(b"GameScape", response.read())
        with self.request("/api/videos") as response:
            videos = json.load(response)["videos"]
        self.assertEqual(videos[0]["name"], "scene.mp4")

    def test_range_playback_and_restricted_path(self):
        with self.request(
            "/media/input/scene.mp4", headers={"Range": "bytes=0-4"}
        ) as response:
            self.assertEqual(response.status, 206)
            self.assertEqual(response.read(), b"video")
            self.assertEqual(response.headers["Content-Range"], "bytes 0-4/23")
        with self.assertRaises(HTTPError) as error:
            self.request("/media/../web_app.py")
        self.assertEqual(error.exception.code, 404)

    def test_auto_job_returns_independent_clip(self):
        def write_clip(_video, destination, _start, _duration):
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(b"test clip")

        with (
            patch.object(web_app, "find_scenic_shots", return_value=[
                {"start": 2.0, "duration": 6.0, "score": 0.8}
            ]),
            patch.object(web_app, "cut_video", side_effect=write_clip),
        ):
            body = json.dumps({"video": "scene.mp4", "count": 1}).encode()
            with self.request(
                "/api/jobs", data=body,
                headers={"Content-Type": "application/json"}
            ) as response:
                self.assertEqual(response.status, 202)
                job_id = json.load(response)["id"]
            for _ in range(100):
                with self.request(f"/api/jobs/{job_id}") as response:
                    job = json.load(response)
                if job["state"] != "running":
                    break
                time.sleep(0.02)
            self.assertEqual(job["state"], "done", job["error"])
            self.assertEqual(len(job["clips"]), 1)
            self.assertIn(job_id, job["clips"][0]["url"])
            with self.request(job["clips"][0]["url"]) as response:
                self.assertEqual(response.read(), b"test clip")
            with self.request("/api/recent") as response:
                recent = json.load(response)["clips"]
            self.assertEqual(recent[0]["url"], job["clips"][0]["url"])

    def test_export_keeps_requested_order_and_serves_video(self):
        source = self.root / "output" / "job123"
        source.mkdir()
        (source / "01_candidate.mp4").write_bytes(b"first")
        (source / "02_candidate.mp4").write_bytes(b"second")
        urls = [
            "/media/output/job123/02_candidate.mp4",
            "/media/output/job123/01_candidate.mp4",
        ]
        received = []

        def fake_combine(files, destination):
            received.extend(file.name for file in files)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(b"combined")

        with patch.object(web_app, "combine_clips", side_effect=fake_combine):
            with self.request(
                "/api/exports", data=json.dumps({"clips": urls}).encode(),
                headers={"Content-Type": "application/json"}
            ) as response:
                self.assertEqual(response.status, 202)
                export_id = json.load(response)["id"]
            for _ in range(100):
                with self.request(f"/api/exports/{export_id}") as response:
                    result = json.load(response)
                if result["state"] != "running":
                    break
                time.sleep(0.02)

        self.assertEqual(result["state"], "done", result["error"])
        self.assertEqual(received, ["02_candidate.mp4", "01_candidate.mp4"])
        with self.request(result["url"]) as response:
            self.assertEqual(response.read(), b"combined")
        with self.request("/api/latest-export") as response:
            self.assertEqual(json.load(response)["url"], result["url"])

    def test_export_rejects_unrelated_files_and_mixed_batches(self):
        for folder in ("job123", "job456"):
            destination = self.root / "output" / folder
            destination.mkdir()
            (destination / "01_candidate.mp4").write_bytes(b"clip")
        bad_lists = [
            ["/media/input/scene.mp4"],
            ["/media/output/../input/scene.mp4"],
            [
                "/media/output/job123/01_candidate.mp4",
                "/media/output/job456/01_candidate.mp4",
            ],
            ["/media/output/job123/01_candidate.mp4"] * 2,
        ]
        for urls in bad_lists:
            with self.subTest(urls=urls), self.assertRaises(HTTPError) as error:
                self.request(
                    "/api/exports", data=json.dumps({"clips": urls}).encode(),
                    headers={"Content-Type": "application/json"}
                )
            self.assertEqual(error.exception.code, 400)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "需要 FFmpeg")
    def test_real_ffmpeg_montage(self):
        clips = []
        for index, color in enumerate(("red", "green"), 1):
            file = self.root / f"source-{index}.mp4"
            subprocess.run([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", f"color=c={color}:s=320x180:r=24:d=1",
                "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", str(file),
            ], check=True)
            clips.append(file)
        output = self.root / "output" / "edits" / "montage.mp4"
        web_app.combine_clips(clips, output)
        duration = float(subprocess.check_output([
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(output),
        ], text=True).strip())
        self.assertGreater(duration, 1.8)
        self.assertLess(duration, 2.3)


if __name__ == "__main__":
    unittest.main()
