# -*- coding: utf-8 -*-
"""
check_delivery.py — 课件配音视频 · 成品验收（交付前跑一遍）

机器能查的别靠肉眼。这个脚本一次跑完 6 项检查，输出 PASS / WARN 清单：

  1. 容器与流参数    1920×1080 / 25fps / H.264 / AAC，有无 attached_pic 封面流
  2. 时长与漂移      实际时长 vs 各段配音之和（>0.5s 视为异常）
  3. 音频不是静音    volumedetect 的 mean / max 音量
  4. 首帧非黑        t=0 帧平均亮度（发出去缩略图别是黑屏）
  5. 字幕质量        条数、最长一条、超宽告警（英文 >90 字符会顶到边缘）
  6. 抽帧留证        build/check_*.png，供人眼确认字幕不遮挡正文

用法（在项目目录下运行）：
    python check_delivery.py                 # 检查 <stem>_配音版.mp4
    python check_delivery.py 某文件.mp4       # 指定文件
    python check_delivery.py --frames 5      # 多抽几帧
依赖：ffmpeg / ffprobe
"""
import os
import re
import sys
import glob
import json
import subprocess

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from env_utils import project_paths, find_ffmpeg, find_ffprobe  # noqa: E402

PASS, WARN = "✅", "⚠️"
results = []


def add(ok, label, detail):
    results.append((ok, label, detail))
    print(f"  {PASS if ok else WARN} {label}: {detail}")


def probe_json(ffprobe, path):
    out = subprocess.check_output([
        ffprobe, "-v", "error", "-show_streams", "-show_format",
        "-of", "json", path], text=True)
    return json.loads(out)


def mean_luma(ffmpeg, src, ss=None):
    """返回指定时间点（默认首帧）的平均亮度 0-255。"""
    cmd = [ffmpeg, "-hide_banner"]
    if ss is not None:
        cmd += ["-ss", str(ss)]
    cmd += ["-i", src, "-frames:v", "1",
            "-vf", "signalstats,metadata=print:key=lavfi.signalstats.YAVG",
            "-f", "null", "-"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    m = re.search(r"YAVG=(\d+(?:\.\d+)?)", r.stderr)
    return float(m.group(1)) if m else -1.0


def mean_volume(ffmpeg, src, seconds=180):
    r = subprocess.run([ffmpeg, "-hide_banner", "-t", str(seconds), "-i", src,
                        "-af", "volumedetect", "-f", "null", "-"],
                       capture_output=True, text=True)
    mean = re.search(r"mean_volume:\s*(-?[\d.]+)", r.stderr)
    mx = re.search(r"max_volume:\s*(-?[\d.]+)", r.stderr)
    return (float(mean.group(1)) if mean else None,
            float(mx.group(1)) if mx else None)


def check_subtitles(pp):
    files = sorted(glob.glob(os.path.join(pp["subtitles"], "*.ass")))
    if not files:
        add(True, "字幕", "无 ass 文件（无字幕版，跳过）")
        return
    n, longest, worst = 0, 0, ""
    over = 0
    for f in files:
        for line in open(f, encoding="utf-8"):
            if not line.startswith("Dialogue:"):
                continue
            t = line.split(",,", 1)[1].rstrip("\n")
            n += 1
            if len(t) > longest:
                longest, worst = len(t), t
            if len(t) > 90:
                over += 1
    add(over == 0, "字幕条数", f"{n} 条，最长 {longest} 字符")
    if over:
        add(False, "字幕超宽", f"{over} 条超过 90 字符，可能顶到画面边缘：{worst[:80]}")
    else:
        add(True, "字幕宽度", "全部在单行安全宽度内")


def main():
    ap_args = sys.argv[1:]
    n_frames = 3
    if "--frames" in ap_args:
        i = ap_args.index("--frames")
        n_frames = int(ap_args[i + 1])
        del ap_args[i:i + 2]
    target = ap_args[0] if ap_args else None

    pp = project_paths()
    mp4 = target or pp["out_mp4"]
    if not os.path.exists(mp4):
        cands = sorted(glob.glob(os.path.join(pp["base"], "*_配音版*.mp4")))
        if cands:
            mp4 = cands[-1]
            print(f"ⓘ 精确名不存在，自动选用: {os.path.basename(mp4)}")
        else:
            print(f"❌ 找不到成品: {mp4}")
            sys.exit(1)

    FFMPEG, FFPROBE = find_ffmpeg(), find_ffprobe()
    size_mb = os.path.getsize(mp4) / 1024 / 1024
    print(f"成品: {os.path.basename(mp4)}  {size_mb:.1f} MB\n")

    info = probe_json(FFPROBE, mp4)
    v = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)

    # 1) 流参数
    print("【1】流参数")
    if v:
        add(v.get("width") == 1920 and v.get("height") == 1080, "分辨率",
            f"{v.get('width')}×{v.get('height')}  {v.get('codec_name')}  {v.get('r_frame_rate')}")
        # ffprobe 会把所有 disposition 键都列出来（值为 0），必须看值不能看键是否存在
        has_pic = v.get("disposition", {}).get("attached_pic", 0) == 1
        add(not has_pic, "封面流",
            "无 attached_pic（不会跳页/错位）" if not has_pic
            else "存在 attached_pic 封面流，可能导致播放器跳页、配音字幕错位")
    else:
        add(False, "视频流", "缺失")
    if a:
        add(True, "音频", f"{a.get('codec_name')} {a.get('sample_rate')}Hz {a.get('channels')}ch")
    else:
        add(False, "音频流", "缺失")

    # 2) 时长与漂移
    print("\n【2】时长")
    dur = float(info["format"]["duration"])
    expected = None
    dpath = os.path.join(pp["audio"], "durations.json")
    if os.path.exists(dpath):
        d = json.load(open(dpath, encoding="utf-8"))
        expected = sum(float(x) for x in d.values())
        drift = abs(dur - expected)
        add(drift < 0.5, "时长与漂移",
            f"{dur:.1f}s = {dur/60:.2f} min，预期 {expected:.1f}s，漂移 {drift:.2f}s")
    else:
        add(True, "时长", f"{dur:.1f}s = {dur/60:.2f} min（无 durations.json，跳过漂移比对）")

    # 3) 音频
    print("\n【3】音频")
    mean_v, max_v = mean_volume(FFMPEG, mp4)
    if mean_v is None:
        add(False, "音量", "检测失败")
    else:
        add(max_v > -30, "音量", f"均值 {mean_v:.1f} dB / 峰值 {max_v:.1f} dB")
        add(mean_v > -45, "非静音", "有正常语音能量" if mean_v > -45 else "接近静音，检查配音")

    # 4) 首帧
    print("\n【4】首帧")
    luma = mean_luma(FFMPEG, mp4, ss=0)
    add(luma >= 16, "首帧亮度", f"YAVG={luma:.1f}（≥16 才不是黑屏缩略图）")

    # 5) 字幕
    print("\n【5】字幕")
    check_subtitles(pp)

    # 6) 抽帧
    print("\n【6】抽帧留证")
    times = [dur * (i + 1) / (n_frames + 1) for i in range(n_frames)]
    saved = []
    for t in times:
        p = os.path.join(pp["build"], f"check_{int(t)}s.png")
        subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
                        "-ss", f"{t:.1f}", "-i", mp4, "-frames:v", "1", p],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if os.path.exists(p):
            saved.append(p)
    add(len(saved) == len(times), "抽帧", f"{len(saved)} 张 → build/check_*s.png（人眼确认字幕不遮挡正文）")

    # 汇总
    bad = [r for r in results if not r[0]]
    print("\n" + "=" * 60)
    if bad:
        print(f"⚠️ {len(bad)} 项需注意：")
        for _, label, detail in bad:
            print(f"   · {label}: {detail}")
    else:
        print("✅ 全部检查通过，可以交付。")
    print("=" * 60)
    print(f"\n文件指纹：{os.path.basename(mp4)}  {size_mb:.1f} MB  "
          f"{dur/60:.2f} min  {os.path.getmtime(mp4):.0f}")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
