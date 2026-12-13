#!/usr/bin/env bash
# video_minifier.sh
# Makes OpenShot-friendly copies of every video in a folder:
#   full/   constant-frame-rate H.264, keyframe every second (edit-friendly, full quality)
#   proxy/  low-res copies with IDENTICAL file names (for smooth editing; swap before export)
# Optionally splits long videos into chunks first.
set -uo pipefail

usage() {
  cat <<EOF
Usage: $(basename "$0") [options] [input_dir]

  -o DIR   output directory          (default: <input_dir>/openshot_ready)
  -r FPS   force frame rate, e.g. 30 or 30000/1001
                                     (default: source rate snapped to nearest standard)
  -s SECS  split into chunks of SECS seconds, e.g. 600 for 10 min (default: no split)
  -p H     proxy height in pixels    (default: 720)
  -q CRF   quality of full copy, lower = better/bigger (default: 18)
  -n       skip proxies
  -h       show this help

Already-finished outputs are skipped, so you can safely re-run after an interruption.
EOF
  exit "${1:-0}"
}

OUT=""; FORCE_FPS=""; SEG=0; PH=720; CRF=18; PROXY=1
while getopts "o:r:s:p:q:nh" opt; do
  case $opt in
    o) OUT=$OPTARG ;;
    r) FORCE_FPS=$OPTARG ;;
    s) SEG=$OPTARG ;;
    p) PH=$OPTARG ;;
    q) CRF=$OPTARG ;;
    n) PROXY=0 ;;
    h) usage 0 ;;
    *) usage 1 ;;
  esac
done
shift $((OPTIND - 1))

IN=${1:-.}
[[ -d $IN ]] || { echo "Not a directory: $IN" >&2; exit 1; }
OUT=${OUT:-$IN/openshot_ready}

for t in ffmpeg ffprobe; do
  command -v "$t" >/dev/null || { echo "Missing $t — install ffmpeg first." >&2; exit 1; }
done

# ffmpeg 5.1+ uses -fps_mode; older builds use -vsync
if ffmpeg -hide_banner -h full 2>/dev/null | grep -q -- '-fps_mode'; then
  CFR=(-fps_mode cfr)
else
  CFR=(-vsync cfr)
fi
KEYS=(-force_key_frames "expr:gte(t,n_forced*1)")   # keyframe every 1 s → smooth scrubbing

mkdir -p "$OUT/full"
(( PROXY )) && mkdir -p "$OUT/proxy"

# Source frame rate, snapped to the nearest standard rate (keeps 29.97 as 29.97, etc.)
src_fps() {
  local r
  r=$(ffprobe -v error -select_streams v:0 -show_entries stream=avg_frame_rate \
        -of csv=p=0 "$1" 2>/dev/null)
  awk -v r="$r" 'BEGIN {
    split(r, a, "/"); f = (a[2] > 0) ? a[1] / a[2] : 30
    n = split("24000/1001 24 25 30000/1001 30 50 60000/1001 60", c, " ")
    best = "30"; bd = 1e9
    for (i = 1; i <= n; i++) {
      split(c[i], b, "/"); v = (b[2] ? b[1] / b[2] : b[1])
      d = (f > v) ? f - v : v - f
      if (d < bd) { bd = d; best = c[i] }
    }
    print best
  }'
}

make_proxy() {
  local src=$1 dst tmp
  dst="$OUT/proxy/$(basename "$src")"
  [[ -e $dst ]] && { echo "   proxy exists: $(basename "$dst")"; return 0; }
  tmp="$OUT/proxy/.$(basename "$src" .mp4).partial.mp4"
  echo "   proxy -> $(basename "$dst")"
  ffmpeg -hide_banner -loglevel error -stats -nostdin -y -i "$src" \
    -map 0:v:0 -map '0:a?' \
    -vf "scale=-2:$PH" -c:v libx264 -preset veryfast -crf 23 -pix_fmt yuv420p \
    "${KEYS[@]}" -c:a copy -movflags +faststart "$tmp" \
    && mv "$tmp" "$dst" || { rm -f "$tmp"; return 1; }
}

process() {
  local f=$1 base fps tmp
  base=$(basename "${f%.*}")
  fps=${FORCE_FPS:-$(src_fps "$f")}
  echo "== $base  (fps: $fps)"

  # 1) Constant-frame-rate, edit-friendly full-quality copy (optionally split)
  if [[ -e "$OUT/full/$base.mp4" || -e "$OUT/full/${base}_part00.mp4" ]]; then
    echo "   full copy exists, skipping encode"
  else
    tmp="$OUT/full/.$base.partial.mp4"
    echo "   encoding full copy..."
    ffmpeg -hide_banner -loglevel error -stats -nostdin -y -i "$f" \
      -map 0:v:0 -map '0:a?' \
      -c:v libx264 -preset fast -crf "$CRF" -pix_fmt yuv420p \
      "${CFR[@]}" -r "$fps" "${KEYS[@]}" \
      -c:a aac -b:a 192k -ar 48000 -movflags +faststart "$tmp" \
      || { rm -f "$tmp"; return 1; }

    if (( SEG > 0 )); then
      echo "   splitting into ${SEG}s chunks..."
      ffmpeg -hide_banner -loglevel error -nostdin -y -i "$tmp" -map 0 -c copy \
        -f segment -segment_time "$SEG" -reset_timestamps 1 \
        "$OUT/full/${base}_part%02d.mp4" || return 1
      rm -f "$tmp"
    else
      mv "$tmp" "$OUT/full/$base.mp4"
    fi
  fi

  # 2) Proxies with matching names
  if (( PROXY )); then
    local p
    for p in "$OUT/full/$base.mp4" "$OUT/full/${base}"_part*.mp4; do
      [[ -e $p ]] && { make_proxy "$p" || return 1; }
    done
  fi
}

shopt -s nullglob nocaseglob
files=("$IN"/*.{mp4,mov,mkv,avi,m4v,mts,m2ts,webm,3gp,wmv,flv})
(( ${#files[@]} )) || { echo "No video files found in $IN"; exit 0; }

failed=()
for f in "${files[@]}"; do
  process "$f" || { echo "   !! FAILED: $f" >&2; failed+=("$f"); }
done

echo
echo "Done. Output in: $OUT"
if (( PROXY )); then
  cat <<EOF
Proxy workflow:
  1. Import files from  $OUT/proxy  into OpenShot and edit.
  2. Before exporting, close OpenShot, then swap folders:
       mv "$OUT/proxy" "$OUT/proxy_lowres" && mv "$OUT/full" "$OUT/proxy"
  3. Reopen the project and export (it now reads the full-quality files).
EOF
fi
if (( ${#failed[@]} )); then
  echo
  echo "Failed (${#failed[@]}):"; printf '  %s\n' "${failed[@]}"
  exit 1
fi