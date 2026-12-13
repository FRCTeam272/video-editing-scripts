# audio_combiner.py

Extracts audio from two videos (A and B), auto-aligns B to A, and writes
one track that takes whichever source is louder in each short window, with
crossfades at the switches. Depends on numpy and ffmpeg.

(The module docstring's examples still call it `loudest_mix.py`, which
was its old name.)

## CLI

```
python scripts/audio_combiner.py VIDEO_A VIDEO_B [-o OUT] [options]
```

| Flag | Default | Meaning |
|---|---|---|
| `-o/--output` | `combined.wav` | format chosen by ffmpeg from the extension. `.wav` → `pcm_s16le` |
| `--sample-rate` | 48000 | mix sample rate |
| `--channels` | 2 | mix channel count (ffmpeg up/downmixes) |
| `--window` | 0.05 s | loudness analysis window |
| `--fade` | 0.01 s | crossfade length at switches |
| `--hysteresis` | 0 dB | other source must be louder by more than this to switch |
| `--hold` | 0 s | minimum time on a source before it may switch |
| `--offset-b` | none | manual shift of B in seconds (+ delays B). Disables auto-sync |
| `--no-sync` | off | skip alignment (offset 0) |
| `--max-offset` | none | limit the coarse sync search to ±N s |
| `--phrases` | 10 | number of phrases used for fine sync |
| `--phrase-len` | 4.0 s | phrase length |
| `--sync-only` | off | print the detected offset and exit |
| `--report` | off | print seconds per source and switch count |

## I/O

- `extract_audio`: `ffmpeg -map 0:a:0 -f f32le` to stdout, then
  `np.frombuffer`, shape `(samples, channels)`. **The whole track is held
  in memory** (see known-issues.md for sizes).
- `write_audio`: float32 PCM piped to ffmpeg stdin.
- `apply_offset`: a positive offset prepends zeros, a negative one trims
  the start.

## Sync algorithm (`find_offset`)

Runs on mono 8 kHz copies (`SYNC_SR`) that are extracted separately from
the full-quality audio.

1. **Coarse** (`coarse_offset`): cross-correlation (FFT, `_xcorr`) of the
   10 ms onset envelopes (`_onset_envelope`: positive diff of log-energy,
   z-scored). Lags are converted to seconds and optionally masked by
   `--max-offset`. About 10 ms accuracy. Also prints a "match strength".
2. **Fine**: `pick_phrases` splits A into `phrase_len` chunks and picks the
   most eventful chunk (highest envelope std) within each of `phrases`
   equal time bands, so the picks span the whole recording. Each phrase is
   located in B within ±100 ms of the coarse estimate using **GCC-PHAT**
   (`_xcorr(..., phat=True)`), with parabolic peak interpolation for
   sub-sample precision.
3. Result = median of the phrase offsets that agree within 5 ms of the
   overall median. It warns when fewer than `max(2, n//3)` agree. When at
   least 3 phrases agree within 50 ms, it fits a line to estimate **clock
   drift** and warns if it's above 20 ms/hour. Drift is only reported,
   **not corrected**.

Sign convention: `offset` = seconds B is **delayed** to match A
(`A_time = B_time + offset`). The script prints it in a form you can pass
back with `--offset-b`.

## Mix

1. Pad A and B with silence to the same length (`max` of the two).
2. `window_db`: RMS dBFS per non-overlapping window, averaged over
   channels.
3. `choose_sources`: a state machine with hysteresis and minimum hold.
   Starts on whichever source is louder in window 0.
4. `build_gain`: a per-sample weight for B (0/1), smoothed with a
   box-filter convolution of length `fade` → linear crossfades. The tail
   past the last full window keeps the last decision.
5. `a*(1-g) + b*g`, clipped to [-1, 1].

This **selects** one source, it doesn't blend them. There is no loudness
normalisation, so if one mic is much hotter overall it will win nearly
every window. `--hysteresis` can compensate.

## Editing notes

- The output timeline equals A's timeline. The root README's mux recipe
  relies on that.
- `np.convolve(..., mode="same")` across the whole track is O(n·fade). It
  is fine at default sizes but slow for large `--fade`.
