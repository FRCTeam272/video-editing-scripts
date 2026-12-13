# docs/ — context for LLM coding agents

These files are written for AI assistants (and developers) changing the
code in this repo. End-user instructions live in the root
[README.md](../README.md); keep that file non-technical.

Read in this order:

1. [architecture.md](architecture.md): repo layout, runtime requirements,
   conventions, and how the scripts hand data to each other.
2. The per-script file for whatever you are changing:
   - [scripts/slides_to_png.md](scripts/slides_to_png.md)
   - [scripts/slide_video_composer.md](scripts/slide_video_composer.md)
   - [scripts/audio_combiner.md](scripts/audio_combiner.md)
   - [scripts/frame_boost.md](scripts/frame_boost.md)
   - [scripts/video_minifier.md](scripts/video_minifier.md)
3. [known-issues.md](known-issues.md): bugs, rough edges, and traps found
   so far. Check it before "fixing" something that looks odd.

## Keeping these docs accurate

- Refer to code by **function name**, not line number. Line numbers go
  stale after any edit.
- When you change a CLI flag, default, output filename, or file-naming
  convention, update **both** the per-script doc here and the
  user-facing root README.
- When you fix something listed in known-issues.md, delete its entry.
