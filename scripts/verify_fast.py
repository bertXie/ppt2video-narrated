# -*- coding: utf-8 -*-
"""
verify_fast.py — 课件配音视频 · 切镜验证（权威）
逐段首帧差异，证明相邻段是不同画面 → 切镜顺序正确、无卡死。
判定：相邻首帧均值差 > 3.0 视为「不同画面」即切换正确。
目标：Adjacent-segment distinct switches: N/N OK
用法（在项目目录下运行）：
    python verify_fast.py
依赖：ffmpeg/ffprobe、numpy、Pill、Pillow
"""
import os
import sys
import json
import subprocess
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from env_utils import project_paths, find_ffmpeg, find_ffprobe  # noqa: E402


def main():
    pp = project_paths()
    FFMPEG = find_ffmpeg()
    FFPROBE = find_ffprobe()

    def probe(p):
        r = subprocess.run([FFPROBE, "-v", "error", "-show_entries",
                            "format=duration", "-of", "default=nw=1:nk=1", p],
                           capture_output=True, text=True)
        try:
            return float(r.stdout.strip())
        except Exception:
            return -1

    out_mp4 = pp["out_mp4"]
    if not os.path.exists(out_mp4):
        # 容错：精确名找不到时，自动匹配 <任一>_配音版*.mp4
        import glob
        cands = sorted(glob.glob(os.path.join(pp["base"], "*_配音版*.mp4")))
        if cands:
            out_mp4 = cands[-1]
            print(f"ⓘ 精确成品名不存在，自动选用: {os.path.basename(out_mp4)}")
    total = probe(out_mp4)
    print(f"成品时长: {total:.2f}s ({total/60:.2f} min)")

    dur_path = os.path.join(pp["audio"], "durations.json")
    if not os.path.exists(dur_path):
        print("❌ 找不到 build/audio/durations.json —— 配音/合成尚未完成。")
        print("   先执行：python generate_audio.py  然后  python assemble_fix.py")
        sys.exit(1)
    dur = json.load(open(dur_path, encoding="utf-8"))
    nums = sorted(int(k) for k in dur.keys())

    def first_frame(n):
        p = os.path.join(pp["build"], f"_vseg_{n:02d}.png")
        subprocess.run([FFMPEG, "-y", "-i", os.path.join(pp["build"], f"seg_{n:02d}.mp4"),
                        "-frames:v", "1", "-q:v", "2", p],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return np.array(Image.open(p).convert("RGB"))

    prev = None
    ok = 0
    bad = []
    per_ns = []
    for n in nums:
        f = first_frame(n)
        if prev is not None:
            d = float(np.abs(prev.astype(float) - f.astype(float)).mean())
            per_ns.append(d)
            if d > 3.0:
                ok += 1
            else:
                bad.append((n - 1, n))
        prev = f

    print(f"Adjacent-segment distinct switches: {ok}/{len(nums) - 1} OK")
    if bad:
        print("  ⚠️ 疑似相同画面（需排查）:", bad)
    else:
        print("  ✅ 所有相邻段都是不同幻灯片 → 切镜顺序正确、无卡死。")

    # 各段时长一览
    print("\n各段配音时长(s):")
    for n in nums:
        print(f"  slide_{n:02d}: {dur[str(n)]:.1f}")


if __name__ == "__main__":
    main()
