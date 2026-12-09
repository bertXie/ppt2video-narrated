# -*- coding: utf-8 -*-
"""
generate_audio.py — 课件配音视频 · 讲稿 → 配音 mp3 + 词级 ASS 字幕

- 解析 narration.txt 的 [N] 分段，逐段调用 edge-tts 生成 build/audio/slide_NN.mp3
- 同步生成 build/subtitles/slide_NN.ass：
    字幕文本 = TTS 实际朗读内容（与配音 100% 一致）
    时间轴   = edge-tts 词级 WordBoundary（逐词对齐，不在词中间断句）
- 字幕样式：最下方、4px 黑描边（任何背景都可读）、只落在 render_slides 预留的字幕带内

【中英双语自适应】按讲稿文字自动切换两套参数，中文行为与原始版本完全一致：
    中文  字号 48、距底 16px、按 11~26 字切块
    英文  字号 44、距底 24px、按 34~46 字符切块、词间补空格、从原文回填标点、单行不折行
  音色/字体/语速可用环境变量覆盖（见下），英文场景务必换音色，否则是拿拼音念莎士比亚。

【缓存机制】每段配音旁写 slide_NN.hash（讲稿文本哈希）。
  仅当 mp3 缺失 / 哈希不符 / --force 时重生成 —— 改一句只重配那一段，不会全量重跑。

用法（在项目目录下运行）：
    python generate_audio.py                 # 正常生成（自动跳过未改动段）
    python generate_audio.py --force         # 强制全部重生成
    python generate_audio.py --no-sub        # 不生成字幕（出无字幕版）
    python generate_audio.py --allow-gap     # 允许讲稿页码不连续（默认严格校验）

环境变量：
    PV_VOICE   音色，默认 zh-CN-YunxiNeural（云希，磁性男声）
               英文常用 en-US-AndrewNeural / en-GB-RyanNeural / en-US-AvaNeural
    PV_FONT    字幕字体，默认 Microsoft YaHei（非 Windows 改 Noto Sans CJK SC）
    PV_RATE    语速，默认 +0%

依赖：edge-tts、ffprobe
"""
import asyncio
import re
import os
import sys
import json
import hashlib
import subprocess

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from env_utils import project_paths, find_ffprobe, slide_count  # noqa: E402

# 环境变量：PV_ 为本技能前缀，同时兼容旧前缀 SHILING_（从视灵迁过来的项目不用改命令）
def _env(name, default):
    return os.environ.get("PV_" + name) or os.environ.get("SHILING_" + name) or default


VOICE = _env("VOICE", "zh-CN-YunxiNeural")
RATE = _env("RATE", "+0%")
FONT_NAME = _env("FONT", "Microsoft YaHei")

SUB_FONTSIZE_CJK = 48
SUB_FONTSIZE_EN = 44
SUB_PRIMARY = "&H00FAFAFA"     # 浅灰白 RGB(250)：比纯白柔和，配黑描边远处也清晰
MARGIN_V_CJK = 16
MARGIN_V_EN = 24

TICK = 10_000_000              # edge-tts WordBoundary 时间单位：100 纳秒


# ─────────────────────────────────────────
#  讲稿解析
# ─────────────────────────────────────────
def parse_narration(path):
    text = open(path, encoding="utf-8").read()
    parts = re.split(r'\[(\d+)\]\s*\n', text)
    blocks = {}
    for i in range(1, len(parts), 2):
        blocks[int(parts[i])] = parts[i + 1].strip()
    return blocks


def validate_pages(blocks, pp, allow_gap=False):
    """讲稿页码必须与幻灯片页数一一对应。

    为什么必须硬校验：漏一页不会报错，只会让那一页静音播放几十秒，
    而 verify_fast 的切镜检查照样全绿（画面是对的，只是没声音）。
    必须在生成配音前拦下来。
    """
    nums = sorted(blocks)
    n_slides = slide_count(pp)
    problems = []

    if n_slides and len(nums) != n_slides:
        problems.append(f"讲稿 {len(nums)} 段 vs 已渲染 {n_slides} 页，数量不符")
    if nums and nums[0] != 1:
        problems.append(f"页码从 {nums[0]} 开始，应为 1")
    if not allow_gap:
        missing = [i for i in range(1, max(nums) + 1) if i not in blocks]
        if missing:
            problems.append(f"缺页: {missing}")
        empty = [n for n in nums if not blocks[n].strip()]
        if empty:
            problems.append(f"空讲稿: {empty}")

    if problems:
        print("❌ 讲稿校验失败：")
        for p in problems:
            print(f"   · {p}")
        print("\n   修正 narration.txt 后重跑；确认要带着缺页出片就加 --allow-gap。")
        sys.exit(1)

    print(f"✅ 讲稿校验通过：{len(nums)} 段，页码 1..{max(nums)} 连续")


# ─────────────────────────────────────────
#  字幕构建
# ─────────────────────────────────────────
def hash_text(s):
    return hashlib.md5(s.encode("utf-8")).hexdigest()[:12]


def fmt_time(sec):
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    cs = int((sec * 100) % 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _is_cjk(text):
    """判断讲稿是否以中日韩文字为主。"""
    cjk = len(re.findall(r'[\u4e00-\u9fff\u3040-\u30ff]', text))
    latin = len(re.findall(r'[A-Za-z]', text))
    return cjk >= max(1, latin) * 0.5


def _norm_with_index(s):
    """返回 (只保留字母数字的小写串, 每个字符在原串中的下标)，用于把边界文本映射回原文。"""
    chars, idx = [], []
    for i, ch in enumerate(s):
        if ch.isalnum():
            chars.append(ch.lower())
            idx.append(i)
    return ''.join(chars), idx


def build_ass(orig_txt, boundaries, ass_path):
    """字幕文本 = TTS 实际朗读内容；时间 = 词级 boundary（逐词对齐）。

    中文与英文必须走不同参数，这是踩过坑的地方：
      · 中文没有词间空格，直接拼接即可，按 11~26 字切块；
      · 英文若直接拼接会糊成 "multi-return-periodextremeenvironmental"，
        必须补空格；edge-tts 的 WordBoundary 不含标点，需从原文回填；
        且英文不折行 —— 80px 字幕带塞不下两行，折行会压到正文上。
    """
    bt = []
    for b in boundaries:
        s = b['offset'] / TICK
        e = (b['offset'] + b['duration']) / TICK
        bt.append([s, e, b.get('text', '')])

    cjk = _is_cjk(orig_txt)
    fontsize = SUB_FONTSIZE_CJK if cjk else SUB_FONTSIZE_EN
    margin_v = MARGIN_V_CJK if cjk else MARGIN_V_EN

    if not bt:
        subs = [(0.0, 1.0, orig_txt.strip())] if orig_txt.strip() else []
    else:
        subs = []
        i = 0
        N = len(bt)
        cur = ""
        start = None
        while i < N:
            s, e, t = bt[i]
            if start is None:
                start = s
            # 英文补词间空格：前词不以空格/连字符结尾、后词不以空格/连字符开头时插入
            if cur and not cjk and not cur.endswith((" ", "-")) and not t.startswith((" ", "-")):
                cur += " "
            cur += t
            nclean = len(re.sub(r'[^\w\u4e00-\u9fff]', '', cur))
            gap = (bt[i + 1][0] - e) if i + 1 < N else 0.5
            if cjk:
                brk = (nclean >= 11 and gap > 0.28) or nclean >= 26
            else:
                brk = (nclean >= 34 and gap > 0.25) or nclean >= 46
            if brk:
                subs.append((start, e, cur.strip()))
                cur = ""
                start = None
            i += 1
        if cur.strip():
            subs.append((start, bt[-1][1], cur.strip()))

        # 非中文回填标点：拿归一化串在原文里定位，取回带逗号句号的原样文本
        if not cjk and orig_txt.strip():
            norm_orig, idx_map = _norm_with_index(orig_txt)
            # 归一化必须与 _norm_with_index 完全一致（isalnum 保留重音字符）。
            # 曾用 re.sub(r'[^0-9a-z]','',...) 清洗，会把 é/è/à 直接删掉，
            # 于是法语每条带重音的字幕都定位失败、退回无标点的裸词边界。
            fixed, cursor = [], 0
            for a, b, t in subs:
                norm_seg = ''.join(ch.lower() for ch in t if ch.isalnum())
                pos = norm_orig.find(norm_seg, cursor) if norm_seg else -1
                if pos >= 0 and norm_seg:
                    st = idx_map[pos]
                    en = idx_map[pos + len(norm_seg) - 1] + 1
                    # 吞掉紧跟在末字之后的标点，包括法语这种隔空格的 " %" " ;"
                    m = re.match(r'(?:\s*[,.;:!?%…»"\'\)\]–—])+', orig_txt[en:])
                    if m:
                        en += m.end()
                    disp = re.sub(r'\s+', ' ', orig_txt[st:en]).strip()
                    cursor = pos + len(norm_seg)
                else:
                    disp = t
                fixed.append((a, b, disp))
            subs = fixed

    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        "PlayResX: 1920\n"
        "PlayResY: 1080\n"
        "ScaledBorderAndShadow: yes\n"
        "WrapStyle: 0\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,{FONT_NAME},{fontsize},{SUB_PRIMARY},&H00000000,&H00000000,"
        f"&H00000000,0,0,0,0,100,100,0,0,1,4,2,2,40,40,{margin_v},1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    lines = [header]
    for a, b, t in subs:
        t_esc = t.replace('\n', '\\N')
        lines.append(f"Dialogue: 0,{fmt_time(a)},{fmt_time(b)},Default,,0,0,0,,{t_esc}")
    with open(ass_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return len(subs)


# ─────────────────────────────────────────
#  配音生成
# ─────────────────────────────────────────
def get_duration(ffprobe, path):
    out = subprocess.check_output([
        ffprobe, "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", path
    ])
    return float(out.decode().strip())


async def gen_one(num, txt, audio_dir, sub_dir, force, no_sub):
    out = os.path.join(audio_dir, f"slide_{num:02d}.mp3")
    hash_path = os.path.join(audio_dir, f"slide_{num:02d}.hash")
    ass = os.path.join(sub_dir, f"slide_{num:02d}.ass")
    cur_hash = hash_text(txt)

    need = force or (not os.path.exists(out)) or (not os.path.exists(hash_path)) or \
        (open(hash_path, encoding="utf-8").read().strip() != cur_hash)

    if not need:
        return False, None

    import edge_tts
    last = None
    for attempt in range(1, 6):
        try:
            communicate = edge_tts.Communicate(txt, VOICE, rate=RATE, boundary="WordBoundary")
            audio_buf, boundaries = [], []
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    audio_buf.append(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    boundaries.append(chunk)
            with open(out, "wb") as f:
                f.write(b"".join(audio_buf))
            with open(hash_path, "w", encoding="utf-8") as f:
                f.write(cur_hash)
            n_sub = 0
            if not no_sub:
                n_sub = build_ass(txt, boundaries, ass)
            print(f"  slide_{num:02d}: boundaries={len(boundaries)}, subtitles={n_sub}")
            return True, n_sub
        except Exception as e:
            last = e
            await asyncio.sleep(2 * attempt)
    raise RuntimeError(f"slide {num} 连续 {5} 次失败: {last}")


async def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="强制全部重新生成配音")
    ap.add_argument("--no-sub", action="store_true", help="不生成字幕（出无字幕版）")
    ap.add_argument("--allow-gap", action="store_true", help="允许讲稿页码不连续")
    args = ap.parse_args()

    pp = project_paths()
    if not os.path.exists(pp["narration"]):
        print(f"ERROR: 找不到讲稿 {pp['narration']}")
        print("       可用 split_script.py 从发言稿 docx 自动生成。")
        sys.exit(1)

    blocks = parse_narration(pp["narration"])
    if not blocks:
        print("ERROR: narration.txt 为空或格式不对（需 [N] 分段，[N] 后换行再写正文）")
        sys.exit(1)

    validate_pages(blocks, pp, args.allow_gap)
    print(f"音色: {VOICE}   语速: {RATE}   字体: {FONT_NAME}")

    ffprobe = find_ffprobe()
    os.makedirs(pp["audio"], exist_ok=True)
    os.makedirs(pp["subtitles"], exist_ok=True)

    durations, regen, failed = {}, 0, []
    for num in sorted(blocks):
        try:
            changed, _ = await gen_one(num, blocks[num], pp["audio"], pp["subtitles"],
                                       args.force, args.no_sub)
        except Exception as e:
            # 单段失败不中断整批：已成功的段有哈希缓存，重跑不会重配
            failed.append((num, str(e).splitlines()[0][:120]))
            print(f"slide_{num:02d}.mp3  ❌ 失败: {str(e).splitlines()[0][:120]}")
            continue
        if changed:
            regen += 1
        durations[num] = get_duration(ffprobe, os.path.join(pp["audio"], f"slide_{num:02d}.mp3"))
        print(f"slide_{num:02d}.mp3  {durations[num]:6.1f}s  ({len(blocks[num])} 字)")

    dpath = os.path.join(pp["audio"], "durations.json")

    if failed:
        print(f"\n❌ {len(failed)}/{len(blocks)} 段配音失败：")
        for n, msg in failed:
            print(f"   · slide_{n:02d}: {msg}")
        print("\n   多半是网络抖动（edge-tts 需要连微软语音服务）。直接重跑本脚本即可——")
        print("   已成功的段有哈希缓存，只会重配失败的那几段。")
        print("   若持续失败，检查代理/VPN 是否能访问 speech.platform.bing.com:443。")
        # 不写 durations.json：让后续步骤明确报「配音未完成」，而不是拿残缺数据合成缺页视频
        if durations:
            json.dump(durations, open(os.path.join(pp["audio"], "durations.partial.json"), "w"),
                      ensure_ascii=False, indent=2)
            print(f"   已完成 {len(durations)} 段，明细见 build/audio/durations.partial.json")
        sys.exit(1)

    total = sum(durations.values())
    print(f"\n本次重新生成 {regen}/{len(blocks)} 段")
    print(f"TOTAL audio duration: {total:.1f}s = {total/60:.2f} min")
    json.dump(durations, open(dpath, "w"), ensure_ascii=False, indent=2)
    if args.no_sub:
        print("⚠️ 已按 --no-sub 跳过字幕（成品为无字幕版）")
    print("\n下一步：python assemble_fix.py")


if __name__ == "__main__":
    asyncio.run(main())
