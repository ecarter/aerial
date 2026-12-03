#!/bin/bash
# Encode a video into the HEVC layout macOS Aerial wallpapers need, then verify it.
#
#   ./encode.sh <input video> <out.mov> [x265 preset]
#   ./encode.sh --testcard <out.mov>          numbered 30 s test pattern
#   renderer | ./encode.sh --rgb48 <out.mov> [x265 preset]
#                                             raw rgb48le 5632x3524 frames at 240 fps on stdin
#
# The input should be a seamless 30 s loop at 240 fps; it is scaled to 5632x3524
# if it isn't already. See README.md for why each step exists.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)

if [[ ${1:-} == --testcard ]]; then
    input=(-f lavfi -i "testsrc=size=704x440:rate=240:duration=30:decimals=3")
    scale_flags=neighbor
    out=${2:?usage: ./encode.sh --testcard <out.mov>}
    preset=veryfast
elif [[ ${1:-} == --rgb48 ]]; then
    input=(-f rawvideo -pix_fmt rgb48le -s 5632x3524 -framerate 240 -i -)
    scale_flags=lanczos
    out=${2:?usage: renderer | ./encode.sh --rgb48 <out.mov> [preset]}
    preset=${3:-slow}
else
    input=(-i "${1:?usage: ./encode.sh <input> <out.mov> [preset]}")
    scale_flags=lanczos
    out=${2:?usage: ./encode.sh <input> <out.mov> [preset]}
    preset=${3:-slow}
fi

mux="$here/build/aerialmux"
if [[ ! -x $mux || $here/tools/aerialmux.swift -nt $mux ]]; then
    mkdir -p "$here/build"
    swiftc -O -o "$mux" "$here/tools/aerialmux.swift"
fi

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

# 5 temporal layers, every non-base frame a TSA switch point (b-pyramid=0),
# keyframe every 5 s, colour tags matching Apple's files.
x265_params="temporal-layers=5:bframes=15:b-pyramid=0:rc-lookahead=20"
x265_params+=":keyint=1200:min-keyint=1200:scenecut=0:open-gop=0"
x265_params+=":colorprim=bt709:transfer=iec61966-2-1:colormatrix=bt709:range=limited:log-level=error"

echo "encoding (x265 $preset)..."
nice -n 10 ffmpeg -hide_banner -loglevel error -y "${input[@]}" \
    -vf "scale=5632:3524:flags=$scale_flags:out_color_matrix=bt709:out_range=tv,setsar=1,format=yuv420p10le" \
    -c:v libx265 -profile:v main10 -tag:v hvc1 -preset "$preset" -b:v 10M \
    -x265-params "$x265_params" -an "$work/x265.mov"

python3 -I "$here/tools/display_order.py" "$work/x265.mov" > "$work/order.txt"
"$mux" "$work/x265.mov" "$out" "$work/order.txt"

echo "verifying..."
fail=0
check() { if [[ $2 == "$3" ]]; then echo "  ok   $1 = $2"; else echo "  FAIL $1 = $2 (want $3)"; fail=1; fi; }
probe() { ffprobe -v error -select_streams v -show_entries "stream=$1" -of csv=p=0 "$out"; }
check width "$(probe width)" 5632
check height "$(probe height)" 3524
check frame_rate "$(probe r_frame_rate)" 240/1
check codec_tag "$(probe codec_tag_string)" hvc1
check profile "$(probe profile)" "Main 10"
check transfer "$(probe color_transfer)" iec61966-2-1
frames=$(probe nb_frames)
if [[ $frames != 7200 ]]; then echo "  note frames = $frames (Apple's loops are 7200)"; fi
atoms=$(python3 -I "$here/tools/atoms.py" "$out")
for group in 1953719148 1953718643; do  # 'tscl' and 'tsas' sample groups
    if grep -q "sgpd.*entries=$group" <<< "$atoms"; then echo "  ok   sample group $group present"; else echo "  FAIL sample group $group missing"; fail=1; fi
done
if grep -q 'sdtp' <<< "$atoms"; then echo "  ok   sdtp present"; else echo "  FAIL sdtp missing"; fail=1; fi
if python3 -I "$here/tools/movinfo.py" --check "$out"; then echo "  ok   container laid out like Apple's"; else echo "  FAIL container layout (desktop goes grey after login)"; fail=1; fi
if python3 -I "$here/tools/switch_test.py" "$out" 300; then echo "  ok   layer switch-up decodes"; else echo "  FAIL layer switch-up"; fail=1; fi
if ffmpeg -hide_banner -loglevel error -hwaccel videotoolbox -t 2 -i "$out" -f null - 2>/dev/null; then echo "  ok   hardware decode"; else echo "  FAIL hardware decode"; fail=1; fi

if [[ $fail != 0 ]]; then echo "verification FAILED: $out"; exit 1; fi
echo "done: $out"
