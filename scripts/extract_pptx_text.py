# -*- coding: utf-8 -*-
"""
extract_pptx_text.py — 课件配音视频 · 提取 PPT 原文（写讲稿的对照基准）
- 用 python-pptx 递归提取每页文字 + 表格，输出到 build/pptx_text.txt
- 写 narration.txt 前先跑它，逐页对照，确保不漏 PPT 要点。
用法（在项目目录下运行）：
    python extract_pptx_text.py
依赖：python-pptx
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from env_utils import project_paths  # noqa: E402

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE


def iter_text(shape, depth=0, acc=None):
    if acc is None:
        acc = []
    prefix = "  " * depth
    if shape.has_text_frame:
        t = shape.text_frame.text.strip()
        if t:
            acc.append(f"{prefix}[TEXT] {t}")
    if shape.has_table:
        tbl = shape.table
        for r, row in enumerate(tbl.rows):
            cells = [c.text.strip() for c in row.cells]
            acc.append(f"{prefix}[TABLE R{r}] " + " | ".join(cells))
    if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
        try:
            for g in shape.shapes:
                iter_text(g, depth + 1, acc)
        except Exception as e:
            acc.append(f"{prefix}[GROUP ERR] {e}")
    return acc


def main():
    pp = project_paths()
    pptx = pp["pptx"]
    if not pptx or not os.path.exists(pptx):
        print(f"ERROR: 当前目录下未找到 .pptx 文件")
        sys.exit(1)
    out = pp["pptx_text"]
    os.makedirs(os.path.dirname(out), exist_ok=True)

    prs = Presentation(pptx)
    lines = []
    for i, slide in enumerate(prs.slides, 1):
        lines.append(f"\n========== SLIDE {i} ==========")
        lines.append(f"(shapes count: {len(slide.shapes)})")
        for shape in slide.shapes:
            for ln in iter_text(shape, 0):
                lines.append(ln)

    text = "\n".join(lines)
    with open(out, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"已写出 {len(lines)} 行到 {out}")
    print(f"PPTX 页数: {len(prs.slides)}")


if __name__ == "__main__":
    main()
