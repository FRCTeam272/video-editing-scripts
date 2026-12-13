# video_minifier.sh

Bash script. For every video in a folder (top level only), it makes:

- `OUT/full/<base>.mp4`: constant-frame-rate H.264 with a keyframe every
  1 s, for smooth scrubbing in OpenShot. Optionally split into
  `<base>_partNN.mp4` chunks.
- `OUT/proxy/<same name>.mp4`: low-res copies with **identical filenames**,
  so the user can edit against proxies and then swap folders before export.

## CLI

```
bash scripts/video_minifier.sh [-o DIR] [-r FPS] [-s SECS] [-p H] [-q CRF] [-n] [-h] [input_dir]
```

| Opt | Var | Default |
|---|---|---|
| `input_dir` | `IN` | `.` |
| `-o` | `OUT` | `$IN/openshot_ready` |
| `-r` | `FORCE_FPS` | source fps snapped to the nearest standard rate |
| `-s` | `SEG` | 0 (no split) |
| `-p` | `PH` | 720 (proxy height. Width is `-2` to keep it even) |
| `-q` | `CRF` | 18 (full copy. Proxies are fixed at CRF 23, `veryfast`) |
| `-n` | `PROXY=0` | proxies on |

Runs with `set -uo pipefail` (**not** `-e`). Errors are handled per file
with `|| return 1`, and failures are collected in `failed=()`. Exit code
is 1 if any file failed.

## Details

- Input glob: `"$IN"/*.{mp4,mov,mkv,avi,m4v,mts,m2ts,webm,3gp,wmv,flv}`
  with `nullglob nocaseglob`.
- `src_fps`: ffprobe `avg_frame_rate`, then awk snaps it to the nearest of
  `24000/1001 24 25 30000/1001 30 50 60000/1001 60` (defaulting to 30 if
  unknown).
- CFR flag: detects `-fps_mode` support (ffmpeg ≥ 5.1) and falls back to
  `-vsync cfr`.
- Keyframes: `-force_key_frames "expr:gte(t,n_forced*1)"`.
- Full copy audio: AAC 192k at 48 kHz. Proxy audio: `-c:a copy` from the
  full copy.
- Streams mapped: first video plus all audio (`-map 0:v:0 -map '0:a?'`).
  Subtitles and data streams are dropped.
- Splitting: the full copy is encoded first, then split with
  `-f segment -c copy -reset_timestamps 1`. Cuts land on keyframes, which
  is accurate to the 1 s keyframe interval.
- **Resumability:** writes to hidden `.<name>.partial.mp4` and `mv`s on
  success. Skips the full encode if `full/<base>.mp4` or
  `full/<base>_part00.mp4` exists, and skips each proxy if it exists.
- `-nostdin` on every ffmpeg call so ffmpeg doesn't consume the loop's
  stdin.
- At the end, it prints the proxy-swap workflow (rename `proxy` →
  `proxy_lowres`, `full` → `proxy`).

## Editing notes

- Keep it bash-portable for Git Bash on Windows and macOS's bash 3.2.
  Avoid `mapfile`, associative arrays, `${var,,}`, and GNU-only flags.
  (`(( ))`, `[[ ]]`, arrays, and `shopt nocaseglob` are fine on 3.2.)
- Filename collisions: `talk.mov` and `talk.mp4` both map to
  `full/talk.mp4`. The second is silently skipped as "exists".
