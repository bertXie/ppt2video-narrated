# 课件配音视频 · PPT to Narrated Video

一套 PPT + 一份逐页讲稿 → 一条能直接发出去的讲解视频。

每页配真人语音讲解、字幕烧录、纯人声无 BGM，输出 1920×1080 MP4。中英双语自适应。

A WorkBuddy / Claude-style Agent Skill that turns a slide deck plus a per-slide script into a
finished 1080p narrated video — human-sounding TTS, burned-in word-level subtitles, no background music.

---

## 为什么会有这个技能

市面上的"PPT 转视频"工具，出片之后通常要人工收拾三件事：

1. 字幕压住了正文
2. 音画不同步，越到后面越飘
3. 英文稿配了中文音色（听起来像拿拼音念莎士比亚）

这套流程把这三件事当硬指标做：字幕只落在预留带内、逐页拼接不累积漂移、中英音色与字幕逻辑分开处理。
所有坑都写在 `references/PITFALLS.md`，按症状查。

## 成品规格

| 项目 | 规格 |
|---|---|
| 分辨率 / 帧率 | 1920×1080，25 fps |
| 视频 / 音频 | H.264 (libx264) yuv420p 3M / AAC 192k 48kHz |
| 画面 | 每页 PPT 等比缩放，底部预留 80px 字幕带，**正文零裁切** |
| 配音 | 纯人声，**无背景音乐** |
| 字幕 | 烧录，词级对齐，4px 黑描边，只落在字幕带内 |
| 首帧 | 必须是 PPT 首页（非黑），否则发出去缩略图是黑屏 |
| 漂移 | 时长 vs 各段配音之和 < 0.5s |

## 环境要求

| 依赖 | 说明 |
|---|---|
| Python ≥ 3.10 | 脚本运行时 |
| ffmpeg | 必须带 `libass`、`libx264`、`concat`、`signalstats` 滤镜。Windows 可用 `winget install Gyan.FFmpeg` |
| LibreOffice **或** PowerPoint | PPT → PDF。Windows 装了 Office 时走 COM，原厂渲染保真度更高 |

Python 包（edge-tts / python-pptx / python-docx / PyMuPDF / numpy / Pillow / pywin32）由 `setup_env.py` 自动装进技能自带的 `_venv`，不污染系统环境。

## 安装

```bash
git clone https://github.com/bertXie/ppt2video-narrated.git \
  ~/.workbuddy/skills/ppt-narration-video

cd ~/.workbuddy/skills/ppt-narration-video
python setup_env.py
```

> 克隆目录名必须是 `ppt-narration-video`（与 `SKILL.md` 里的 `name` 一致），否则技能管理器识别不到。
> 仓库叫 `ppt2video-narrated` 只是发布名，两者不冲突。

`setup_env.py` 会建 `_venv`、装依赖、探测 ffmpeg / LibreOffice，最后打印自检结果。
依赖默认走清华镜像，不通会自动回退官方源。

## 快速开始

每个项目一个独立目录，脚本都按**当前工作目录**找文件：

```
<项目>/
  ├─ 我的课件.pptx          ← 源 PPT
  ├─ 发言稿.docx            ← 可选，有就省事
  ├─ narration.txt          ← 逐页讲稿（最终输入）
  ├─ slides/                ← 自动生成
  └─ build/                 ← 自动生成
```

8 步跑完（`PY` 指技能 `_venv` 里的解释器）：

| 步 | 做什么 | 命令 |
|---|---|---|
| 1 | PPT → PDF | `PY scripts/ppt2pdf.py` |
| 2 | PDF → 每页 PNG | `PY scripts/render_slides.py` |
| 3 | 提取 PPT 原文 | `PY scripts/extract_pptx_text.py` |
| 4 | 发言稿 → 逐页讲稿 | `PY scripts/split_script.py 发言稿.docx` |
| 5 | 讲稿 → 配音 + 字幕 | `PY scripts/generate_audio.py` |
| 6 | 合成 MP4 | `PY scripts/assemble_fix.py` |
| 7 | 切镜验证 | `PY scripts/verify_fast.py` |
| 8 | 成品验收 | `PY scripts/check_delivery.py` |

**关键顺序**：先跑 1、2 再跑 4。`split_script.py` 会拿讲稿页数和 `slides/` 里的 PNG 数量比对——
这是拦下"讲稿漏一页"的唯一机会。

## 讲稿格式

严格，不容商量：

```
[1]
第一页的讲稿，写成一整段。

[2]
第二页的讲稿。

[11]
第十一页。
```

- `[N]` 后**必须换行**再写正文，段与段之间空一行
- 页码必须 **1..N 连续**，`generate_audio.py` 会硬校验，缺页直接报错退出
- 写成 `[01]`、`第1页`、`一、` 都会解析失败

不想手写？把发言稿（docx / txt / md）交给 `split_script.py`，它自动识别这些分节写法：

```
Slide 3 — 标题     Slide 3 - 标题     Slide 3: 标题
## Slide 3         第3页 / 第 3 页    [3] 独占一行
3. 标题           （仅在正文几乎全是这种行时才启用）
```

判据是「编号从 1 开始且严格递增」，正文里的列表编号骗不过这条。文档标题、前言自动剔除。

## 中英双语

**音色不能混用。** 英文稿配中文音色，效果等同拿拼音念莎士比亚。

```bash
# 英文
export PV_VOICE=en-US-AndrewNeural
export PV_FONT=Arial

# 中文（默认值，可不设）
# PV_VOICE=zh-CN-YunxiNeural   PV_FONT="Microsoft YaHei"
```

可选音色：`en-US-AndrewNeural`（沉稳男声）、`en-GB-RyanNeural`（英音）、`en-US-AvaNeural`（女声）、
`zh-CN-YunxiNeural`（中文磁性男声）、`zh-CN-XiaoxiaoNeural`（中文女声）。

字幕逻辑按语种自动切换，中文行为与原始版本完全一致：

| | 中文 | 英文 |
|---|---|---|
| 字号 / 距底 | 48 / 16px | 44 / 24px |
| 切块阈值 | 11 字遇停顿 或 26 字强制 | 34 字符遇停顿 或 46 字符强制 |
| 词间空格 | 不加 | **必须补** |
| 标点 | 原文自带 | **从原文回填**（WordBoundary 不含标点） |
| 折行 | 允许 | **不折行**（80px 带塞不下两行） |

## 字幕带：三版演进，别走回头路

底部 80px 要填成干净字幕带，填法踩过三次坑：

- **v1** 整条刷底色 → 正文/表格顶到页边时末行被**直接抹掉**（实测吃掉甘特表最后一行、预算表注释）
- **v2** 逐列延续页面末行 → 底边压着文字时被向下拖成**灰色涂抹块**
- **v3（现行）** 按**页面左侧 12px 竖条**判断页面类型：
  - 左边距通体纯白 = 文档页 → 纯主背景色 + 16px 受限过渡
  - 否则 = 照片页 / 渐变章节页 → 逐列颜色剖面（中值滤波 k=21）纵向铺满

判据选左侧而非底边，因为底边常压着表格线、正文末行甚至图片投影。用"底部 40 行主色占比"也试过，
会被图片投影骗（投影拉低占比 → 误判成照片页 → 投影被拖成灰块）。

## 原稿超出页边，渲染救不了

真实商务 PPT 经常有表格/图形顶出幻灯片边界。PowerPoint 导出 PDF 时就已经裁掉了，**像素里根本没有**，
任何渲染手段都无法恢复。诊断：

```python
import fitz
d = fitz.open("build/<stem>.pdf")
for i, pg in enumerate(d, 1):
    over = [dr["rect"].y1 for dr in pg.get_drawings() if dr["rect"].y1 > pg.rect.height + 0.5]
    if over:
        print(f"页 {i}: 超出页底 {max(over) - pg.rect.height:.1f}pt")
```

发现了就如实说明：这是源 PPT 的问题，要修只能改稿（把表格上移或压矮）。

## 验收（第 8 步必须跑）

`check_delivery.py` 一次查完 6 项并给 PASS/WARN：流参数、漂移、音频非静音、首帧亮度、
字幕超宽、抽帧。

**抽帧必须自己看。** 机器查不出"字幕压住了正文""表格最后一行不见了""底部拖出一条灰杠"——
这三类问题只能靠眼睛。

## 目录结构

```
ppt-narration-video/
├─ SKILL.md                 操作手册：8 步流程 + 成品铁律 + 三类问题
├─ manifest.yaml            技能元数据
├─ setup_env.py             建 venv + 装依赖 + 探测工具
├─ scripts/
│  ├─ ppt2pdf.py            soffice 优先，无则 PowerPoint COM
│  ├─ render_slides.py      v3 字幕带策略（左侧竖条判页面类型）
│  ├─ extract_pptx_text.py  PPT 原文提取
│  ├─ split_script.py       发言稿 → 逐页讲稿
│  ├─ generate_audio.py     中英自适应 + 词级字幕 + 哈希缓存 + 页数硬校验
│  ├─ assemble_fix.py       合成 + 首帧非黑校验 + 烧字幕
│  ├─ verify_fast.py        切镜验证
│  └─ check_delivery.py     成品验收 6 项
└─ references/
   └─ PITFALLS.md            踩坑记录，按症状查
```

## 实测数据

用三份真实商务汇报稿（20 / 22 / 25 页）验证过：

| 指标 | 结果 |
|---|---|
| 时长 | 12～17 分钟 |
| 漂移 | 0.00 ～ 0.18 s |
| 切镜验证 | 19/19、21/21、24/24 全对 |
| 音量 | 均值 −20.5 dB / 峰值 −3.0 dB |

`split_script.py` 对 25 页真实发言稿的切分结果，与人工逐页切分的版本 **25/25 页文本完全相同**。

## License

MIT
