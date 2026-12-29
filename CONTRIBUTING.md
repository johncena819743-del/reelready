# Contributing to ReelReady

Thanks for helping creators ship better vertical videos!

## Setup

You need Python 3.9+ and [FFmpeg](https://ffmpeg.org/download.html)
(`ffmpeg` and `ffprobe` on your PATH).

```bash
git clone https://github.com/johncena819743-del/reelready.git
cd reelready
python -m reelready --help
```

There are no third-party Python dependencies, and we would like to keep
it that way: standard library plus FFmpeg only.

## Run the tests

```bash
python -m unittest discover -s tests -v
```

Tests generate their own sample videos with FFmpeg; no network or
fixtures needed.

## Good first contributions

- A new check (for example: caption timing sanity, frame rate, HDR flags)
- Better wording for a check message — plain language wins
- Platform limit updates, with a link to the platform's own docs
- Bug reports with the exact command, the video specs (`ffprobe` output),
  and what you expected

## Rules

- Never upload anyone's video anywhere; ReelReady is local-only by design.
- Keep messages honest: no fake stats, no growth hacks, no spam features.
- One change per pull request, with a test when behaviour changes.
