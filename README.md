# ReelReady

**Check your vertical video before you upload it — and fix it in one command.**

Creators lose reach for boring technical reasons: the video is not really
9:16, the first frame is black so the feed preview looks empty, the audio
is missing or far too quiet, or the file is over the platform's duration
limit. ReelReady checks all of that locally, in plain language, before
you hit upload.

Everything runs on your own machine. Your video is never uploaded anywhere.

## Install

You need Python 3.9+ and [FFmpeg](https://ffmpeg.org/download.html)
(`ffmpeg` and `ffprobe` on your PATH).

```bash
pip install reelready
```

No third-party Python dependencies — standard library plus FFmpeg only.

> Note: ReelReady is new (v0.1.0). If it is not on PyPI yet, install from
> source: `git clone` this repo, then `pip install .`

## Usage

### Check a video

```bash
reelready check my-video.mp4
reelready check my-video.mp4 --platform shorts   # reels | shorts | tiktok
reelready check my-video.mp4 --json              # machine-readable output
```

Sample output for a video with problems:

```text
ReelReady check: bad.mp4  (platform: reels)
  [FAIL] resolution: 640x480 is not 9:16 vertical; run `reelready fix` to pad it
  [PASS] duration: 4.0s (limit 1200s for reels)
  [FAIL] audio: no audio track; silent videos get skipped fast
  [FAIL] loudness: no audio to measure
  [PASS] codec: h264 — plays everywhere
  [PASS] file size: 0.0 MB
  [FAIL] first frame: first frame is (nearly) black (brightness 0.0/255); the feed preview will look empty
  [WARN] captions: no .srt sidecar next to the video; burned-in captions also work, but many viewers watch muted
Verdict: NOT READY
```

Exit code is `0` when there are no FAILs, `1` when there are, so you can
use it in scripts and CI.

### Fix a video

```bash
reelready fix my-video.mp4                      # writes my-video.reelready.mp4
reelready fix my-video.mp4 -o ready.mp4 --thumbnail thumb.jpg
```

`fix` pads the video to 1080x1920 (never crops your content away),
normalizes loudness to -14 LUFS, re-encodes at high quality (CRF 18),
and adds a silent audio track if the original had none. It never
overwrites your original file.

## What it checks

| Check | PASS means |
|---|---|
| resolution | 1080x1920 (9:16). Other 9:16 sizes warn; non-9:16 fails |
| duration | Within the platform limit (Shorts 180s, TikTok 600s, Reels 1200s) |
| audio | An audio track exists |
| loudness | Mean/peak volume in a sane range (not near-silent, not clipping) |
| codec | h264 (safest everywhere); hevc and others warn |
| file size | Under typical upload limits |
| first frame | Not black or near-black, so the feed preview looks alive |
| captions | A `.srt` sidecar exists next to the video (warning only) |

Platform limits change over time; if you spot an outdated one, please
open an issue with a link to the platform's own documentation.

## Roadmap

- [ ] Batch mode: check a whole folder at once
- [ ] Caption checker: AI-disclosure line, hashtag count, caption length
- [ ] Safe-zone overlay preview (where platform UI covers your text)
- [ ] Web version that runs fully in the browser (no upload)
- [ ] Caption timing sanity checks for `.srt` files

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Bug reports with the exact
command and `ffprobe` output are gold.

## License

[MIT](LICENSE) — free to use, including commercially.
