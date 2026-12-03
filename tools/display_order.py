"""Print the display index of every frame of an HEVC .mov, in decode order.

Reads ffmpeg's trace_headers output and rebuilds the full picture order count
(POC) from slice_pic_order_cnt_lsb, so the result doesn't depend on container
timestamps (libx265 in ffmpeg gets those wrong for deep B-pyramids).
Assumes closed GOPs: every IDR starts a new display run after all earlier frames.

usage: python3 -I display_order.py <in.mov> > order.txt
"""
import re
import subprocess
import sys

proc = subprocess.run(
    ["ffmpeg", "-hide_banner", "-i", sys.argv[1], "-c", "copy", "-bsf:v", "trace_headers", "-f", "null", "-"],
    capture_output=True, text=True,
)
field = re.compile(r"\]\s+\d+\s+(\w+)\s+[01]+ = (-?\d+)")

max_lsb = None
frames = []  # (nal_type, tid, poc_lsb or None) in decode order
cur = None
for line in proc.stderr.splitlines():
    if "Packet:" in line:
        if cur is not None:
            frames.append(cur)
        cur = {"nal": None, "tid": None, "lsb": None}
        continue
    m = field.search(line)
    if not m:
        continue
    name, val = m.group(1), int(m.group(2))
    if name == "log2_max_pic_order_cnt_lsb_minus4":
        max_lsb = 1 << (val + 4)
    elif cur is not None and name == "nal_unit_type" and val < 32 and cur["nal"] is None:
        cur["nal"] = val
        cur["want_tid"] = True
    elif cur is not None and name == "nuh_temporal_id_plus1" and cur.get("want_tid"):
        cur["tid"] = val - 1
        cur["want_tid"] = False
    elif cur is not None and name == "slice_pic_order_cnt_lsb" and cur["lsb"] is None:
        cur["lsb"] = val
if cur is not None:
    frames.append(cur)

if max_lsb is None:
    sys.exit("no SPS found")

out = []
idr_start = 0
prev_lsb = prev_msb = 0
for i, f in enumerate(frames):
    if f["nal"] is None:
        sys.exit(f"packet {i} has no slice")
    if f["nal"] in (19, 20):  # IDR: POC resets to 0
        idr_start = i
        poc = 0
        prev_lsb = prev_msb = 0
    else:
        lsb = f["lsb"]
        if lsb < prev_lsb and prev_lsb - lsb >= max_lsb // 2:
            msb = prev_msb + max_lsb
        elif lsb > prev_lsb and lsb - prev_lsb > max_lsb // 2:
            msb = prev_msb - max_lsb
        else:
            msb = prev_msb
        poc = msb + lsb
        # Only TemporalId 0 reference pictures update the POC anchor (HEVC 8.3.1).
        if f["tid"] == 0 and f["nal"] % 2 == 1 or (f["tid"] == 0 and f["nal"] >= 16):
            prev_lsb, prev_msb = lsb, msb
    out.append(idr_start + poc)

if sorted(out) != list(range(len(out))):
    sys.exit(f"display indexes are not a permutation of 0..{len(out) - 1}")
print("\n".join(map(str, out)))
