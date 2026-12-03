#!/bin/bash
# Swap a video into a downloaded Aerial's slot, or put Apple's original back.
#
#   ./install.sh <file.mov> [aerial name]     default name: "Mac Purple"
#   ./install.sh --restore [aerial name]
#
# The Aerial must already be downloaded in System Settings > Wallpaper.
# Apple's original is copied to backup/ the first time a slot is replaced.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
aerials="$HOME/Library/Application Support/com.apple.wallpaper/aerials"

if [[ ${1:-} == --restore ]]; then src=""; name=${2:-Mac Purple}
else src=${1:?usage: ./install.sh <file.mov> [aerial name] | --restore [aerial name]}; name=${2:-Mac Purple}; fi

id=$(python3 -I -c '
import json, sys
assets = json.load(open(sys.argv[1]))["assets"]
match = [a["id"] for a in assets if a.get("accessibilityLabel") == sys.argv[2]]
print(match[0] if match else "")' "$aerials/manifest/entries.json" "$name")
[[ -n $id ]] || { echo "no Aerial named \"$name\" in the catalog"; exit 1; }
slot="$aerials/videos/$id.mov"
[[ -f $slot ]] || { echo "\"$name\" isn't downloaded yet: download it in System Settings > Wallpaper first"; exit 1; }

backup="$here/backup/${name// /}-original.mov"
mkdir -p "$here/backup"
if [[ -z $src ]]; then
    [[ -f $backup ]] || { echo "no backup at $backup; delete $slot and re-download \"$name\" instead"; exit 1; }
    src=$backup
elif [[ ! -f $backup ]]; then
    cp -p "$slot" "$backup"
    echo "backed up Apple's \"$name\" to $backup"
fi

cat "$src" > "$slot"   # keeps the slot file's owner and permissions
if ! cmp -s "$src" "$slot"; then echo "copy did not verify"; exit 1; fi
killall WallpaperAgent 2>/dev/null || true
echo "installed $(basename "$src") as \"$name\"; WallpaperAgent restarted"
