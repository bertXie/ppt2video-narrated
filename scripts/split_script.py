# -*- coding: utf-8 -*-
"""
split_script.py — 课件配音视频 · 发言稿 → narration.txt（逐页切分）

把一份「按页分节」的发言稿（docx / txt / md）自动切成 generate_audio.py 要的 [N] 格式，
并核对页数与 PPT 是否一一对应。省掉手工切页这个最易出错的环节。

支持的常见分节标记（自动识别，也可 --pattern 指定）：
    Slide 3 — 标题        Slide 3 - 标题        Slide 3: 标题
    ## Slide 3            第3页 / 第 3 页        [3] 独占一行
    3. 标题（仅当全篇都用这一种时才认，避免把正文编号当分页）

用法（在项目目录下运行）：
    python split_script.py 发言稿.docx                  # 自动识别分节符
    python split_script.py 发言稿.docx --dry-run        # 只看报告，不写文件
    python split_script.py 发言稿.docx --pattern slide  # 强制按 Slide N 切
    python split_script.py 发言稿.docx -o narration.txt

输出：
    narration.txt        [N] + 换行 + 正文，段间空行
    终端报告             每页标题 / 词数 / 预计配音时长 + 页数比对结果

依赖：python-docx（仅处理 .docx 时需要）
"""
import os
import re
import sys
import argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from env_utils import project_paths, slide_count  # noqa: E402


# ─────────────────────────────────────────
#  分节符模式：顺序即优先级，先匹配到的为准
# ─────────────────────────────────────────
PATTERNS = {
    # Slide 3 — 标题（破折号/连字符/冒号/无标题均可）
    "slide": re.compile(r'^\s*Slide\s+(\d+)\s*(?:[—–\-:：]\s*(.*))?$', re.I),
    # ## Slide 3 / # 3. 标题
    "md":    re.compile(r'^\s*#{1,6}\s*(?:Slide\s+)?(\d+)\s*[.、—–\-:：]?\s*(.*)$', re.I),
    # 第3页 / 第 3 页
    "page":  re.compile(r'^\s*第\s*(\d+)\s*页\s*[—–\-:：]?\s*(.*)$'),
    # [3] 独占一行
    "bracket": re.compile(r'^\s*\[(\d+)\]\s*$'),
    # 3. 标题 / 3) 标题（风险最高，仅在正文几乎全是这种行时才启用）
    "num":   re.compile(r'^\s*(\d{1,3})\s*[.、)]\s*(.{0,80})$'),
}

ORDER = ["slide", "md", "page", "bracket", "num"]


def read_paragraphs(path):
    """读源文件为段落列表（空行已剔除）。"""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".docx":
        try:
            from docx import Document
        except ImportError:
            print("❌ 处理 .docx 需要 python-docx：pip install python-docx")
            sys.exit(1)
        doc = Document(path)
        return [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    if ext in (".txt", ".md", ".markdown"):
        with open(path, encoding="utf-8") as f:
            return [ln.strip() for ln in f if ln.strip()]
    print(f"❌ 不支持的格式: {ext}（支持 .docx / .txt / .md）")
    sys.exit(1)


def detect_pattern(paras, forced=None):
    """挑出真正用于分页的模式。

    判据：该模式匹配到的编号必须基本连续（1,2,3...）且数量足够。
    只看"匹配上了几行"会被正文里的编号骗到，必须验连续性。
    """
    def hits_of(name):
        out = []
        for i, t in enumerate(paras):
            m = PATTERNS[name].match(t)
            if m:
                out.append((i, int(m.group(1)), (m.group(2) or "").strip() if m.lastindex and m.lastindex >= 2 else ""))
        return out

    if forced:
        return forced, hits_of(forced)

    best = None
    for name in ORDER:
        hits = hits_of(name)
        if len(hits) < 2:
            continue
        nums = [h[1] for h in hits]
        # 必须从 1 开始、严格递增、无重复
        if nums[0] != 1 or nums != sorted(set(nums)):
            continue
        # num 模式额外要求：编号行占比 < 40%（否则正文列表会被当成分页）
        if name == "num" and len(hits) / max(1, len(paras)) > 0.4:
            continue
        best = (name, hits)
        break

    if best is None:
        return None, []
    return best


def join_body(paras):
    """把一页内的多个段落合并成一段。

    英文段落之间补空格；中文段落直接相接（中文没有词间空格，加空格反而怪）。
    """
    out = ""
    for p in paras:
        p = re.sub(r'\s+', ' ', p).strip()
        if not p:
            continue
        if not out:
            out = p
            continue
        prev_cn = bool(re.search(r'[\u4e00-\u9fff]$', out))
        next_cn = bool(re.search(r'^[\u4e00-\u9fff]', p))
        out += ("" if (prev_cn and next_cn) else " ") + p
    return out


def is_cjk_text(s):
    cjk = len(re.findall(r'[\u4e00-\u9fff]', s))
    latin = len(re.findall(r'[A-Za-z]', s))
    return cjk > latin


def est_seconds(text):
    """粗估配音时长：英文 145 词/分，中文 250 字/分。用于提前判断总长是否失控。"""
    if is_cjk_text(text):
        return len(re.findall(r'[\u4e00-\u9fff]', text)) / 250 * 60
    return len(text.split()) / 145 * 60


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source", help="发言稿文件（.docx / .txt / .md）")
    ap.add_argument("-o", "--out", default=None, help="输出路径，默认 <项目>/narration.txt")
    ap.add_argument("--pattern", choices=ORDER, default=None, help="强制指定分节符类型")
    ap.add_argument("--dry-run", action="store_true", help="只打印报告，不写文件")
    ap.add_argument("--allow-mismatch", action="store_true", help="页数与 PPT 不符时仍然写出")
    args = ap.parse_args()

    pp = project_paths()
    src = args.source
    if not os.path.exists(src):
        print(f"❌ 找不到文件: {src}")
        sys.exit(1)

    paras = read_paragraphs(src)
    print(f"源文件 : {src}")
    print(f"段落数 : {len(paras)}")

    name, hits = detect_pattern(paras, args.pattern)
    if not name or len(hits) < 2:
        print("\n❌ 没有识别到分页标记。")
        print("   发言稿需要按页分节，例如每页一段以 `Slide 3 — 标题` 开头。")
        print("   若你已确认格式，可用 --pattern 指定：", ", ".join(ORDER))
        sys.exit(1)

    # 首个分节符之前的内容通常是文档标题，丢弃并提示
    preamble = paras[:hits[0][0]]
    if preamble:
        print(f"\n⚠️ 首个分节符之前有 {len(preamble)} 段，已忽略：")
        for t in preamble[:3]:
            print(f"     {t[:70]}")

    # 按分节符切块
    blocks, titles = {}, {}
    for k, (idx, num, title) in enumerate(hits):
        end = hits[k + 1][0] if k + 1 < len(hits) else len(paras)
        blocks[num] = join_body(paras[idx + 1:end])
        titles[num] = title

    nums = sorted(blocks)
    missing = [i for i in range(1, max(nums) + 1) if i not in blocks]
    empty = [n for n in nums if not blocks[n].strip()]

    print(f"\n识别模式 : {name}")
    print(f"分节数量 : {len(nums)}（页码 1..{max(nums)}）")
    if missing:
        print(f"⚠️ 缺页    : {missing}")
    if empty:
        print(f"⚠️ 空讲稿  : {empty}")

    print("\n{:<5} {:<42} {:>7} {:>9}".format("页", "标题", "词/字", "预计秒"))
    print("-" * 68)
    total_s = 0.0
    for n in nums:
        body = blocks[n]
        unit = len(re.findall(r'[\u4e00-\u9fff]', body)) if is_cjk_text(body) else len(body.split())
        s = est_seconds(body)
        total_s += s
        print("{:<5} {:<42} {:>7} {:>9.1f}".format(
            f"[{n}]", (titles.get(n) or "")[:40], unit, s))
    print("-" * 68)
    print(f"合计预计时长: {total_s:.1f}s = {total_s/60:.1f} min")

    # 与已渲染页数比对（渲染过才有意义）
    n_slides = slide_count(pp)
    if n_slides:
        print(f"\n页数比对 : 讲稿 {len(nums)} 页 vs PPT 已渲染 {n_slides} 页", end="  ")
        if len(nums) == n_slides:
            print("✅ 一致")
        else:
            print("❌ 不一致")
            if not args.allow_mismatch:
                print("   讲稿与 PPT 页数不符，配音会对不上画面。")
                print("   修正发言稿后重跑；确认要强行写出加 --allow-mismatch。")
                sys.exit(1)
    else:
        print("\n（尚未渲染 slides/，跳过页数比对。先跑 ppt2pdf.py + render_slides.py 再核对更稳）")

    if args.dry_run:
        print("\n--dry-run：未写文件。")
        return

    out = args.out or pp["narration"]
    lines = []
    for n in nums:
        lines.append(f"[{n}]\n{blocks[n]}\n")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"\n✅ 已写出 {out}")
    print("   下一步：检查一遍讲稿内容，然后 python generate_audio.py")


if __name__ == "__main__":
    main()
