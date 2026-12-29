"""ReelReady: check (and fix) vertical videos before uploading them.

Zero third-party dependencies: everything runs on the Python standard
library plus the `ffmpeg` / `ffprobe` command-line tools.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

__version__ = "0.1.0"

# Maximum duration (seconds) we treat as acceptable per platform.
# Platform limits change over time; these are deliberately conservative
# for short-form feeds.
PLATFORM_LIMITS = {
    "reels": 1200,   # Instagram/Facebook Reels
    "shorts": 180,   # YouTube Shorts (3 minutes)
    "tiktok": 600,   # TikTok uploads
}

PASS, WARN, FAIL = "PASS", "WARN", "FAIL"


@dataclass
class Check:
    name: str
    status: str  # PASS / WARN / FAIL
    detail: str


def _require(tool: str) -> str:
    path = shutil.which(tool)
    if not path:
        raise SystemExit(
            f"error: `{tool}` not found. ReelReady needs FFmpeg installed: "
            "https://ffmpeg.org/download.html"
        )
    return path


def probe(video: Path) -> dict:
    """Return ffprobe stream/format info as a dict."""
    ffprobe = _require("ffprobe")
    cmd = [
        ffprobe, "-v", "quiet",
        "-print_format", "json",
        "-show_format", "-show_streams",
        str(video),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit(f"error: ffprobe could not read {video}: {result.stderr.strip()}")
    return json.loads(result.stdout)


def _streams(info: dict, kind: str) -> list[dict]:
    return [s for s in info.get("streams", []) if s.get("codec_type") == kind]


def check_resolution(vstream: dict) -> Check:
    width, height = int(vstream.get("width", 0)), int(vstream.get("height", 0))
    # Rotation metadata (phone videos) swaps the effective dimensions.
    rotation = 0
    for side in vstream.get("side_data_list", []):
        if "rotation" in side:
            rotation = abs(int(side["rotation"])) % 180
    if rotation == 90:
        width, height = height, width
    if width == 1080 and height == 1920:
        return Check("resolution", PASS, "1080x1920 (9:16) — ideal")
    if width and height and abs(width / height - 9 / 16) < 0.01:
        return Check(
            "resolution", WARN,
            f"{width}x{height} is 9:16 but not 1080x1920; platform will rescale it",
        )
    return Check(
        "resolution", FAIL,
        f"{width}x{height} is not 9:16 vertical; run `reelready fix` to pad it",
    )


def check_duration(info: dict, platform: str) -> Check:
    duration = float(info.get("format", {}).get("duration", 0) or 0)
    limit = PLATFORM_LIMITS[platform]
    if duration <= 0:
        return Check("duration", FAIL, "could not read duration")
    if duration > limit:
        return Check(
            "duration", FAIL,
            f"{duration:.1f}s is over the {platform} limit of {limit}s",
        )
    if duration < 3:
        return Check("duration", WARN, f"{duration:.1f}s is very short; hooks need a few seconds")
    return Check("duration", PASS, f"{duration:.1f}s (limit {limit}s for {platform})")


def check_audio(info: dict) -> Check:
    if _streams(info, "audio"):
        codec = _streams(info, "audio")[0].get("codec_name", "unknown")
        return Check("audio", PASS, f"audio track present ({codec})")
    return Check("audio", FAIL, "no audio track; silent videos get skipped fast")


def check_loudness(video: Path, info: dict) -> Check:
    if not _streams(info, "audio"):
        return Check("loudness", FAIL, "no audio to measure")
    ffmpeg = _require("ffmpeg")
    cmd = [ffmpeg, "-i", str(video), "-af", "volumedetect", "-f", "null", "-"]
    result = subprocess.run(cmd, capture_output=True, text=True)
    mean = re.search(r"mean_volume:\s*(-?[\d.]+) dB", result.stderr)
    peak = re.search(r"max_volume:\s*(-?[\d.]+) dB", result.stderr)
    if not mean:
        return Check("loudness", WARN, "could not measure volume")
    mean_db = float(mean.group(1))
    peak_db = float(peak.group(1)) if peak else None
    detail = f"mean {mean_db:.1f} dB"
    if peak_db is not None:
        detail += f", peak {peak_db:.1f} dB"
    if mean_db < -35:
        return Check("loudness", WARN, detail + " — very quiet, viewers may scroll past")
    if peak_db is not None and peak_db > -0.5:
        return Check("loudness", WARN, detail + " — peaks near clipping; run `reelready fix`")
    if mean_db > -12:
        return Check("loudness", WARN, detail + " — unusually loud")
    return Check("loudness", PASS, detail)


def check_codec(vstream: dict) -> Check:
    codec = vstream.get("codec_name", "unknown")
    if codec == "h264":
        return Check("codec", PASS, "h264 — plays everywhere")
    if codec in ("hevc", "h265"):
        return Check("codec", WARN, f"{codec} works on most platforms but h264 is safest")
    return Check("codec", WARN, f"{codec} may be re-encoded or rejected; h264 is safest")


def check_file_size(video: Path) -> Check:
    size_mb = video.stat().st_size / (1024 * 1024)
    if size_mb > 2048:
        return Check("file size", FAIL, f"{size_mb:.0f} MB is over typical 2 GB upload limits")
    if size_mb > 256:
        return Check("file size", WARN, f"{size_mb:.0f} MB — large upload, slow processing")
    return Check("file size", PASS, f"{size_mb:.1f} MB")


def _first_frame_brightness(video: Path) -> float | None:
    """Average brightness (0-255) of the first frame, stdlib only.

    Extracts a tiny PPM (P6) frame with ffmpeg and parses it by hand,
    so no image library is needed.
    """
    ffmpeg = _require("ffmpeg")
    cmd = [
        ffmpeg, "-v", "quiet", "-i", str(video),
        "-frames:v", "1", "-vf", "scale=64:114",
        "-f", "image2pipe", "-vcodec", "ppm", "-",
    ]
    result = subprocess.run(cmd, capture_output=True)
    data = result.stdout
    if result.returncode != 0 or not data.startswith(b"P6"):
        return None
    # PPM header: P6 <width> <height> <maxval> then one whitespace byte.
    parts = data.split(None, 4)
    if len(parts) < 5:
        return None
    pixels = parts[4]
    if not pixels:
        return None
    return sum(pixels) / len(pixels)


def check_first_frame(video: Path) -> Check:
    brightness = _first_frame_brightness(video)
    if brightness is None:
        return Check("first frame", WARN, "could not extract first frame")
    if brightness < 8:
        return Check(
            "first frame", FAIL,
            f"first frame is (nearly) black (brightness {brightness:.1f}/255); "
            "the feed preview will look empty",
        )
    if brightness < 20:
        return Check("first frame", WARN, f"first frame is very dark (brightness {brightness:.1f}/255)")
    return Check("first frame", PASS, f"first frame visible (brightness {brightness:.1f}/255)")


def check_captions(video: Path) -> Check:
    srt = video.with_suffix(".srt")
    if srt.exists():
        return Check("captions", PASS, f"sidecar captions found: {srt.name}")
    return Check(
        "captions", WARN,
        "no .srt sidecar next to the video; burned-in captions also work, "
        "but many viewers watch muted",
    )


def run_checks(video: Path, platform: str) -> list[Check]:
    info = probe(video)
    vstreams = _streams(info, "video")
    if not vstreams:
        raise SystemExit(f"error: no video stream in {video}")
    vstream = vstreams[0]
    return [
        check_resolution(vstream),
        check_duration(info, platform),
        check_audio(info),
        check_loudness(video, info),
        check_codec(vstream),
        check_file_size(video),
        check_first_frame(video),
        check_captions(video),
    ]


def cmd_check(args: argparse.Namespace) -> int:
    video = Path(args.video)
    if not video.is_file():
        print(f"error: file not found: {video}", file=sys.stderr)
        return 2
    checks = run_checks(video, args.platform)
    failed = [c for c in checks if c.status == FAIL]
    warned = [c for c in checks if c.status == WARN]
    verdict = "NOT READY" if failed else ("READY (with warnings)" if warned else "READY")
    if args.json:
        print(json.dumps({
            "file": str(video),
            "platform": args.platform,
            "verdict": verdict,
            "checks": [asdict(c) for c in checks],
        }, indent=2))
    else:
        print(f"ReelReady check: {video.name}  (platform: {args.platform})")
        for c in checks:
            print(f"  [{c.status}] {c.name}: {c.detail}")
        print(f"Verdict: {verdict}")
        if failed:
            print("Tip: run `reelready fix " + str(video) + "` to pad to 1080x1920 and normalize audio.")
    return 1 if failed else 0


def cmd_fix(args: argparse.Namespace) -> int:
    video = Path(args.video)
    if not video.is_file():
        print(f"error: file not found: {video}", file=sys.stderr)
        return 2
    output = Path(args.output) if args.output else video.with_name(video.stem + ".reelready.mp4")
    if output.resolve() == video.resolve():
        print("error: output must differ from input; ReelReady never overwrites your original",
              file=sys.stderr)
        return 2
    if output.exists() and not args.force:
        print(f"error: {output} already exists (use --force to overwrite it)", file=sys.stderr)
        return 2

    info = probe(video)
    has_audio = bool(_streams(info, "audio"))
    ffmpeg = _require("ffmpeg")

    vf = (
        "scale=1080:1920:force_original_aspect_ratio=decrease,"
        "pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1"
    )
    cmd = [ffmpeg, "-y", "-i", str(video)]
    if not has_audio:
        # Add a silent track so platforms do not treat it as broken.
        cmd += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
    cmd += ["-vf", vf, "-c:v", "libx264", "-crf", "18", "-preset", "medium",
            "-pix_fmt", "yuv420p"]
    if has_audio:
        cmd += ["-af", "loudnorm=I=-14:TP=-1.5:LRA=11"]
    cmd += ["-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
    if not has_audio:
        cmd += ["-shortest"]
    cmd += ["-movflags", "+faststart", str(output)]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print("error: ffmpeg failed:\n" + result.stderr[-2000:], file=sys.stderr)
        return 1
    print(f"Fixed video written: {output} (1080x1920, loudness normalized)")

    if args.thumbnail:
        thumb = Path(args.thumbnail)
        tcmd = [ffmpeg, "-y", "-ss", "1", "-i", str(output),
                "-frames:v", "1", "-q:v", "2", str(thumb)]
        tresult = subprocess.run(tcmd, capture_output=True, text=True)
        if tresult.returncode == 0:
            print(f"Thumbnail written: {thumb}")
        else:
            print("warning: thumbnail extraction failed", file=sys.stderr)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="reelready",
        description="Check (and fix) vertical videos before uploading to Reels, Shorts, or TikTok.",
    )
    parser.add_argument("--version", action="version", version=f"reelready {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check", help="report PASS/WARN/FAIL for a video")
    p_check.add_argument("video", help="path to the video file")
    p_check.add_argument("--platform", choices=sorted(PLATFORM_LIMITS), default="reels",
                         help="platform to check duration against (default: reels)")
    p_check.add_argument("--json", action="store_true", help="machine-readable JSON output")
    p_check.set_defaults(func=cmd_check)

    p_fix = sub.add_parser("fix", help="pad to 1080x1920 and normalize loudness")
    p_fix.add_argument("video", help="path to the video file")
    p_fix.add_argument("-o", "--output", help="output path (default: <name>.reelready.mp4)")
    p_fix.add_argument("--force", action="store_true", help="overwrite the output file if it exists")
    p_fix.add_argument("--thumbnail", help="also extract a thumbnail JPEG at this path")
    p_fix.set_defaults(func=cmd_fix)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
