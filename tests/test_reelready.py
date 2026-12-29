"""Tests for ReelReady. No network needed; sample videos are generated
locally with ffmpeg's lavfi sources.

Run with either:
    python -m unittest discover -s tests -v
    pytest tests/          (if pytest is installed)
"""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from reelready.cli import FAIL, PASS, probe, run_checks  # noqa: E402

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")


def make_video(path: Path, size: str, audio: bool, color: str = "0x3366cc",
               seconds: int = 4) -> None:
    cmd = [FFMPEG, "-y", "-f", "lavfi",
           "-i", f"color=c={color}:s={size}:r=30:d={seconds}"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p"]
    if audio:
        cmd += ["-c:a", "aac", "-shortest"]
    cmd += [str(path)]
    subprocess.run(cmd, check=True, capture_output=True)


def run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "reelready", *args],
        capture_output=True, text=True,
        cwd=str(Path(__file__).resolve().parent.parent),
    )


@unittest.skipUnless(FFMPEG and FFPROBE, "ffmpeg/ffprobe not installed")
class ReelReadyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="reelready-test-"))
        cls.good = cls.tmp / "good.mp4"
        make_video(cls.good, "1080x1920", audio=True)
        (cls.tmp / "good.srt").write_text(
            "1\n00:00:00,000 --> 00:00:02,000\nHello\n", encoding="utf-8")
        cls.bad = cls.tmp / "bad.mp4"
        make_video(cls.bad, "640x480", audio=False, color="black")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def statuses(self, video: Path) -> dict:
        return {c.name: c.status for c in run_checks(video, "reels")}

    def test_good_video_passes(self):
        s = self.statuses(self.good)
        self.assertEqual(s["resolution"], PASS)
        self.assertEqual(s["audio"], PASS)
        self.assertEqual(s["first frame"], PASS)
        self.assertEqual(s["captions"], PASS)
        self.assertNotIn(FAIL, s.values())

    def test_bad_video_fails(self):
        s = self.statuses(self.bad)
        self.assertEqual(s["resolution"], FAIL)   # 640x480 is not 9:16
        self.assertEqual(s["audio"], FAIL)        # no audio track
        self.assertEqual(s["first frame"], FAIL)  # black first frame

    def test_check_cli_exit_codes_and_json(self):
        ok = run_cli("check", str(self.good))
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertIn("Verdict: READY", ok.stdout)

        bad = run_cli("check", str(self.bad), "--json")
        self.assertEqual(bad.returncode, 1)
        report = json.loads(bad.stdout)
        self.assertEqual(report["verdict"], "NOT READY")

    def test_fix_pads_to_1080x1920_and_adds_audio(self):
        fixed = self.tmp / "bad.reelready.mp4"
        result = run_cli("fix", str(self.bad), "-o", str(fixed))
        self.assertEqual(result.returncode, 0, result.stderr)
        info = probe(fixed)
        vstream = [s for s in info["streams"] if s["codec_type"] == "video"][0]
        self.assertEqual((vstream["width"], vstream["height"]), (1080, 1920))
        self.assertTrue(any(s["codec_type"] == "audio" for s in info["streams"]))

    def test_fix_never_overwrites_input(self):
        result = run_cli("fix", str(self.good), "-o", str(self.good))
        self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()
