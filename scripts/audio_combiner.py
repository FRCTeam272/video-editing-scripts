#!/usr/bin/env python3
"""
Extract the audio from two video files and build one audio track that, for
each short time window, uses whichever source is louder (higher dB).

Requires: ffmpeg on PATH, numpy.

Example:
    python loudest_mix.py cam1.mp4 cam2.mp4 -o combined.wav
    python loudest_mix.py a.mov b.mov -o out.mp3 --window 0.1 --hold 0.5 --offset-b 1.25
"""
import argparse
import shutil
import subprocess
import sys

import numpy as np


def extract_audio(path: str, sample_rate: int, channels: int) -> np.ndarray:
    """Decode the first audio stream of `path` to float32 PCM, shape (samples, channels)."""
    cmd = [
        "ffmpeg", "-v", "error", "-i", path,
        "-map", "0:a:0", "-vn",
        "-f", "f32le", "-acodec", "pcm_f32le",
        "-ar", str(sample_rate), "-ac", str(channels),
        "pipe:1",
    ]
    proc = subprocess.run(cmd, capture_output=True)
    if proc.returncode != 0:
        sys.exit(f"ffmpeg failed to read audio from {path}:\n{proc.stderr.decode(errors='replace')}")
    audio = np.frombuffer(proc.stdout, dtype=np.float32)
    if audio.size == 0:
        sys.exit(f"No audio decoded from {path}")
    return audio.reshape(-1, channels)


def write_audio(path: str, audio: np.ndarray, sample_rate: int) -> None:
    """Encode float32 PCM to `path`; format is chosen by ffmpeg from the extension."""
    channels = audio.shape[1]
    cmd = [
        "ffmpeg", "-v", "error", "-y",
        "-f", "f32le", "-ar", str(sample_rate), "-ac", str(channels), "-i", "pipe:0",
    ]
    if path.lower().endswith(".wav"):
        cmd += ["-acodec", "pcm_s16le"]
    cmd.append(path)
    proc = subprocess.run(cmd, input=audio.astype(np.float32).tobytes(), capture_output=True)
    if proc.returncode != 0:
        sys.exit(f"ffmpeg failed to write {path}:\n{proc.stderr.decode(errors='replace')}")


def apply_offset(audio: np.ndarray, offset_s: float, sample_rate: int) -> np.ndarray:
    """Positive offset delays the track (pads silence at the start); negative trims the start."""
    n = int(round(abs(offset_s) * sample_rate))
    if offset_s > 0:
        return np.vstack([np.zeros((n, audio.shape[1]), np.float32), audio])
    if offset_s < 0:
        return audio[n:]
    return audio


# ---------------------------------------------------------------------------
# Automatic sync
# ---------------------------------------------------------------------------
SYNC_SR = 8000          # analysis rate for syncing (plenty for speech/onsets)
ENV_HOP = 80            # 10 ms envelope frames at SYNC_SR


def _xcorr(a: np.ndarray, b: np.ndarray, phat: bool = False) -> np.ndarray:
    """c[k] = sum_n a[n + k] * b[n] (circular, length >= len(a)+len(b)). Peak k = where b sits inside a."""
    n = 1 << int(np.ceil(np.log2(len(a) + len(b))))
    spec = np.fft.rfft(a, n) * np.conj(np.fft.rfft(b, n))
    if phat:  # GCC-PHAT: whiten so sharp transients dominate; robust to different mics/EQ
        spec /= np.maximum(np.abs(spec), 1e-12)
    return np.fft.irfft(spec, n)


def _onset_envelope(x: np.ndarray) -> np.ndarray:
    """10 ms log-energy onset strength: rises in loudness (syllables, claps, hits)."""
    n = len(x) // ENV_HOP
    e = np.log10(np.mean(x[: n * ENV_HOP].reshape(n, ENV_HOP) ** 2, axis=1) + 1e-10)
    onset = np.maximum(np.diff(e, prepend=e[:1]), 0)
    return (onset - onset.mean()) / (onset.std() + 1e-12)


def coarse_offset(a: np.ndarray, b: np.ndarray, max_offset: float | None) -> tuple[float, float]:
    """Whole-track onset-envelope correlation. Returns (offset seconds, peak strength)."""
    ea, eb = _onset_envelope(a), _onset_envelope(b)
    c = _xcorr(ea, eb)
    n = len(c)
    lags = np.arange(n)
    lags[lags > n // 2] -= n
    if max_offset is not None:
        c = np.where(np.abs(lags) * ENV_HOP / SYNC_SR <= max_offset, c, -np.inf)
    k = int(np.argmax(c))
    overlap = max(1, min(len(ea), len(eb)))
    return lags[k] * ENV_HOP / SYNC_SR, float(c[k] / overlap)


def pick_phrases(a: np.ndarray, length: int, count: int) -> list[int]:
    """Start indices of the most 'eventful' non-overlapping chunks of A, spread across the track."""
    env = _onset_envelope(a)
    frames = length // ENV_HOP
    n_chunks = len(env) // frames
    if n_chunks == 0:
        return []
    scores = env[: n_chunks * frames].reshape(n_chunks, frames).std(axis=1)
    # Rank within equal time bands so phrases cover the whole recording (lets us see drift).
    bands = np.array_split(np.arange(n_chunks), min(count, n_chunks))
    return [int(band[np.argmax(scores[band])]) * length for band in bands if len(band)]


def find_offset(a: np.ndarray, b: np.ndarray, max_offset: float | None = None,
                phrase_len: float = 4.0, phrases: int = 10, verbose: bool = True) -> float:
    """
    Estimate how many seconds B must be delayed to line up with A (A time = B time + offset).
    1) Coarse: correlate the onset envelopes of the full tracks (~10 ms accuracy).
    2) Fine: take distinctive phrases from A, locate each in B near the coarse
       estimate with GCC-PHAT (sub-ms accuracy), and take the median.
    """
    coarse, strength = coarse_offset(a, b, max_offset)
    if verbose:
        print(f"  coarse offset: {coarse:+.3f}s (match strength {strength:.2f})")

    L = int(phrase_len * SYNC_SR)
    search = int(0.1 * SYNC_SR)  # refine within ±100 ms of the coarse estimate
    shift = int(round(coarse * SYNC_SR))
    results = []
    for start_a in pick_phrases(a, L, phrases):
        seg = a[start_a:start_a + L]
        r0 = start_a - shift - search            # where this phrase should be in B, minus margin
        r1 = start_a - shift + L + search
        if r0 < 0 or r1 > len(b) or np.std(seg) < 1e-5:
            continue
        region = b[r0:r1]
        c = _xcorr(region, seg, phat=True)[: r1 - r0 - L + 1]
        p = int(np.argmax(c))
        # parabolic interpolation for sub-sample precision
        if 0 < p < len(c) - 1:
            y0, y1, y2 = c[p - 1], c[p], c[p + 1]
            denom = y0 - 2 * y1 + y2
            p = p + (0.5 * (y0 - y2) / denom if denom != 0 else 0.0)
        peak_ratio = c.max() / (np.median(np.abs(c)) + 1e-12)
        results.append(((start_a - (r0 + p)) / SYNC_SR, start_a / SYNC_SR, peak_ratio))

    if not results:
        if verbose:
            print("  no phrases could be refined; using coarse offset")
        return coarse

    offsets = np.array([r[0] for r in results])
    med = float(np.median(offsets))
    agree = np.abs(offsets - med) < 0.005
    if verbose:
        for off, t, pr in results:
            mark = "ok" if abs(off - med) < 0.005 else "--"
            print(f"  phrase @ {t:7.1f}s in A -> offset {off:+.4f}s  (peak {pr:5.1f}) {mark}")
        print(f"  {agree.sum()}/{len(offsets)} phrases agree within 5 ms")
        good = [(t, off) for off, t, _ in results if abs(off - med) < 0.05]
        if len(good) >= 3:
            ts, offs = np.array(good).T
            drift = np.polyfit(ts, offs, 1)[0] * 3600
            if abs(drift) > 0.02:
                print(f"  warning: clocks drift ~{drift * 1000:.0f} ms/hour; long recordings may slip out of sync")
    if agree.sum() < max(2, len(offsets) // 3):
        print("  warning: low agreement between phrases; the sync may be unreliable "
              "(check that both videos recorded the same event, or pass --offset-b manually)")
    return float(np.median(offsets[agree])) if agree.any() else med


def window_db(audio: np.ndarray, win: int) -> np.ndarray:
    """RMS level in dBFS for each non-overlapping window (channels averaged)."""
    n_win = len(audio) // win
    frames = audio[: n_win * win].reshape(n_win, win, -1)
    rms = np.sqrt(np.mean(frames.astype(np.float64) ** 2, axis=(1, 2)))
    return 20 * np.log10(np.maximum(rms, 1e-10))


def choose_sources(db_a: np.ndarray, db_b: np.ndarray, hysteresis_db: float, hold_windows: int) -> np.ndarray:
    """
    Per-window choice: 0 = A, 1 = B.
    Only switches when the other source is louder by more than `hysteresis_db`
    and the current choice has been held for at least `hold_windows` windows.
    """
    choice = np.empty(len(db_a), dtype=np.int8)
    current = 0 if db_a[0] >= db_b[0] else 1
    held = 0
    for i in range(len(db_a)):
        diff = db_b[i] - db_a[i]  # >0 means B louder
        held += 1
        if held >= hold_windows:
            if current == 0 and diff > hysteresis_db:
                current, held = 1, 0
            elif current == 1 and -diff > hysteresis_db:
                current, held = 0, 0
        choice[i] = current
    return choice


def build_gain(choice: np.ndarray, win: int, total: int, fade: int) -> np.ndarray:
    """Per-sample weight for source B (A gets 1 - weight), with linear crossfades at switches."""
    gain = np.repeat(choice.astype(np.float32), win)
    if len(gain) < total:  # leftover tail samples keep the last decision
        gain = np.concatenate([gain, np.full(total - len(gain), gain[-1] if len(gain) else 0, np.float32)])
    gain = gain[:total]
    if fade > 1:
        kernel = np.ones(fade, dtype=np.float32) / fade
        gain = np.convolve(gain, kernel, mode="same").astype(np.float32)
    return gain


def main() -> None:
    p = argparse.ArgumentParser(description="Combine audio from two videos, keeping the louder one per time window.")
    p.add_argument("video_a")
    p.add_argument("video_b")
    p.add_argument("-o", "--output", default="combined.wav", help="Output audio file (wav, mp3, flac, m4a...). Default: combined.wav")
    p.add_argument("--sample-rate", type=int, default=48000)
    p.add_argument("--channels", type=int, default=2)
    p.add_argument("--window", type=float, default=0.05, help="Analysis window in seconds (default 0.05)")
    p.add_argument("--fade", type=float, default=0.01, help="Crossfade length in seconds at each switch (default 0.01)")
    p.add_argument("--hysteresis", type=float, default=0.0, help="dB margin needed before switching (default 0)")
    p.add_argument("--hold", type=float, default=0.0, help="Minimum seconds to stay on a source before switching (default 0)")
    p.add_argument("--offset-b", type=float, default=None,
                   help="Manual shift of B in seconds (+ delays B, - advances it). Disables auto-sync.")
    p.add_argument("--no-sync", action="store_true", help="Don't auto-align the tracks")
    p.add_argument("--max-offset", type=float, default=None,
                   help="Limit the auto-sync search to ±this many seconds (faster, avoids false matches)")
    p.add_argument("--phrases", type=int, default=10, help="Number of phrases from A to match in B (default 10)")
    p.add_argument("--phrase-len", type=float, default=4.0, help="Length of each phrase in seconds (default 4)")
    p.add_argument("--sync-only", action="store_true", help="Just print the detected offset and exit")
    p.add_argument("--report", action="store_true", help="Print how much time came from each source")
    args = p.parse_args()

    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg not found on PATH")

    sr, ch = args.sample_rate, args.channels

    offset = args.offset_b if args.offset_b is not None else 0.0
    if args.offset_b is None and not args.no_sync:
        print("Syncing: matching phrases between the two tracks ...")
        sa = extract_audio(args.video_a, SYNC_SR, 1)[:, 0]
        sb = extract_audio(args.video_b, SYNC_SR, 1)[:, 0]
        offset = find_offset(sa, sb, args.max_offset, args.phrase_len, args.phrases)
        del sa, sb
        print(f"Detected offset: B {'delayed' if offset >= 0 else 'advanced'} by {abs(offset):.4f}s "
              f"(re-use with --offset-b {offset:.4f})")
    if args.sync_only:
        return

    print(f"Extracting audio from {args.video_a} ...")
    a = extract_audio(args.video_a, sr, ch)
    print(f"Extracting audio from {args.video_b} ...")
    b = apply_offset(extract_audio(args.video_b, sr, ch), offset, sr)

    # Pad the shorter track with silence so both cover the full duration.
    total = max(len(a), len(b))
    a = np.pad(a, ((0, total - len(a)), (0, 0)))
    b = np.pad(b, ((0, total - len(b)), (0, 0)))

    win = max(1, int(round(args.window * sr)))
    db_a, db_b = window_db(a, win), window_db(b, win)
    if len(db_a) == 0:
        sys.exit("Audio is shorter than one analysis window")

    hold_windows = max(1, int(round(args.hold / args.window))) if args.hold > 0 else 1
    choice = choose_sources(db_a, db_b, args.hysteresis, hold_windows)
    gain_b = build_gain(choice, win, total, int(round(args.fade * sr)))[:, None]

    combined = a * (1.0 - gain_b) + b * gain_b
    np.clip(combined, -1.0, 1.0, out=combined)

    write_audio(args.output, combined, sr)

    if args.report:
        secs_b = choice.sum() * args.window
        secs_a = len(choice) * args.window - secs_b
        switches = int(np.count_nonzero(np.diff(choice)))
        print(f"Source A: {secs_a:.1f}s, Source B: {secs_b:.1f}s, switches: {switches}")
    print(f"Wrote {args.output} ({total / sr:.2f}s)")


if __name__ == "__main__":
    main()
