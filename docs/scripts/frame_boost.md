# frame_boost.py

Raises a video's frame rate using one of three ffmpeg filter strategies.
Standard library only, plus ffmpeg/ffprobe.

## CLI

```
python scripts/frame_boost.py INPUT [-o OUT] [-m auto|bob|interpolate|blend]
    [--fps RATE] [--preset fast|slow] [--crf N]
```

| Flag | Default | Notes |
|---|---|---|
| `-o` | `<stem>_<round(fps)>fps.mp4` next to the input | 59.94 → `_60fps` |
| `-m/--mode` | `auto` | see below |
| `--fps` | 2× source | accepts `60` or `60000/1001`. Ignored in bob mode. Must exceed the source fps |
| `--preset` | `fast` | interpolation quality only |
| `--crf` | 18 | x264 CRF. The x264 *speed* preset is hard-coded to `veryfast` |

## Modes (`build_filter`)

| Mode | Filter | Output fps |
|---|---|---|
| `bob` | `bwdif=mode=send_field:parity=auto:deint=all` | always 2× source |
| `blend` | `framerate=fps=N/D` | target |
| `interpolate` fast | `minterpolate ... mc_mode=obmc:vsbmc=0:scd=fdiff` | target |
| `interpolate` slow | `minterpolate ... mc_mode=aobmc:vsbmc=1:scd=fdiff` | target |

`auto` → `detect_interlaced`: if ffprobe's `field_order` is
`tt/bb/tb/bt`, the video is interlaced. Otherwise it runs `idet` on the
first 300 frames, parses the **last** "Multi frame detection" summary,
and calls it interlaced if `TFF+BFF > 2×progressive` **and** one parity
is more than 80% of the interlaced hits. That parity check reduces false
positives from fine horizontal detail. (Note: the idet ffmpeg run happens
even when field_order already decides the result.)

The target fps is handled as `fractions.Fraction`
(`limit_denominator(1001)`) so NTSC rates stay exact.

## Encode (`run_ffmpeg`)

`libx264 -preset veryfast -crf N -pix_fmt yuv420p -c:a copy`, with
`-progress pipe:1` parsed for an `out_time_us` percentage readout.

If ffmpeg fails and stderr mentions "codec" or "audio", it **retries
with `-c:a aac`**. The retry uses `check=True` with no progress output,
so a second failure raises a raw `CalledProcessError` traceback.

After encoding, `probe(out)` prints the resulting size and fps.

## Editing notes

- `build_filter` takes `src_fps` but doesn't use it.
- `minterpolate` is single-threaded and very slow on long or high-res
  input. That is expected, not a bug.
- There is no handling for VFR (variable frame rate) sources. `r_frame_rate`
  may not match the real cadence. video_minifier.sh is the tool that
  normalises to CFR.
