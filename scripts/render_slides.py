# -*- coding: utf-8 -*-
"""
render_slides.py — 课件配音视频 · PDF → PNG（每页 1920×1080，含底部字幕带）

把 build/<stem>.pdf 每页渲染为 slides/slide_NN.png，并在底部预留一条「干净字幕带」，
让后续烧录的字幕绝不遮挡 PPT 正文。

【v3 当前版本】整页等比缩放 + 按页面类型自适应填充字幕带
  画布 1920×1080：内容区 1920×(1080-BAND-SAFE)，左右用页面最外 1px 列延展补边，
  底部 BAND 像素填成字幕带。缩放而非裁剪 —— 任何内容都不会丢失。

  字幕带填充方式按页面类型分两种（判据见 _band_analysis）：
    · 文档页（左边距通体纯白）：纯主背景色 + 接缝处受限过渡，不会把表格线/文字拖成灰条
    · 照片页 / 渐变章节页：逐列颜色剖面（中值滤波）纵向铺满，消除"画面被切断"的观感

【历史版本，不要走回头路】
  v1  把底部 80px 整条刷成底色 —— 若正文/表格顶到页边，末行会被直接抹掉。
      实测吃掉过甘特表最后一行、预算表注释、正文末行。
  v2  改为"逐列延续页面末行" —— 页面底边一旦压着文字，会被向下拖成灰色涂抹块；
      改用"底部 40 行主色占比"判类型又会被图片投影骗到（投影拉低占比→误判照片页）。
  v3  才改用"左侧 12px 竖条"判类型，两套策略分开。这是唯一验证过 22/25 页零事故的方案。

用法（在项目目录下运行）：
    python render_slides.py
依赖：PyMuPDF(fitz)、Pillow、numpy
"""
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from env_utils import project_paths  # noqa: E402

import fitz  # PyMuPDF
from PIL import Image, ImageDraw

W, H = 1920, 1080
BAND = 80   # 底部预留字幕带最小高度（像素）
SAFE = 6    # 内容区与字幕带之间的安全余量：避免表格底边框正好压在边界上被吃掉


def _band_analysis(img):
    """判断页面类型，返回 (主背景色, 该色占比)。

    依据取**页面左侧 12px 竖条**，而不是底边：
      文档页   —— 左边距通体纯白（图表、表格、图片都从留白右侧开始），占比≈1.0；
      章节页   —— 左边距是白→浅蓝的竖向渐变，占比很低；
      照片封面 —— 左边距就是照片本身，占比很低。
    底边不可靠：文档页底边常压着表格线、正文末行，甚至有图片投影，
    拿它判断会把"带投影的白底页"误判成照片页，进而把投影向下拖成灰块。
    """
    from collections import Counter

    strip = img.crop((0, 0, 12, img.height))
    small = strip.resize((4, 80))
    cnt = Counter(small.getdata())
    color, n = cnt.most_common(1)[0]
    return color, n / (4 * 80)


def _make_band(img, band_h, flat, coverage):
    """生成字幕带像素块。

    文档页（coverage 高）：纯主背景色 + 受限的接缝过渡。
        底边若压着文字或表格线，逐列延续会把这些深色像素拖成灰色竖条，
        所以只用主色；接缝处用末 3 行逐列中位色做起点并夹紧到 ±14，够软化不产生涂抹。
    照片/渐变页（coverage 低）：逐列颜色剖面（中值滤波后）纵向铺满。
        底边是画面内容而非文字，延续它能消除"照片突然被切断"的观感。
    """
    import numpy as np

    if coverage >= 0.7:
        band = np.tile(flat, (band_h, img.width, 1))
        start = np.median(np.asarray(img.crop((0, max(0, img.height - 3), img.width, img.height - 1)),
                                     dtype=np.float32), axis=0)
        start = np.clip(start, flat - 14, flat + 14)
        n = min(16, band_h)
        for i in range(n):
            a = (i + 1) / (n + 1)
            band[i] = (1 - a) * start + a * flat
        return band

    # —— 照片/渐变页：逐列剖面 ——
    y0, y1 = max(0, img.height - 12), max(1, img.height - 4)
    arr = np.asarray(img.crop((0, y0, img.width, y1)), dtype=np.float32)
    prof = np.median(arr, axis=0)

    k = 21
    if k >= 3 and prof.shape[0] > k:
        pad = k // 2
        padded = np.pad(prof, ((pad, pad), (0, 0)), mode="edge")
        win = np.lib.stride_tricks.sliding_window_view(padded, k, axis=0)
        prof = np.median(win, axis=2)

    band = np.repeat(prof[np.newaxis, :, :], band_h, axis=0)
    return band


def _render_page(page):
    """整页等比缩放至 (W, H-BAND-SAFE)，左右边缘延展补边，底部填充字幕带。"""
    import numpy as np

    box_h = H - BAND - SAFE
    s = min(W / page.rect.width, box_h / page.rect.height)
    pix = page.get_pixmap(matrix=fitz.Matrix(s, s), alpha=False)
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)

    canvas = Image.new("RGB", (W, H), (255, 255, 255))
    x0 = (W - img.width) // 2
    right_w = W - x0 - img.width

    # 左右补边：把最外 1px 列纵向拉伸满整个画布高度（含字幕带区域）
    if x0 > 0:
        canvas.paste(img.crop((0, 0, 1, img.height)).resize((x0, H), Image.NEAREST), (0, 0))
    if right_w > 0:
        canvas.paste(img.crop((img.width - 1, 0, img.width, img.height)).resize((right_w, H), Image.NEAREST),
                     (x0 + img.width, 0))

    canvas.paste(img, (x0, 0))

    # 底部字幕带：只覆盖页面本体，左右补边已铺满全高
    color, coverage = _band_analysis(img)
    flat = np.array(color, dtype=np.float32)
    band = _make_band(img, H - img.height, flat, coverage)
    canvas.paste(Image.fromarray(np.clip(band, 0, 255).astype(np.uint8), "RGB"), (x0, img.height))
    return canvas


def main():
    pp = project_paths()
    pdf = pp["pdf"]
    if not os.path.exists(pdf):
        print(f"ERROR: 找不到 PDF：{pdf}")
        print("       请先执行 Step1：把 .pptx 转成 build/<stem>.pdf")
        sys.exit(1)

    out = pp["slides"]
    os.makedirs(out, exist_ok=True)

    doc = fitz.open(pdf)
    print(f"PDF 页数: {doc.page_count}")

    for i, page in enumerate(doc, 1):
        img = _render_page(page)
        img.save(os.path.join(out, f"slide_{i:02d}.png"))

    print(f"已渲染 {doc.page_count} 页到 {out}")
    print(f"（整页缩放至 {W}×{H - BAND}，底部 {BAND}px 纯色字幕带，正文零裁切）")


if __name__ == "__main__":
    main()
