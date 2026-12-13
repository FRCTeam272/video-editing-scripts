#!/usr/bin/env python3
"""
frame_boost.py - Increase the frame rate of an MP4.

Two ways to get more frames:

  bob          For INTERLACED sources (camcorder, broadcast, DVD). Each field
               becomes its own full frame, so 29.97i -> 59.94p. These are real
               captured moments, not synthesized ones.

  interpolate  For PROGRESSIVE sources. Motion-compensated interpolation builds
               new in-between frames (e.g. 24 -> 60 fps). Looks smooth, but can
               show warping artifacts on fast or complex motion.

  blend        Cheap fallback: in-between frames are cross-fades of neighbors.
               Fast, no warping, but motion looks ghosted rather than smooth.

  auto         (default) Runs FFmpeg's interlace detector on a sample of the
               video and picks 'bob' or 'interpolate'.

Requires ffmpeg and ffprobe on PATH.

Examples:
  python frame_boost.py input.mp4                     # auto, doubles fps
  python frame_boost.py input.mp4 -o out.mp4 --fps 60
  python frame_boost.py old_tape.mp4 --mode bob
  python frame_boost.py clip.mp4 --mode interpolate --fps 120 --preset slow
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
from fractions import Fraction
from pathlib import Path


def require_tools():
    missing = [t for t in ("ffmpeg", "ffprobe") if shutil.which(t) is None]
    if missing:
        sys.exit(f"Error: {', '.join(missing)} not found on PATH. Install FFmpeg first.")


def probe(path: Path) -> dict:
    """Return basic info about the first video stream."""
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,r_frame_rate,field_order,nb_frames:format=duration",
         "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout
    data = json.loads(out)
    if not data.get("streams"):
        sys.exit(f"Error: no video stream found in {path}")
    s = data["streams"][0]
    return {
        "width": s.get("width"),
        "height": s.get("height"),
        "fps": Fraction(s.get("r_frame_rate", "0/1")),
        "field_order": s.get("field_order", "unknown"),
        "duration": float(data.get("format", {}).get("duration", 0) or 0),
    }


def detect_interlaced(path: Path, field_order: str = "unknown", sample_frames: int = 300) -> bool:
    """Use FFmpeg's idet filter on a sample of frames to guess if the video is interlaced."""
    result = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", str(path),
         "-vf", "idet", "-frames:v", str(sample_frames), "-an", "-f", "null", "-"],
        capture_output=True, text=True,
    )
    # idet can print its summary more than once; the last non-empty one is the real result.
    matches = re.findall(
        r"Multi frame detection:\s*TFF:\s*(\d+)\s*BFF:\s*(\d+)\s*Progressive:\s*(\d+)",
        result.stderr,
    )
    # Container says interlaced -> trust it.
    if field_order in ("tt", "bb", "tb", "bt"):
        return True

    counts = [tuple(map(int, m)) for m in matches if sum(map(int, m)) > 0]
    if not counts:
        return False
    tff, bff, prog = counts[-1]
    inter = tff + bff
    if inter == 0:
        return False
    # Real interlaced footage has a consistent field order. A mix of TFF and BFF
    # hits is usually fine horizontal detail being misread, so require one
    # parity to dominate and interlaced frames to clearly outnumber progressive.
    parity_consistency = max(tff, bff) / inter
    return inter > 2 * prog and parity_consistency > 0.8


def build_filter(mode: str, target_fps: Fraction, src_fps: Fraction, preset: str) -> str:
    if mode == "bob":
        # bwdif in mode 1 emits one frame per field (doubles frame rate).
        # deint=all treats every frame as interlaced.
        return "bwdif=mode=send_field:parity=auto:deint=all"

    fps_str = f"{target_fps.numerator}/{target_fps.denominator}"

    if mode == "blend":
        return f"framerate=fps={fps_str}"

    # interpolate
    if preset == "fast":
        # Motion-compensated, but with cheaper motion estimation.
        return (f"minterpolate=fps={fps_str}:mi_mode=mci:mc_mode=obmc:"
                f"me_mode=bidir:me=epzs:vsbmc=0:scd=fdiff")
    # slow / quality
    return (f"minterpolate=fps={fps_str}:mi_mode=mci:mc_mode=aobmc:"
            f"me_mode=bidir:me=epzs:vsbmc=1:scd=fdiff")


def run_ffmpeg(src: Path, dst: Path, vf: str, crf: int, duration: float):
    cmd = [
        "ffmpeg", "-hide_banner", "-y", "-i", str(src),
        "-vf", vf,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf),
        "-pix_fmt", "yuv420p",
        "-c:a", "copy",
        "-progress", "pipe:1", "-nostats",
        str(dst),
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    # Simple progress readout from ffmpeg's -progress output
    for line in proc.stdout:
        if line.startswith("out_time_us=") and duration > 0:
            try:
                t = int(line.split("=")[1]) / 1_000_000
                pct = min(100.0, 100.0 * t / duration)
                print(f"\r  progress: {pct:5.1f}%", end="", flush=True)
            except ValueError:
                pass
    proc.wait()
    print()
    if proc.returncode != 0:
        err = proc.stderr.read()
        # Audio copy can fail for odd codecs; retry re-encoding audio
        if "-c:a" in cmd and ("codec" in err.lower() or "audio" in err.lower()):
            print("  Audio copy failed, retrying with AAC audio...")
            cmd[cmd.index("-c:a") + 1] = "aac"
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
        else:
            sys.exit(f"ffmpeg failed:\n{err[-2000:]}")


def main():
    ap = argparse.ArgumentParser(description="Increase the frame rate of an MP4 video.")
    ap.add_argument("input", type=Path, help="input video (MP4 or anything FFmpeg reads)")
    ap.add_argument("-o", "--output", type=Path, help="output path (default: <input>_<fps>fps.mp4)")
    ap.add_argument("-m", "--mode", choices=["auto", "bob", "interpolate", "blend"], default="auto")
    ap.add_argument("--fps", type=str, default=None,
                    help="target fps for interpolate/blend, e.g. 60 or 60000/1001 (default: 2x source)")
    ap.add_argument("--preset", choices=["fast", "slow"], default="fast",
                    help="interpolation quality vs. speed (default: fast)")
    ap.add_argument("--crf", type=int, default=18, help="x264 quality, lower = better (default: 18)")
    args = ap.parse_args()

    require_tools()
    if not args.input.is_file():
        sys.exit(f"Error: {args.input} not found")

    info = probe(args.input)
    src_fps = info["fps"]
    print(f"Input: {info['width']}x{info['height']} @ {float(src_fps):.3f} fps, "
          f"{info['duration']:.1f}s, field_order={info['field_order']}")

    mode = args.mode
    if mode == "auto":
        print("Checking for interlacing...")
        mode = "bob" if detect_interlaced(args.input, info["field_order"]) else "interpolate"
        print(f"  -> {'interlaced' if mode == 'bob' else 'progressive'} source, using '{mode}'")

    if mode == "bob":
        if args.fps:
            print("  Note: --fps is ignored in bob mode (output is always 2x source).")
        target_fps = src_fps * 2
    else:
        target_fps = Fraction(args.fps).limit_denominator(1001) if args.fps else src_fps * 2
        if target_fps <= src_fps:
            sys.exit(f"Error: target fps ({float(target_fps):.3f}) must exceed source ({float(src_fps):.3f})")

    out = args.output or args.input.with_name(
        f"{args.input.stem}_{round(float(target_fps))}fps.mp4")

    vf = build_filter(mode, target_fps, src_fps, args.preset)
    print(f"Mode: {mode}  |  {float(src_fps):.3f} -> {float(target_fps):.3f} fps")
    print(f"Writing {out}")
    run_ffmpeg(args.input, out, vf, args.crf, info["duration"])

    final = probe(out)
    print(f"Done: {final['width']}x{final['height']} @ {float(final['fps']):.3f} fps")


if __name__ == "__main__":
    main()