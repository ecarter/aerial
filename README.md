# aerial

Custom video for the macOS Aerial wallpaper slot: one 30 s loop that plays as the
screensaver and lock screen, glides to a stop at login, and keeps playing as the
desktop. It works by replacing the video file of an Aerial that's already been
downloaded (default: "Mac Purple"). Apple has no supported way to add your own.

![Five rows of frames, one per temporal layer: layers drop out as playback slows from 240 to 15 fps, then return; rings mark the frames where a layer may be added back](docs/screenshot.jpg)

```sh
./encode.sh master.mov build/piece.mov    # encode + verify (x265 preset "slow")
./install.sh build/piece.mov              # swap into Mac Purple, restart WallpaperAgent
./install.sh --restore                    # put Apple's original back
./encode.sh --testcard build/testcard.mov # numbered test pattern (ms on screen)
```

For the full effect, choose the same Aerial as both the wallpaper and the screen
saver (Wallpaper > Screen Saver…).

## Where the files live (macOS 26/27)

`~/Library/Application Support/com.apple.wallpaper/aerials/`
- `manifest/entries.json`: catalog; each asset has an `id` and `accessibilityLabel`
- `videos/<id>.mov`: only for downloaded Aerials
- `thumbnails/<id>.png`: picker tiles

Not `/Library/Application Support/com.apple.idleassetsd/` (older guides).
`WallpaperAgent` caches a still of frame 0 per screen size in
`~/Library/Containers/com.apple.wallpaper.agent/Data/Library/Caches/`.

## The file format

Measured from Apple's Mac Purple: HEVC Main 10 (`hvc1`), 5632x3524, 240 fps,
7200 frames (30 s), BT.709 primaries, sRGB transfer, limited range, ~10 Mbit/s,
media timescale 240000, keyframe every 5 s.

**The part that matters: temporal layers.** The player (`WallpaperAerialsExtension`)
changes speed by reading the stream layer by layer. At login it ramps the lock
screen video down (logs `RAMP-DOWN switch from level 1 to level 2 …`), then ramps
the desktop video up. That needs:

1. **Five temporal layers** in the bitstream (ids 0-4, a 16-frame pattern), so
   the stream can play at 240/120/60/30/15 fps.
2. **Every non-base frame a TSA picture** (temporal sub-layer access). Dropping a
   layer is always legal; adding one back only at a TSA picture. Apple's files
   are TSA throughout.
3. **The container tables** `tscl` / `tsas` sample groups and `sdtp`, written by
   AVAssetWriter from per-sample CoreMedia attachments.
4. **Apple's container layout.** Decode and presentation times both start at 0 (frames
   shown before they decode get negative offsets, `cslg` shift), the edit list starts at
   media time 0, only `tscl` + `tsas` groups, and `sdtp` carries only "not depended on".
   The player reads raw media times; anything else plays and ramps but leaves the
   desktop grey after login. Proved by re-muxing Apple's own bitstream: grey with the
   old layout. `tools/movinfo.py --check` enforces it.

What goes wrong without them, all seen in testing:

| File | Login | Desktop |
|---|---|---|
| ffmpeg + VideoToolbox, no B-frames | fast fade from black | still frame |
| VideoToolbox with B-frames | flash | grey (`VideoSampleReadingErrors Code=4`) |
| x265 5 layers, B-pyramid (some frames not TSA) | smooth glide | grey: switch-up hits a non-TSA frame |
| x265 5 layers, `b-pyramid=0`, timeline shifted + edit list, extra `stsa`/`sdtp` bits | smooth glide | grey: the still the player holds after the ramp is empty |
| x265 5 layers, `b-pyramid=0`, container laid out like Apple's | smooth glide | the video (the frame where the ramp stopped) |

Read the player's log with
`log show --last 10m --predicate 'process == "WallpaperAerialsExtension" AND subsystem == "com.apple.wallpaper"'`.

## The pipeline

- **x265** (`temporal-layers=5:bframes=15:b-pyramid=0`): Apple's hardware
  encoder only writes one layer. Without the pyramid every in-between frame
  references only base frames, so each one is a valid TSA switch point.
- **`tools/display_order.py`**: libx265 inside ffmpeg writes wrong timestamps for
  this GOP. This rebuilds each frame's display index from the slice POC
  (via ffmpeg's `trace_headers`).
- **`tools/aerialmux.swift`**: reads the compressed frames, attaches temporal
  level / TSA / droppable info to each, retimes on a clean 240 fps grid, and
  writes the .mov through AVAssetWriter, which produces the tables above.
- **`tools/switch_test.py`**: for every non-base frame, decodes the stream a
  player would see when switching up a layer there. Fails on any missing
  reference. `encode.sh` runs it on the first 300 frames.
- **`tools/atoms.py`**: prints a .mov's atom tree. **`tools/movinfo.py`**: timing and
  sample-table details (compare with Apple's); `--check` gates the layout.
- **`tools/layer_test.py`**: decodes the whole stream at each reduced layer count.
- **`tools/layer_diagram.py`**: draws the picture above from a real file's layers; refuses a
  file without five layers or with a non-base frame that isn't TSA.

## Known limits


- Logging in during the last ~1.7 s of the loop skips the ramp
  (`SkipRampDown: Next video has started playing`) and snaps to frame 0. Same
  for Apple's videos. A seamless, slow loop hides it.
- Screensaver, lock screen and desktop are separate players at different points
  in the loop, so the piece should move slowly enough that a handoff between two
  nearby moments doesn't read as a cut.
- On a 3440x1440 display only the middle ~67% of the frame's height shows.
- macOS updates or a catalog refresh can put Apple's file back. Rerun `install.sh`.

## License

MIT. See [LICENSE](LICENSE).
