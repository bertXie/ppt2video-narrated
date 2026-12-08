# -*- coding: utf-8 -*-
"""
assemble_fix.py — 课件配音视频 · 合成最终 MP4（concat FILTER + 烧录字幕）
- 每段：图(slides/slide_NN.png) + 配音(build/audio/slide_NN.mp3) → 独立 seg_NN.mp4
  首段不做黑场淡入（防首帧黑屏/缩略图黑屏）、末段淡出 0.8s
- 用 concat FILTER（非 demuxer）拼接，统一处理时间戳，根治「段边界画面卡死」
- 合成前 ensure_first_slide_not_black() 前置校验首帧非黑（用户要求：一开始执行就确认，不是事后验证）
- 若 build/subtitles/slide_NN.ass 存在则烧录字幕（最下方、柔和浅色、与配音对齐）
- 输出 <stem>_配音版.mp4（备份旧文件）
用法（在项目目录下运行）：
    python assemble_fix.py
依赖：ffmpeg/ffprobe（脚本自动探测）
"""
import os
import sys
import re
import json
import shutil
import subprocess

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from env_utils import project_paths, find_ffmpeg, find_ffprobe  # noqa: E402


def _slide_mean_luma(img_path, FFMPEG):
    """返回 PNG 平均亮度 0-255（用 ffmpeg signalstats 计算）。"""
    r = subprocess.run([FFMPEG, "-hide_banner", "-i", img_path,
                        "-vf", "signalstats,metadata=print:key=lavfi.signalstats.YAVG",
                        "-f", "null", "-"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    m = re.search(r"YAVG=(\d+(?:\.\d+)?)", r.stderr)
    return float(m.group(1)) if m else 255.0


def ensure_first_slide_not_black(pp, FFMPEG):
    """🔴 前置校验（必须在合成前执行，不是事后验证）：
    确认第一页 PPT 非黑。若首帧黑，发出的视频缩略图就是黑屏。
    实战根因：首段 fade-in 从全黑淡入使 t=0 首帧全黑、微信缩略图黑屏。
    去除黑帧的正确做法 = 删首段 fade-in（首帧直接显示第一页画面），
    绝不靠「插封面页」来掩盖：插封面（attached_pic）会让某些播放器在视频前插入封面帧，
    造成跳页观感，且其 -c copy 重封装可能打乱配音/字幕的时间轴对齐。"""
    first_img = os.path.join(pp["slides"], "slide_01.png")
    if not os.path.exists(first_img):
        print(f"❌ 前置校验失败：找不到第一页图片 {first_img}")
        print("   请先运行 render_slides.py 生成 slides/slide_01.png")
        sys.exit(1)
    luma = _slide_mean_luma(first_img, FFMPEG)
    if luma < 16:
        print(f"❌ 前置校验失败：第一页 PPT 平均亮度={luma:.1f}（接近全黑）")
        print("   视频首帧将黑屏，发出去缩略图也是黑屏。请检查 slides/slide_01.png 是否为正常内容页。")
        sys.exit(1)
    print(f"✅ 前置校验通过：第一页 PPT 平均亮度={luma:.1f}（非黑，首帧直接显示该页）")


def main():
    pp = project_paths()
    dpath = os.path.join(pp["audio"], "durations.json")
    if not os.path.exists(dpath):
        print("❌ 找不到 build/audio/durations.json —— 配音还没跑完。")
        print("   先执行：python generate_audio.py")
        print("   （若它报过某几段失败，直接重跑它即可：已成功的段有哈希缓存，不会重配）")
        sys.exit(1)
    durations = json.load(open(dpath, encoding="utf-8"))
    nums = sorted(int(k) for k in durations.keys())
    first, last = nums[0], nums[-1]
    print(f"合成 {len(nums)} 段: {nums}")
    print(f"首段不做黑场淡入（防缩略图黑屏），末段 fade-out on slide_{last:02d}")

    FFMPEG = find_ffmpeg()
    FFPROBE = find_ffprobe()

    # 🔴 前置校验：合成前确认第一页非黑（防缩略图黑屏，不是事后验证）
    ensure_first_slide_not_black(pp, FFMPEG)

    segs = []
    for num in nums:
        img = os.path.join(pp["slides"], f"slide_{num:02d}.png")
        aud = os.path.join(pp["audio"], f"slide_{num:02d}.mp3")
        seg = os.path.join(pp["build"], f"seg_{num:02d}.mp4")
        dur = durations[str(num)]

        vf_filters = []
        # 首段不做 fade-in：fade=t=in:st=0 会使 t=0 首帧全黑 → 微信缩略图黑屏。
        # 去除黑帧的正确做法 = 删首段 fade-in（首帧直接显示第一页），不插封面页
        # （插封面会跳页 + 重封装打乱配音/字幕对齐）。
        # 仅末段保留 fade-out 作收尾（位于视频末尾，不影响缩略图）。
        if num == last:
            vf_filters.append(f"fade=t=out:st={dur - 0.8:.2f}:d=0.8")

        # 烧录字幕（若存在）
        ass_path = os.path.join(pp["subtitles"], f"slide_{num:02d}.ass")
        if os.path.exists(ass_path):
            rel = os.path.relpath(ass_path, pp["base"]).replace(os.sep, "/")
            vf_filters.append(f"subtitles=filename={rel}")
            print(f"  [字幕] slide_{num:02d} 烧录字幕: {rel}")

        vf = ["-vf", ",".join(vf_filters)] if vf_filters else []

        cmd = [FFMPEG, "-y", "-loop", "1", "-i", img, "-i", aud,
               "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "25", "-b:v", "3M",
               "-t", f"{dur:.3f}",
               "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "1"] + vf + ["-movflags", "+faststart", seg]
        print(f"  encode seg_{num:02d} (t={dur:.1f}s)...")
        r = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if r.returncode != 0:
            print(f"  ERROR: seg_{num:02d} 失败，返回码 {r.returncode}")
            sys.exit(1)
        segs.append(seg)

    print(f"\n{len(segs)} 段编码完成。")

    out_path = pp["out_mp4"]
    backup_path = out_path + ".backup.mp4"
    if os.path.exists(out_path):
        shutil.copy2(out_path, backup_path)
        print(f"旧文件已备份到: {backup_path}")

    inputs = []
    filter_parts = []
    for i, seg in enumerate(segs):
        inputs.extend(["-i", seg])
        filter_parts.append(f"[{i}:v][{i}:a]")
    filter_str = "".join(filter_parts) + f"concat=n={len(segs)}:v=1:a=1[outv][outa]"

    print("\nconcat filter 拼接（可能需要几分钟）...")
    cmd = [FFMPEG, "-y"] + inputs + [
        "-filter_complex", filter_str,
        "-map", "[outv]", "-map", "[outa]",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "25", "-b:v", "3M",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "1",
        "-movflags", "+faststart", out_path,
    ]
    log_path = os.path.join(pp["build"], "assemble_fix.log")
    with open(log_path, "w") as lf:
        r = subprocess.run(cmd, stdout=lf, stderr=lf)
    if r.returncode != 0:
        print(f"ERROR: concat filter 失败！日志: {log_path}")
        if os.path.exists(backup_path):
            shutil.copy2(backup_path, out_path)
            print("已用备份恢复原文件。")
        sys.exit(1)

    # 时长校验
    total_dur = float(subprocess.check_output(
        [FFPROBE, "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", out_path]))
    expected = sum(durations[str(n)] for n in nums)
    print(f"\n✅ 成品: {os.path.basename(out_path)}")
    print(f"   时长: {total_dur:.1f}s = {total_dur/60:.2f} min (预期 {expected:.1f}s)")
    print(f"   漂移: {abs(total_dur - expected):.2f}s")

    print(f"\n下一步：运行  python verify_fast.py  确认切镜正确（目标 N/N OK）")


if __name__ == "__main__":
    main()
